"""仅供性能采样的ASGI包装入口，原客服业务代码不变。"""
from contextvars import ContextVar
import json
import os
from pathlib import Path
import time

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.tracers.context import register_configure_hook

ledger_context=ContextVar('mewhelp_benchmark_ledger',default=None)
register_configure_hook(ledger_context,inheritable=True)


class CallLedger(BaseCallbackHandler):
    run_inline=True

    def __init__(self):
        self.calls=[]
        self.by_id={}

    def entry(self,run_id):
        key=str(run_id)
        if key not in self.by_id:
            item={'run_id':key,'status':'running','usage':None}
            self.calls.append(item);self.by_id[key]=item
        return self.by_id[key]

    def on_chat_model_start(self,*args,run_id,metadata=None,**kwargs):
        item=self.entry(run_id)
        item.update(start=time.perf_counter(),node=(metadata or {}).get('langgraph_node'),
                    model=(metadata or {}).get('ls_model_name'))

    def on_llm_end(self,response,*,run_id,**kwargs):
        item=self.entry(run_id)
        message=response.generations[0][0].message if response.generations and response.generations[0] else None
        item.update(status='ok',usage=getattr(message,'usage_metadata',None))
        if message is not None:
            item['model']=message.response_metadata.get('model_name') or item.get('model')
        item['seconds']=time.perf_counter()-item.pop('start') if 'start' in item else None

    def on_llm_error(self,error,*,run_id,**kwargs):
        item=self.entry(run_id);item.update(status='error',error_type=type(error).__name__)
        item['seconds']=time.perf_counter()-item.pop('start') if 'start' in item else None


class ObservedApp:
    def __init__(self,base,path):
        self.base=base;self.path=Path(path)

    async def __call__(self,scope,receive,send):
        headers=dict(scope.get('headers',[]))
        trace=headers.get(b'x-eval-trace-id')
        if scope['type']!='http' or scope.get('path')!='/api/chat' or not trace:
            return await self.base(scope,receive,send)
        ledger=CallLedger();token=ledger_context.set(ledger);start=time.perf_counter();status=None
        async def observed_send(message):
            nonlocal status
            if message['type']=='http.response.start':status=message['status']
            await send(message)
        try:
            await self.base(scope,receive,observed_send)
        finally:
            ledger_context.reset(token)
            self.path.parent.mkdir(parents=True,exist_ok=True)
            with self.path.open('a',encoding='utf-8') as f:
                f.write(json.dumps({'trace_id':trace.decode(),'http_status':status,
                    'server_seconds':time.perf_counter()-start,'calls':ledger.calls},ensure_ascii=False)+'\n')


def make_app():
    from app.main import app
    return ObservedApp(app,os.environ.get('MEWHELP_BENCH_LEDGER','log/verification/performance-ledger.jsonl'))
