"""本机HTTP/SSE单并发小样本性能与聊天模型用量采样。"""
import argparse
import asyncio
import json
from pathlib import Path
import random
import statistics
import time

import httpx

from scripts.eval_quality import now,write_json,sha256

PRICE_SOURCE='https://help.aliyun.com/zh/model-studio/qwen3-7-flash'


def estimate_chat_cost(calls):
    cost=0.0;input_tokens=output_tokens=cached=0;unknown=[];cache_known=True
    for call in calls:
        usage=call.get('usage')
        if call.get('status')!='ok' or not usage or not str(call.get('model','')).startswith('qwen3.7-flash'):
            unknown.append(call.get('run_id','unknown'));continue
        n=int(usage['input_tokens']);out=int(usage['output_tokens'])
        if n>32000:
            unknown.append(call.get('run_id','over_32k'));continue
        detail=usage.get('input_token_details') or {}
        if detail.get('cache_creation'):
            unknown.append(call.get('run_id','explicit_cache_creation'));continue
        cache_known &= 'cache_read' in detail
        hit=int(detail.get('cache_read',0))
        if not 0<=hit<=n:
            unknown.append(call.get('run_id','invalid_cache'));continue
        input_tokens+=n;output_tokens+=out;cached+=hit
        cost+=((n-hit)*.2+hit*.04+out*.8)/1_000_000
    return {'estimated_cny':cost if calls and not unknown else None,
            'input_tokens':input_tokens,'output_tokens':output_tokens,'cache_read_tokens':cached,
            'logical_model_calls':len(calls),'unknown_calls':len(unknown),
            'cache_reported_for_all':cache_known,
            'estimate_type':'list_price_estimate' if cache_known else 'all_missing_cache_as_uncached_upper_bound',
            'price_source':PRICE_SOURCE,
            'scope':'千问聊天模型的已观测成功调用；含辅助节点，不含嵌入/重排、隐藏HTTP重试费用、免费额度及优惠；不是账单实扣'}


def summarize(rows):
    result={}
    scenarios=sorted({r['scenario'] for r in rows if not r['warmup']})
    for name in scenarios:
        group=[r for r in rows if not r['warmup'] and r['scenario']==name]
        delivered=[r for r in group if r['transport_ok']]
        elapsed=[r['elapsed_seconds'] for r in delivered]
        first=[r['first_text_seconds'] for r in delivered if r['first_text_seconds'] is not None]
        costs=[r['chat_cost']['estimated_cny'] for r in group if r.get('chat_cost',{}).get('estimated_cny') is not None]
        result[name]={'samples':len(group),'transport_successes':len(delivered),
            'functional_successes':sum(r['functional_ok'] for r in group),
            'elapsed_mean_seconds':statistics.mean(elapsed) if elapsed else None,
            'elapsed_median_seconds':statistics.median(elapsed) if elapsed else None,
            'elapsed_max_seconds':max(elapsed) if elapsed else None,
            'first_text_mean_seconds':statistics.mean(first) if first else None,
            'chat_cost_mean_cny':statistics.mean(costs) if len(costs)==len(group) and costs else None,
            'logical_calls_mean':statistics.mean([r.get('chat_cost',{}).get('logical_model_calls',0) for r in group])}
    return result


SCENARIOS=[
    ('logistics','订单1001的物流到哪了？请先查订单运单号，再查询物流。'),
    ('rag_returns','退货运费由谁承担？请区分质量问题和非质量问题。'),
    ('rag_specs','智能猫砂盆Lite型号MH-LP50的猫砂容量是多少？'),
    ('stock','猫粮现在的实时库存还有多少，请查询库存系统。'),
    ('unknown','全景看护摄像头MH-CAM1是否支持Thread 1.4无线协议？'),
    ('chitchat','你好'),
]


def functional_check(name,events):
    tools=[e['name'] for e in events if e.get('event')=='tool']
    answer=''.join(e.get('delta','') for e in events)
    citations=any(e.get('event')=='citations' and e.get('items') for e in events)
    if name=='logistics':return tools==['query_order','query_logistics']
    if name=='stock':return 'query_product' in tools
    if name=='rag_returns':return citations and '买家' in answer and '平台' in answer
    if name=='rag_specs':return citations and '6L' in answer.replace(' ','')
    if name=='unknown':return any(e.get('event')=='actions' and any(a.get('type')=='transfer_human' for a in e['items']) for e in events)
    return bool(answer) and not tools


