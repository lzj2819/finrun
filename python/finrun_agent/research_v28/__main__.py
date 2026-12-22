"""Protocol-14 research entrypoint, independent of frozen protocol-4 tasks."""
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
        version=schema['properties'].get('schema_version',{}).get('const','review-selection')
        binding=data.get('expected_binding')
        if version=='research-plan-selection.2.8':
            questions = []
            for slot, spec in data['research_profile']['slots'].items():
                refs = spec.get('required_metric_refs')
                if refs is None:
                    windows = spec.get('allowed_metric_ref_sets', [])
                    if not windows: continue
                    refs = windows[-1]
                if not self.broad and not spec['required']: continue
                questions.append({'question_id':'q_' + slot, 'slot_id':slot,
                    'topic':spec['topic'], 'goal_code':spec['goal_code'], 'required_metric_refs':refs})
            value={'schema_version':version,'binding':binding,'questions':questions,
                'tool_choices':[{'intent_id':'context','question_ids':[q['question_id'] for q in questions],'tool':'financial_context'}],
                'stop_conditions':['required_evidence_collected','remaining_budget_insufficient']}
        elif version=='research-analysis-selection.2.8':
            catalog=data['catalog']
            statements=[{'statement_id':'s_'+str(i), 'option_id':oid}
                        for i,oid in enumerate(catalog['options'])]
            value={'schema_version':version,'binding':binding,'plan_hash':data['expected_plan_hash'],
                   'catalog_hash':catalog['catalog_hash'],
                   'themes':[{'theme_id':'summary','statements':statements,'verification_requests':[]}]}
        elif version=='review-selection':
            findings=data['compiled_findings'];decisions=[]
            for target in findings['statements']+findings['question_results']:
                target_id = target.get('statement_id', target.get('question_id'))
                is_compare = data['review_contract']['targets'][target_id]['allowed_checks']['comparability'] != ['not_applicable']
                decisions.append({'target_id':target.get('statement_id',target.get('question_id')),'decision':'accept',
                    'formula_period':'pass','comparability':'pass' if is_compare else 'not_applicable',
                    'evidence_support':'pass','limitations':'pass','no_hypothesis':'pass','coverage':'pass',
                    'rendering':'pass','reason_code':'verified','objections':[]})
            value={'decisions':decisions}
        elif version=='research-review-fairness.1':
            # Era 3.0: accept every question subset; the compiler synthesizes
            # all mechanical checks from the fairness verdicts.
            questions=data['fairness_contract']['question_order']
            value={'schema_version':version,'verdicts':[
                {'question_id':q,'verdict':'accept','add_option_id':None} for q in questions]}
        elif version=='research-interpret-selection.2':
            # Era 3.2: choose a program-owned relation; no model numeric prose.
            relations = data['interpretation_contract']['relations']
            selected = [r for r in relations if r['kind'] in
                        ('rolling_cash_gap', 'near_term_debt', 'profit_attribution')] or relations[:1]
            hypotheses = {
                'rolling_cash_gap': '差额可能与回款时点有关，需核对现金流调节表中的经营性应收项目。',
                'near_term_debt': '部分资金可能受限，需核对货币资金附注及到期安排。',
                'profit_attribution': '差额可能与非全资子公司的损益有关，需核对少数股东损益明细。',
            }
            value = {'schema_version': version, 'items': [
                {'relation_id': r['relation_id'], 'hypothesis': hypotheses.get(r['kind'])} for r in selected]}
        else: raise AgentError('RESEARCH_NODE_SCHEMA')
        return {'model':self.model,'message':{'role':'assistant','content':canonical(value).decode('utf-8')},
                'finish_reason':'stop','usage':None}


async def run(value):
    if value.get('protocol_version') != 14 or value.get('model_mode') not in ('mock', 'live'):
        raise AgentError('RESEARCH_BOOTSTRAP_INVALID')
    mode = value['model_mode']
    if mode == 'live' and value.get('live_approval') not in ('agent-a28-reader-live-20261026', 'research28-production', 'agent-a28-reader-recovery-live-20261026', 'agent-a28-reading3-live-20261026'):
        raise AgentError('RESEARCH_LIVE_APPROVAL_REQUIRED')
    if mode == 'mock' and 'live_approval' in value:
        raise AgentError('RESEARCH_BOOTSTRAP_INVALID')
    boot = validate_agent_bootstrap({k: v for k, v in value.items() if k not in ('model_mode', 'live_approval')} | {'protocol_version': 2})
    from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
    from .workflow import AttemptContext, WorkflowPaused, build_graph, run_workflow
    if boot.model_proxy and mode == 'live':
        os.environ.update(HTTP_PROXY=boot.model_proxy, HTTPS_PROXY=boot.model_proxy)
    os.environ['LANGSMITH_TRACING'] = 'false'
    model = MockModel(boot.model_name) if mode == 'mock' else build_model(ModelConfig(boot.model_key, boot.model_name,
        request_bytes=REQUEST_BYTES, response_bytes=RESPONSE_BYTES, timeout_seconds=MODEL_TIMEOUT_SECONDS))
    reviewer_name = boot.reviewer_model or boot.model_name
    review_model = MockModel(reviewer_name) if mode == 'mock' else build_model(ModelConfig(boot.model_key, reviewer_name,
        request_bytes=REQUEST_BYTES, response_bytes=RESPONSE_BYTES, timeout_seconds=MODEL_TIMEOUT_SECONDS))
    if reviewer_name != boot.model_name:
        # Trace: both tiers recorded per run (附H #6).
        print(f'models: analyst={boot.model_name} reviewer={reviewer_name}', file=sys.stderr)
    try:
        async with AsyncPostgresSaver.from_conn_string(boot.checkpoint_dsn) as saver:
            context = AttemptContext(ControlClient(boot.control, reply_bytes=32 << 20), model, review_model=review_model)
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
