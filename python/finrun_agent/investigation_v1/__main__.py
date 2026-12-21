"""Protocol-15 investigation entrypoint；生产默认关闭，Mock 不代表语义质量。"""
from __future__ import annotations

import asyncio
import json
import os
import sys

from ..__main__ import checkpoint_dsn, read_frame, validate_agent_bootstrap
from ..history import ControlClient, checkpoint_command as old_checkpoint_command
from ..model import AgentError, MAX_MODEL_REQUEST_BYTES, MAX_MODEL_RESPONSE_BYTES, ModelConfig, canonical
from ..model_gateway import build_model
from . import PROTOCOL_VERSION
from finrun_tools.history import strict_json
from finrun_worker.driver import WorkerError


class MockModel:
    offline_mock = True

    def __init__(self, model):
        self.model = model

    async def close(self):
        pass

    async def complete(self, request):
        text = request['messages'][1]['content']
        data = strict_json(text.split('INPUT_DATA\n', 1)[1].split('\nOUTPUT_SCHEMA\n', 1)[0].encode('utf-8'))
        node = data['node']
        bound = data.get('bound_question')
        if node == 'planner':
            document = data['documents'][0]
            sections = document.get('sections') or []
            section = sections[0].get('locator', 'Item 7') if sections else 'Item 7'
            value = {'schema_version': 'investigation-plan.1', 'input_hash': data['input_hash'],
                     'evidence_hash': data['evidence_hash'], 'questions': [{
                         'question_id': 'q_disclosure', 'text': '公司如何披露经营变化及其限制？',
                         'metric_refs': data['metric_refs'][:1], 'document_sha256': document['document_sha256'],
                         'section': section, 'query': 'revenue demand management 收入 管理层',
                         'stop_condition': 'answer_only_from_read_evidence'}]}
            if bound:
                value['questions'][0].update(question_id=bound['question_id'], text=bound['text'],
                                             metric_refs=data['metric_refs'],
                                             query='operating cash flow change 经营活动现金流量 变动原因 净利润 經營活動現金流量 變動 淨利潤')
        elif node == 'analyst':
            evidence = data['evidence']
            if bound:
                evidence = [row for row in data['candidate_spans'] if row['aspect'] == 'cashflow_change']
            if evidence:
                row = evidence[0]
                claims = [{'question_id': data['questions'][0]['question_id'],
                           'claim_type': 'company_explanation',
                           'statement': '公司或管理层在冻结公告中披露了相关经营变化，具体语义以所引原文为边界。',
                           'evidence_refs': [row['ref']], 'limitations': ['仅为冻结公告中的公司披露解释'], 'hypothesis': None}]
            else:
                claims = [{'question_id': data['questions'][0]['question_id'], 'claim_type': 'unresolved',
                           'statement': '当前冻结原文证据不足，无法形成经营变化解释。',
                           'evidence_refs': [], 'limitations': ['未实读到相关原文'], 'hypothesis': None}]
            value = {'schema_version': 'investigation-analysis.1', 'input_hash': data['input_hash'],
                     'action': 'final', 'claims': claims, 'search': None}
            if bound:
                value['schema_version'] = 'investigation-analysis.3'
                claims[0]['answered_aspect'] = 'cashflow_change'
                claims[0]['source_selection'] = None
                if evidence:
                    claims[0]['statement'] = row['quote']
                    claims[0]['source_selection'] = {key: row[key] for key in ('span_id', 'basis', 'scope', 'direction', 'bridge')}
        else:
            value = {'schema_version': 'investigation-review.1', 'claims_hash': data['claims_hash'],
                     'decisions': [{'claim_id': claim['claim_id'], 'decision': 'accept',
                                    'reason_code': 'evidence_supported'} for claim in data['claims']]}
        return {'model': self.model, 'message': {'role': 'assistant', 'content': canonical(value).decode('utf-8')},
                'finish_reason': 'stop', 'usage': None}


def build_live_model(api_key, model):
    return build_model(ModelConfig(api_key, model, request_bytes=MAX_MODEL_REQUEST_BYTES,
                                   response_bytes=MAX_MODEL_RESPONSE_BYTES, timeout_seconds=180))


async def run(value):
    if value.get('protocol_version') != PROTOCOL_VERSION or value.get('model_mode') not in ('mock', 'live'):
        raise AgentError('INVESTIGATION_BOOTSTRAP_INVALID')
    mode = value['model_mode']
    if mode == 'live' and value.get('live_approval') != 'investigation-canary-production':
        raise AgentError('INVESTIGATION_LIVE_APPROVAL_REQUIRED')
    if mode == 'mock' and 'live_approval' in value:
        raise AgentError('INVESTIGATION_BOOTSTRAP_INVALID')
    boot = validate_agent_bootstrap({k: v for k, v in value.items() if k not in ('model_mode', 'live_approval')} | {'protocol_version': 2})
    from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
    from .workflow import AttemptContext, WorkflowPaused, build_graph, run_workflow
    if boot.model_proxy and mode == 'live':
        os.environ.update(HTTP_PROXY=boot.model_proxy, HTTPS_PROXY=boot.model_proxy)
    os.environ['LANGSMITH_TRACING'] = 'false'
    model = MockModel(boot.model_name) if mode == 'mock' else build_live_model(boot.model_key, boot.model_name)
    try:
        async with AsyncPostgresSaver.from_conn_string(boot.checkpoint_dsn) as saver:
            context = AttemptContext(ControlClient(boot.control, reply_bytes=32 << 20), model)
            try:
                state = await run_workflow(build_graph(saver), context, boot.control.run_id)
                status = 'candidate_submitted'
            except WorkflowPaused as pause:
                state, status = pause.checkpoint, 'paused'
        return {'protocol_version': 1, 'run_id': boot.control.run_id, 'attempt_id': boot.control.attempt_id,
                'status': status, **{key: state.get(key) or '' for key in ('snapshot_id', 'snapshot_hash', 'metrics_ref')}}
    finally:
        await model.close()


async def checkpoint_command(command, value):
    if command == 'checkpoint.setup':
        return await old_checkpoint_command(command, value)
    if command != 'checkpoint.inspect' or set(value) != {'checkpoint_dsn', 'run_id'}:
        raise AgentError('CHECKPOINT_COMMAND_INPUT')
    from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
    from .workflow import build_graph, summarize_checkpoint
    import psycopg
    from psycopg.rows import dict_row
    async with await psycopg.AsyncConnection.connect(checkpoint_dsn(value['checkpoint_dsn']), autocommit=True,
                                                     prepare_threshold=0, row_factory=dict_row) as conn:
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
        sys.stderr.write(json.dumps({'component': 'investigation-agent', 'error_code': exc.code}) + '\n')
        return 1
    except Exception:
        sys.stderr.write('{"component":"investigation-agent","error_code":"INVESTIGATION_AGENT_INTERNAL"}\n')
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