async def run(args):
    from app.config import settings
    directory=Path(args.run_dir);directory.mkdir(parents=True,exist_ok=True)
    assert settings.mewhelp_mode=='live'
    meta={'started_at':now(),'model':settings.chat_model,'repeats':args.repeats,'concurrency':1,
          'warmups':len(SCENARIOS),'scenarios':SCENARIOS,'base_url':args.base_url,
          'seed':20261119,'price_checked_at':now(),'price_source':PRICE_SOURCE,
          'price_cny_per_million':{'uncached_input':.2,'cache_read_input':.04,'output':.8},
          'scope':'本机观测包装服务的真实HTTP/SSE，复用原业务应用、MySQL、Milvus及MCP；每题新会话。首段文字可含工具前说明，非最终答案首token。',
          'code_sha256':{p:sha256(p) for p in ['app/graph/runtime.py','app/graph/nodes.py','app/graph/routing.py','app/core/llm.py','app/core/prompts.py','scripts/benchmark_observed_app.py','scripts/sample_performance.py']}}
    assert not (directory/'requests.jsonl').exists(),'请使用新目录，避免混入先前采样'
    write_json(directory/'meta.json',meta)
    ledger_path=Path(args.ledger)
    rows=[]
    async with httpx.AsyncClient(base_url=args.base_url,timeout=180,trust_env=False) as client:
        ready=await client.get('/readyz');ready.raise_for_status();assert all(ready.json()['checks'].values())
        plan=[(name,query,True) for name,query in SCENARIOS]
        measured=[(name,query,False) for _ in range(args.repeats) for name,query in SCENARIOS]
        random.Random(20261119).shuffle(measured);plan+=measured
        for index,(name,query,warmup) in enumerate(plan,1):
            trace=f'perf-{directory.name}-{index:03d}';start=time.perf_counter()
            row={'trace_id':trace,'scenario':name,'query':query,'warmup':warmup,
                 'transport_ok':False,'functional_ok':False,'first_text_seconds':None,'first_event_seconds':None}
            events=[];done=False
            try:
                async with client.stream('POST','/api/chat',json={'user_id':trace,'message':query},headers={'X-Eval-Trace-ID':trace}) as response:
                    row['http_status']=response.status_code;response.raise_for_status()
                    row['headers_seconds']=time.perf_counter()-start
                    async for line in response.aiter_lines():
                        if line=='event: error':raise RuntimeError('SSE error event')
                        if not line.startswith('data: '):continue
                        if row['first_event_seconds'] is None:row['first_event_seconds']=time.perf_counter()-start
                        if line=='data: [DONE]':done=True;continue
                        event=json.loads(line[6:]);events.append(event)
                        if event.get('delta') and row['first_text_seconds'] is None:row['first_text_seconds']=time.perf_counter()-start
                row['transport_ok']=done and any(e.get('event')=='done' for e in events)
                row['functional_ok']=row['transport_ok'] and functional_check(name,events)
            except Exception as exc:
                row['error_type']=type(exc).__name__
            row['elapsed_seconds']=time.perf_counter()-start;row['events']=events
            ledger=None
            for attempt in range(20):
                if ledger_path.exists():
                    records=[json.loads(s) for s in ledger_path.read_text().splitlines() if s.strip()]
                    ledger=next((r for r in records if r['trace_id']==trace),None)
                if ledger:break
                await asyncio.sleep(.05)
            row['ledger']=ledger
            row['chat_cost']=estimate_chat_cost(ledger['calls'] if ledger else [])
            rows.append(row)
            with (directory/'requests.jsonl').open('a') as f:f.write(json.dumps(row,ensure_ascii=False)+'\n')
            write_json(directory/'summary.json',summarize(rows))
            print(f"[{index}/{len(plan)}] {name} warmup={warmup} delivered={row['transport_ok']} functional={row['functional_ok']} total={row['elapsed_seconds']:.2f}s text={row['first_text_seconds']} calls={row['chat_cost']['logical_model_calls']}",flush=True)
    write_json(directory/'summary.json',summarize(rows))
    write_json(directory/'completion.json',{'finished_at':now(),'measured':len(measured),
        'chat_cost_all_including_warmups':estimate_chat_cost([call for r in rows if r['ledger'] for call in r['ledger']['calls']])})


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-dir',required=True)
    parser.add_argument('--ledger',required=True)
    parser.add_argument('--base-url',default='http://127.0.0.1:18080')
    parser.add_argument('--repeats',type=int,default=5)
    asyncio.run(run(parser.parse_args()))


if __name__=='__main__':main()
