"""Protocol-6 research entrypoint, independent of frozen protocol-4 tasks."""
from __future__ import annotations

import asyncio
import json
import os
import sys

from .__main__ import read_frame, validate_agent_bootstrap, checkpoint_dsn
from .history import ControlClient, checkpoint_command as old_checkpoint_command
from .model_gateway import build_model
from .model import AgentError, DeepSeekModel, ModelConfig, canonical
from .research_effects import ROLES
from .research_validation import document_hash
from finrun_tools.history import strict_json
from finrun_worker.driver import WorkerError


class MockModel:
    """Deterministic protocol exerciser; no HTTP or SDK client is constructed."""
    def __init__(self, model):
        self.model = model

    async def close(self):
        pass

    async def complete(self, request):
        text = request['messages'][1]['content']
        data = strict_json(text.split('INPUT_DATA\n', 1)[1].split('\nOUTPUT_SCHEMA\n', 1)[0].encode('utf-8'))
        schema = strict_json(text.split('\nOUTPUT_SCHEMA\n', 1)[1].encode('utf-8'))
        version = schema['properties']['schema_version']['const']
        binding = data['expected_binding']
        if version == 'research-plan.2.0':
            catalog = data['metric_catalog']
            latest = max(value['period_end'] for value in catalog.values())
            refs = sorted(ref for ref, value in catalog.items() if value['period_end'] == latest)[:4]
            value = {'schema_version': version, 'binding': binding,
                'questions': [{'question_id': 'coverage', 'topic': 'data_coverage', 'text': '核对所选指标的数值和覆盖情况。', 'required_metric_refs': refs}],
                'tool_intents': [{'intent_id': 'context', 'question_ids': ['coverage'], 'tool': 'financial_context',
                                 'period_ids': [latest], 'metric_refs': refs, 'reason': '核对已有指标及其来源上下文。'}],
                'stop_conditions': ['required_evidence_collected', 'evidence_unavailable', 'remaining_budget_insufficient'],
                'budget': {'planner': 1, 'analyst': 1, 'reviewer': 1, 'writer': 1, 'repair_reserve': 2, 'max_sends': 6, 'max_active_seconds': 600}}
        elif version == 'research-findings.2.0':
            value = {'schema_version': version, 'binding': binding, 'plan_hash': data['expected_plan_hash'],
                'facts': [{'claim_id': 'fact_' + str(index), 'metric_refs': [ref], 'evidence_refs': subject['evidence_refs']}
                          for index, (ref, subject) in enumerate(data['metric_catalog'].items(), 1)],
                'interpretations': [], 'verification_questions': []}
        elif version == 'research-review.2.0':
            findings = data['findings']
            value = {'schema_version': version, 'binding': binding, 'findings_hash': data['expected_findings_hash'], 'status': 'pass', 'issues': [],
                'accepted_claim_ids': [item['claim_id'] for item in findings['facts']],
                'accepted_interpretation_ids': [item['interpretation_id'] for item in findings['interpretations']],
                'accepted_question_ids': [item['question_id'] for item in findings['verification_questions']]}
        else:
            review = data['review']
            value = {'schema_version': version, 'binding': binding, 'findings_hash': data['expected_findings_hash'],
                'review_hash': data['expected_review_hash'], 'status': 'draft_candidate',
                'sections': [{'section_id': 'summary', 'claim_ids': review['accepted_claim_ids'],
                              'interpretation_ids': review['accepted_interpretation_ids'], 'verification_question_ids': review['accepted_question_ids']}]}
        return {'model': self.model, 'message': {'role': 'assistant', 'content': canonical(value).decode('utf-8')}, 'finish_reason': 'stop', 'usage': None}


async def run(value):
    if value.get('protocol_version') != 6 or value.get('model_mode') not in ('mock', 'live'):
        raise AgentError('RESEARCH_BOOTSTRAP_INVALID')
    mode = value['model_mode']
    boot = validate_agent_bootstrap({k: v for k, v in value.items() if k != 'model_mode'} | {'protocol_version': 2})
    from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
    from .research_workflow import AttemptContext, WorkflowPaused, build_graph, run_workflow
    if boot.model_proxy and mode == 'live':
        os.environ.update(HTTP_PROXY=boot.model_proxy, HTTPS_PROXY=boot.model_proxy)
    os.environ['LANGSMITH_TRACING'] = 'false'
    model = MockModel(boot.model_name) if mode == 'mock' else build_model(ModelConfig(boot.model_key, boot.model_name))
    try:
        async with AsyncPostgresSaver.from_conn_string(boot.checkpoint_dsn) as saver:
            context = AttemptContext(ControlClient(boot.control), model)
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
    from .research_workflow import build_graph, summarize_checkpoint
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
