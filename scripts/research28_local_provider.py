"""Test-only SDK HTTP transport stub. Synthetic fixtures/key only; no sockets."""
import asyncio
import json
import os
import re
import sys
import httpx
import openai
from finrun_agent.research_v28.__main__ import MockModel
actual_client = openai.AsyncOpenAI
async def respond(request):
    assert str(request.url) == 'https://api.deepseek.com/chat/completions'
    assert request.headers.get('authorization') == 'Bearer controlled-not-real-key'
    payload=json.loads(request.content)
    result=await MockModel('deepseek-flash').complete(payload)
    scenario=os.environ.get('FINRUN_LOCAL_PROVIDER_SCENARIO','')
    selection=json.loads(result['message']['content'])
    if selection.get('schema_version')=='research-plan-selection.2.8' and scenario in ('repair','oversized','no-feedback'):
        data=json.loads(payload['messages'][1]['content'].split('INPUT_DATA\n',1)[1].split('\nOUTPUT_SCHEMA\n',1)[0])
        repair=data.get('REPAIR_DATA')
        ready=False
        if repair:
            feedback=repair.get('feedback') or {};view=repair.get('previous_draft_view') or {}
            ready=(repair.get('error_code')=='RESEARCH_TOOL_TOPIC_MISMATCH'
                and re.fullmatch('[a-f0-9]{64}',view.get('source_model_ref','')) is not None
                and any(i.get('path')=='/tool_choices/0/tool' and 'financial_context' in i.get('allowed',[])
                        and i.get('related_path','').startswith('/questions/') for i in feedback.get('issues',[])))
            assert ready, 'Controlled repair requires the exact trusted feedback and original model reference'
        if not ready or scenario=='no-feedback':
            selection['tool_choices'][0]['tool']='analyze_debt_liquidity'
        elif scenario=='oversized':
            selection['tool_choices']=[{'intent_id':'oversized_'+str(i),'question_ids':[q['question_id']],
                'tool':'financial_context'} for i,q in enumerate(selection['questions'][:5])]
        result['message']['content']=json.dumps(selection,ensure_ascii=False)

    return httpx.Response(200,json={'id':'synthetic-local-sdk-response','object':'chat.completion','created':0,
        'model':'deepseek-flash','choices':[{'index':0,'message':result['message'],'finish_reason':'stop'}],
        'usage':{'prompt_tokens':0,'completion_tokens':0,'total_tokens':0}})
def local_client(**kwargs):
    assert kwargs['api_key']=='controlled-not-real-key'
    assert kwargs['base_url']=='https://api.deepseek.com'
    kwargs['http_client']=httpx.AsyncClient(transport=httpx.MockTransport(respond),trust_env=False)
    return actual_client(**kwargs)
openai.AsyncOpenAI=local_client
from finrun_agent.research_v28.__main__ import main
raise SystemExit(main())
