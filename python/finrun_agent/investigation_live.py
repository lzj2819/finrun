"""独立 live_evaluation 的批准绑定与持久发送账本；不用于生产dispatch。"""
from __future__ import annotations

import json
from pathlib import Path

from .research_validation import document_hash


class LiveEvaluationError(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def fail(code):
    raise LiveEvaluationError(code)


def atomic_json(path, value):
    path = Path(path)
    unsigned = {key: item for key, item in value.items() if key != 'content_hash'}
    value = {**unsigned, 'content_hash': document_hash(unsigned)}
    temporary = path.with_suffix(path.suffix + '.tmp')
    with temporary.open('w', encoding='utf-8', newline='\n') as file:
        json.dump(value, file, ensure_ascii=False, indent=2, sort_keys=True)
        file.write('\n')
        file.flush()
        __import__('os').fsync(file.fileno())
    temporary.replace(path)


def load_ledger(path):
    value = json.loads(Path(path).read_text(encoding='utf-8'))
    unsigned = {key: item for key, item in value.items() if key != 'content_hash'}
    if value.get('content_hash') != document_hash(unsigned):
        fail('LIVE_LEDGER_HASH_MISMATCH')
    return value


class ScopeLedger:
    """顺序执行的三run/十五发送上限；pending不自动恢复或重发。"""

    def __init__(self, path, scope_id):
        self.path = Path(path)
        self.scope_id = scope_id
        if self.path.exists():
            self.value = load_ledger(self.path)
            if self.value.get('scope_id') != scope_id:
                fail('LIVE_SCOPE_MISMATCH')
        else:
            self.value = {'schema_version': 'investigation-live-ledger.1',
                          'scope_id': scope_id, 'max_runs': 3, 'max_sends': 15, 'runs': {}}

    def save(self):
        atomic_json(self.path, self.value)

    def create_run(self, run_id):
        if run_id in self.value['runs'] or len(self.value['runs']) >= 3:
            fail('LIVE_RUN_BUDGET_EXCEEDED')
        if any(send['status'] == 'pending' for run in self.value['runs'].values() for send in run['sends']):
            fail('LIVE_PENDING_SEND_UNKNOWN')
        self.value['runs'][run_id] = {'sends': []}
        self.save()

    def reserve(self, run_id, request_hash):
        if run_id not in self.value['runs']:
            fail('LIVE_RUN_UNKNOWN')
        run = self.value['runs'][run_id]
        if len(run['sends']) >= 5 or sum(len(item['sends']) for item in self.value['runs'].values()) >= 15:
            fail('LIVE_SEND_BUDGET_EXCEEDED')
        if any(send['status'] == 'pending' for item in self.value['runs'].values() for send in item['sends']):
            fail('LIVE_PENDING_SEND_UNKNOWN')
        sequence = len(run['sends']) + 1
        run['sends'].append({'sequence': sequence, 'request_hash': request_hash,
                             'status': 'pending', 'response_hash': None, 'usage': None})
        self.save()
        return sequence

    def settle(self, run_id, sequence, response, usage):
        send = self.value['runs'][run_id]['sends'][sequence - 1]
        if send['status'] != 'pending':
            fail('LIVE_LEDGER_STATE_INVALID')
        send.update(status='settled', response_hash=document_hash(response), usage=usage)
        self.save()

    def unknown(self, run_id, sequence, error_code):
        send = self.value['runs'][run_id]['sends'][sequence - 1]
        if send['status'] != 'pending':
            fail('LIVE_LEDGER_STATE_INVALID')
        send.update(status='unknown', error_code=error_code)
        self.save()


class LiveEvaluationModel:
    evaluation_mode = 'live_evaluation'
    offline_mock = False
    approval_valid = True

    def __init__(self, upstream, ledger, run_id, approval, approval_sha256):
        required = ('case_id', 'planner_request_sha256', 'model', 'destination_host')
        if approval.get('approved') is not True or any(not approval.get(key) for key in required):
            fail('LIVE_APPROVAL_REQUIRED')
        if approval.get('production_dispatch') is not False or approval.get('max_sends') != 15:
            fail('LIVE_APPROVAL_SCOPE_INVALID')
        if upstream.model != approval['model']:
            fail('LIVE_MODEL_MISMATCH')
        self.upstream = upstream
        self.model = upstream.model
        self.ledger = ledger
        self.run_id = run_id
        self.approval = approval
        self.artifact_directory = ledger.path.parent / run_id / 'model-responses'
        self.artifact_directory.mkdir(parents=True, exist_ok=True)
        self.live_evaluation = {
            'case_id': approval['case_id'], 'approval_sha256': approval_sha256,
            'provider': 'deepseek', 'model': approval['model'],
            'destination_host': approval['destination_host'],
        }

    async def complete(self, request):
        request_hash = document_hash(request)
        sends = self.ledger.value['runs'][self.run_id]['sends']
        if not sends and request_hash != self.approval['planner_request_sha256']:
            fail('LIVE_PLANNER_PAYLOAD_MISMATCH')
        sequence = self.ledger.reserve(self.run_id, request_hash)
        atomic_json(self.artifact_directory / f'{sequence:04d}-request.json', request)
        try:
            response = await self.upstream.complete(request)
        except Exception as exc:
            self.ledger.unknown(self.run_id, sequence, getattr(exc, 'code', type(exc).__name__))
            raise
        atomic_json(self.artifact_directory / f'{sequence:04d}-response.json', response)
        self.ledger.settle(self.run_id, sequence, response, response.get('usage'))
        return response

    async def close(self):
        await self.upstream.close()
