"""Protocol-8 research entrypoint, independent of frozen protocol-4 tasks."""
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
    """Deterministic protocol exerciser; no HTTP or SDK client is constructed."""
    def __init__(self, model, *, broad=True):
        self.model, self.broad = model, broad

    async def close(self):
        pass

    async def complete(self, request):
        text = request['messages'][1]['content']
        data = strict_json(text.split('INPUT_DATA\n', 1)[1].split('\nOUTPUT_SCHEMA\n', 1)[0].encode('utf-8'))
        schema = strict_json(text.split('\nOUTPUT_SCHEMA\n', 1)[1].encode('utf-8'))
        version = schema['properties']['schema_version']['const']
        binding = data['expected_binding']
        if version == 'research-plan-selection.2.2':
            catalog = data['metric_catalog']
            latest = max(ref.split(':')[0] for ref in catalog)
            refs = sorted(ref for ref, value in catalog.items() if ref.split(':')[0] == latest)[:4]
            value = {'schema_version': version, 'binding': binding,
                'questions': [{'question_id': 'coverage', 'topic': 'data_coverage', 'text': '核对所选指标的数值和覆盖情况。', 'required_metric_refs': refs}],
                'tool_choices': [{'intent_id': 'context', 'question_ids': ['coverage'], 'tool': 'financial_context',
                                 'reason': '核对已有指标及其来源上下文。'}],
                'stop_conditions': ['required_evidence_collected', 'evidence_unavailable', 'remaining_budget_insufficient']}
            if self.broad:
                refs = sorted(catalog, reverse=True)[:48]
                value['questions'] = [{'question_id': 'coverage_' + str(i // 12 + 1), 'topic': 'data_coverage',
                    'text': '核对所选指标与来源覆盖。', 'required_metric_refs': refs[i:i + 12]} for i in range(0, len(refs), 12)]
                value['tool_choices'][0]['question_ids'] = [q['question_id'] for q in value['questions']]
        elif version == 'research-findings.2.2':
            value = {'schema_version': version, 'binding': binding, 'plan_hash': data['expected_plan_hash'],
                'facts': [],
                'interpretations': [], 'verification_questions': []}
            refs = sorted(data['metric_catalog'])
            width = max(1, (len(refs) + 11) // 12)
            for offset in range(0, len(refs), width):
                group = refs[offset:offset + width]
                value['facts'].append({'claim_id': 'fact_' + str(offset // width + 1), 'metric_refs': group,
                    'evidence_refs': sorted({e for r in group for e in data['metric_catalog'][r]['evidence_refs']})})
        elif version == 'research-review.2.2':
            findings = data['findings']
            value = {'schema_version': version, 'binding': binding, 'findings_hash': data['expected_findings_hash'], 'status': 'pass', 'issues': [],
                'accepted_claim_ids': [item['claim_id'] for item in findings['facts']],
                'accepted_interpretation_ids': [item['interpretation_id'] for item in findings['interpretations']],
                'accepted_question_ids': [item['question_id'] for item in findings['verification_questions']],
                'interpretation_checks': []}
        else:
            raise AgentError('RESEARCH_NODE_UNKNOWN')
        return {'model': self.model, 'message': {'role': 'assistant', 'content': canonical(value).decode('utf-8')}, 'finish_reason': 'stop', 'usage': None}


async def run(value):
    if value.get('protocol_version') != 8 or value.get('model_mode') not in ('mock', 'live'):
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
