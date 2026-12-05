import asyncio
import json
from uuid import uuid4

from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, LLMResult

from scripts.benchmark_observed_app import CallLedger, ObservedApp, ledger_context
from scripts.sample_performance import estimate_chat_cost, summarize


def result(input_tokens, output_tokens, cache=0):
    return LLMResult(generations=[[ChatGeneration(message=AIMessage('ok',
        response_metadata={'model_name': 'qwen3.7-flash'},
        usage_metadata={'input_tokens':input_tokens,'output_tokens':output_tokens,
                        'total_tokens':input_tokens+output_tokens,
                        'input_token_details':{'cache_read':cache}}))]])


def test_ledger_keeps_every_logical_call_including_auxiliary_stages():
    ledger=CallLedger()
    for node in ['resolve_reference','classify_intent','main_agent']:
        rid=uuid4();ledger.on_chat_model_start({},[],run_id=rid,metadata={'langgraph_node':node})
        ledger.on_llm_end(result(100,10),run_id=rid)
    assert len(ledger.calls)==3
    assert sum(c['usage']['input_tokens'] for c in ledger.calls)==300


def test_cost_counts_cached_input_and_does_not_price_missing_usage_as_zero():
    calls=[{'status':'ok','model':'qwen3.7-flash','usage':{'input_tokens':1000,'output_tokens':100,'input_token_details':{'cache_read':800}}}]
    r=estimate_chat_cost(calls)
    assert abs(r['estimated_cny']-0.000152)<1e-12
    assert estimate_chat_cost([{'status':'ok','model':'qwen3.7-flash','usage':None}])['estimated_cny'] is None


def test_ledger_records_missing_usage_and_failures():
    ledger=CallLedger();a=uuid4();b=uuid4()
    ledger.on_chat_model_start({},[],run_id=a)
    ledger.on_llm_end(LLMResult(generations=[]),run_id=a)
    ledger.on_chat_model_start({},[],run_id=b)
    ledger.on_llm_error(RuntimeError('not persisted'),run_id=b)
    assert ledger.calls[0]['usage'] is None
    assert ledger.calls[1]['status']=='error'


def test_observation_context_covers_stream_body(tmp_path):
    async def base(scope,receive,send):
        assert ledger_context.get() is not None
        await send({'type':'http.response.start','status':200,'headers':[]})
        await asyncio.sleep(0)
        assert ledger_context.get() is not None
        await send({'type':'http.response.body','body':b'data: [DONE]\n\n'})
    async def discard(*args):pass
    app=ObservedApp(base,tmp_path/'ledger.jsonl')
    asyncio.run(app({'type':'http','path':'/api/chat','headers':[(b'x-eval-trace-id',b'test-1')]},discard,discard))
    row=json.loads((tmp_path/'ledger.jsonl').read_text())
    assert row['trace_id']=='test-1' and ledger_context.get() is None


def test_summary_separates_warmups_and_functional_failures():
    rows=[{'scenario':'x','warmup':True,'elapsed_seconds':99,'first_text_seconds':98,'transport_ok':True,'functional_ok':True},
          {'scenario':'x','warmup':False,'elapsed_seconds':2,'first_text_seconds':1,'transport_ok':True,'functional_ok':True},
          {'scenario':'x','warmup':False,'elapsed_seconds':4,'first_text_seconds':2,'transport_ok':True,'functional_ok':False}]
    r=summarize(rows)['x']
    assert r['samples']==2 and r['functional_successes']==1
    assert r['elapsed_mean_seconds']==3 and r['first_text_mean_seconds']==1.5
