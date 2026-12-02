"""Protocol-10 research entrypoint, independent of frozen protocol-4 tasks."""
from __future__ import annotations

import asyncio
import json
import os
import sys

from ..__main__ import read_frame, validate_agent_bootstrap, checkpoint_dsn
from ..history import ControlClient, checkpoint_command as old_checkpoint_command
from ..model_gateway import build_model
from ..model import AgentError, DeepSeekModel, ModelConfig, canonical
from . import ROLES
from ..research_validation import document_hash
from finrun_tools.history import strict_json
from finrun_worker.driver import WorkerError
from .capacity import REQUEST_BYTES, RESPONSE_BYTES, MODEL_TIMEOUT_SECONDS


class MockModel:
    """Synthetic full-contract exerciser; never a model quality claim."""
    def __init__(self,model,*,broad=True): self.model,self.broad=model,broad
    async def close(self): pass
    async def complete(self,request):
        text=request['messages'][1]['content']
        data=strict_json(text.split('INPUT_DATA\n',1)[1].split('\nOUTPUT_SCHEMA\n',1)[0].encode())
        schema=strict_json(text.split('\nOUTPUT_SCHEMA\n',1)[1].encode())
        version=schema['properties']['schema_version']['const']
        binding=data['expected_binding']
        if version=='research-plan-selection.2.4':
            refs=sorted(data['metric_catalog'],reverse=True)[:96 if self.broad else 4]
            questions=[{'question_id':'q_'+str(i//12+1),'topic':'data_coverage','goal_code':'sign_summary',
                'required_metric_refs':refs[i:i+12]} for i in range(0,len(refs),12)]
            value={'schema_version':version,'binding':binding,'questions':questions,
                'tool_choices':[{'intent_id':'context','question_ids':[q['question_id'] for q in questions],'tool':'financial_context'}],
                'stop_conditions':['required_evidence_collected','remaining_budget_insufficient']}
        elif version=='research-analysis-selection.2.4':
            from .catalog import eligible
            catalog=data['catalog'];statements=[];results=[]
            for qi,(qid,contract) in enumerate(catalog['answer_contracts'].items()):
                ids=[];covered=set();blocked=set()
                for sid in contract['allowed_scope_ids']:
                    scope=catalog['scopes'][sid]
                    predicates=eligible(scope,contract['goal_code'])
                    if not predicates: continue
                    predicate=sorted(predicates)[0]
                    identifier='s_'+str(qi)+'_'+str(len(ids))
                    statements.append({'statement_id':identifier,'scope_id':sid,'predicate':predicate});ids.append(identifier)
                    (blocked if predicate in ('missing_dependency','comparison_unavailable') else covered).update(scope['fact_ids'])
                unresolved=blocked-covered
                results.append({'question_id':qid,'status':'answered' if not unresolved else 'partially_answered' if covered else 'data_limited',
                    'statement_ids':ids,'unresolved_fact_ids':sorted(unresolved),'reason_code':'none' if not unresolved else 'source_data_limited'})
            value={'schema_version':version,'binding':binding,'plan_hash':data['expected_plan_hash'],'catalog_hash':catalog['catalog_hash'],
                'themes':[{'theme_id':'summary','question_ids':list(catalog['answer_contracts']),
                           'statements':statements,'verification_requests':[]}], 'question_results':results}
        elif version=='research-review.2.4':
            findings=data['compiled_findings'];decisions=[]
            for target in findings['statements']+findings['question_results']:
                is_compare='predicate' in target and (target['predicate'].startswith('period_') or target['predicate']=='comparison_unavailable') or target.get('goal_code')=='cross_period_order'
                decisions.append({'target_id':target.get('statement_id',target.get('question_id')),'decision':'accept',
                    'formula_period':'pass','comparability':'pass' if is_compare else 'not_applicable',
                    'evidence_support':'pass','limitations':'pass','no_hypothesis':'pass','coverage':'pass',
                    'rendering':'pass','reason_code':'verified'})
            value={'schema_version':version,'binding':binding,'findings_hash':data['expected_findings_hash'],
                   'status':'pass','decisions':decisions}
        else: raise AgentError('RESEARCH_NODE_SCHEMA')
        return {'model':self.model,'message':{'role':'assistant','content':canonical(value).decode('utf-8')},
                'finish_reason':'stop','usage':None}


async def run(value):
    if value.get('protocol_version') != 10 or value.get('model_mode') not in ('mock', 'live'):
        raise AgentError('RESEARCH_BOOTSTRAP_INVALID')
    mode = value['model_mode']
    boot = validate_agent_bootstrap({k: v for k, v in value.items() if k != 'model_mode'} | {'protocol_version': 2})
    from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
    from .workflow import AttemptContext, WorkflowPaused, build_graph, run_workflow
    if boot.model_proxy and mode == 'live':
        os.environ.update(HTTP_PROXY=boot.model_proxy, HTTPS_PROXY=boot.model_proxy)
    os.environ['LANGSMITH_TRACING'] = 'false'
    model = MockModel(boot.model_name) if mode == 'mock' else build_model(ModelConfig(boot.model_key, boot.model_name,
        request_bytes=REQUEST_BYTES, response_bytes=RESPONSE_BYTES, timeout_seconds=MODEL_TIMEOUT_SECONDS))
    try:
        async with AsyncPostgresSaver.from_conn_string(boot.checkpoint_dsn) as saver:
            context = AttemptContext(ControlClient(boot.control, reply_bytes=32 << 20), model)
            try:
                state = await run_workflow(build_graph(saver), context, boot.control.run_id)
                status = 'candidate_submitted'
            except WorkflowPaused as pause:
                state, status = pause.checkpoint, 'paused'
        return {'protocol_version': 1, 'run_id': boot.control.run_id, 'attempt_id': boot.control.attempt_id, 'status': status,
                **{key: state.get(key) or '' for key in ('snapshot_id', 'snapshot_hash', 'metrics_ref')}}
    finally:
        await model.close()


async def checkpoint_command(command, value):
    if command == 'checkpoint.setup':
        return await old_checkpoint_command(command, value)
    if command != 'checkpoint.inspect' or set(value) != {'checkpoint_dsn', 'run_id'}:
        raise AgentError('CHECKPOINT_COMMAND_INPUT')
    from .workflow import build_graph, summarize_checkpoint
    from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
    import psycopg
    from psycopg.rows import dict_row
    async with await psycopg.AsyncConnection.connect(checkpoint_dsn(value['checkpoint_dsn']), autocommit=True, prepare_threshold=0, row_factory=dict_row) as conn:
        await conn.execute('SET default_transaction_read_only=on')
        saved = await build_graph(AsyncPostgresSaver(conn)).aget_state({'configurable': {'thread_id': value['run_id']}})
    return summarize_checkpoint(saved, value['run_id'])


def main():
    try:
        value = read_frame(sys.stdin.buffer)
        result = asyncio.run(checkpoint_command(sys.argv[1], value) if len(sys.argv) == 2 else run(value))
        sys.stdout.write(json.dumps(result, separators=(',', ':')) + '\n')
        return 0
    except (AgentError, WorkerError) as exc:
        sys.stderr.write(json.dumps({'component': 'research-agent', 'error_code': exc.code}) + '\n')
        return 1
    except Exception:
        sys.stderr.write('{"component":"research-agent","error_code":"RESEARCH_AGENT_INTERNAL"}\n')
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
