"""执行已批准的单个真实调查评测run；最多5次发送，不重试、不接生产。"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
from pathlib import Path
import sys

import jsonschema

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'python'), str(ROOT / 'scripts')]

from finrun_agent.investigation import replay_investigation, run_investigation
from finrun_agent.investigation_live import LiveEvaluationModel, ScopeLedger
from finrun_agent.model import DeepSeekModel, ModelConfig
from finrun_agent.research_validation import document_hash
from model_settings import load as load_settings


def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_json(path, value):
    with Path(path).open('x', encoding='utf-8', newline='\n') as file:
        json.dump(value, file, ensure_ascii=False, indent=2, sort_keys=True)
        file.write('\n')


async def execute(directory, market, approval_name):
    approval = load(directory / approval_name)
    value = load(directory / f'{market}-input.json')
    planner = load(directory / f'{market}-planner-request.json')
    if (approval.get('input_sha256') != sha(directory / f'{market}-input.json')
            or approval.get('planner_request_sha256') != document_hash(planner)
            or approval.get('max_sends_this_run') != 5):
        raise ValueError('LIVE_APPROVAL_BINDING_MISMATCH')
    run_id = approval['run_id']
    run_directory = directory / run_id
    run_directory.mkdir(exist_ok=False)
    settings = load_settings()
    upstream = DeepSeekModel(ModelConfig(
        api_key=settings.key, model=settings.model,
        request_bytes=512 * 1024, response_bytes=2 * 1024 * 1024, timeout_seconds=120))
    ledger = ScopeLedger(directory / 'scope-ledger.json', approval.get('scope_id', 'm5-investigation-live-20261115'))
    ledger.create_run(run_id)
    model = LiveEvaluationModel(upstream, ledger, run_id, approval, sha(directory / approval_name))
    try:
        result = await run_investigation(value['snapshot'], value['documents'], value['manifests'], model)
    finally:
        await model.close()
    schema = load(ROOT / 'contracts/schemas/investigation-live-evaluation-report.schema.json')
    jsonschema.validate(result['report'], schema)
    write_json(run_directory / 'report.json', result['report'])
    write_json(run_directory / 'replay.json', result['replay'])
    return result, run_directory, ledger


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    parser.add_argument('--market', choices=('CN', 'HK', 'US'), default='US')
    parser.add_argument('--approval', default='approval.json')
    args = parser.parse_args()
    directory = args.directory if args.directory.is_absolute() else ROOT / args.directory
    outcome = 'failed'
    try:
        result, run_directory, ledger = asyncio.run(execute(directory, args.market, args.approval))
        saved = load(run_directory / 'replay.json')
        if replay_investigation(saved)['report'] != result['report']:
            raise ValueError('LIVE_REPLAY_REPORT_MISMATCH')
        outcome = 'passed'
        report = result['report']
        summary = {'result': outcome, 'status': report['status'],
                   'model_calls': report['model_calls'], 'content_hash': report['content_hash'],
                   'accepted_claims': len(report['claims']),
                   'unresolved_questions': len(report['unresolved'])}
    except Exception as exc:
        code = getattr(exc, 'code', type(exc).__name__)
        run_id = load(directory / args.approval)['run_id']
        run_directory = directory / run_id
        run_directory.mkdir(exist_ok=True)
        summary = {'result': 'failed', 'error_code': code, 'retry': False}
        print(json.dumps(summary, ensure_ascii=False))
    ledger_path = directory / 'scope-ledger.json'
    saved_ledger = load(ledger_path) if ledger_path.exists() else {'runs': {}}
    summary.update({'schema_version': 'investigation-live-run-result.1',
                    'external_model_calls': sum(len(run['sends']) for run in saved_ledger['runs'].values()),
                    'production_dispatch': False, 'replay_verified': outcome == 'passed'})
    write_json(run_directory / 'result.json', summary)
    rows = [{'path': name, 'sha256': sha(run_directory / name)}
            for name in ('report.json', 'replay.json') if (run_directory / name).exists()]
    rows.append({'path': 'result.json', 'sha256': sha(run_directory / 'result.json')})
    if (directory / 'scope-ledger.json').exists():
        rows.append({'path': '../scope-ledger.json', 'sha256': sha(directory / 'scope-ledger.json')})
    write_json(run_directory / 'manifest.json', {
        'schema_version': 'investigation-live-run-manifest.1', 'result': outcome,
        'artifacts': rows, 'production_dispatch': False})
    print(json.dumps({**summary, 'output': str(run_directory)}, ensure_ascii=False, indent=2))
    return 0 if outcome == 'passed' else 1


if __name__ == '__main__':
    raise SystemExit(main())
