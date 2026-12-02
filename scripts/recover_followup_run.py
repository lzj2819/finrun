"""从已保存真实回复恢复预算耗尽run；只离线回放，不新增模型调用。"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

import jsonschema

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'python'))
from finrun_agent.investigation import replay_investigation

STEPS = ('planner_1', 'analyst_1', 'analyst_2', 'reviewer_1', 'reviewer_2')


def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def write(path, value):
    with Path(path).open('x', encoding='utf-8', newline='\n') as file:
        json.dump(value, file, ensure_ascii=False, indent=2, sort_keys=True)
        file.write('\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run_directory', type=Path)
    parser.add_argument('--input', required=True, type=Path)
    parser.add_argument('--approval', required=True, type=Path)
    args = parser.parse_args()
    directory = args.run_directory
    original = load(directory / 'result.json')
    if original.get('error_code') != 'REVISION_BUDGET_EXCEEDED':
        raise ValueError('ONLY_REVISION_BUDGET_RECOVERY_SUPPORTED')
    value = load(args.input)
    approval = load(args.approval)
    ledger = load(directory.parent / 'scope-ledger.json')
    sends = ledger['runs'][approval['run_id']]['sends']
    responses = []
    for index, send in enumerate(sends, 1):
        response = load(directory / 'model-responses' / f'{index:04d}-response.json')
        response.pop('content_hash', None)
        responses.append({'step': STEPS[index - 1], 'request_hash': send['request_hash'],
                          'response_hash': send['response_hash'], 'response': response})
    replay = {
        'schema_version': 'investigation-replay.1',
        'snapshot': value['snapshot'], 'documents': value['documents'], 'manifests': value['manifests'],
        'model': responses[0]['response']['model'], 'evaluation_mode': 'live_evaluation',
        'live_evaluation': {'case_id': approval['case_id'],
                            'approval_sha256': hashlib.sha256(args.approval.read_bytes()).hexdigest(),
                            'provider': 'deepseek', 'model': approval['model'],
                            'destination_host': approval['destination_host']},
        'responses': responses,
    }
    result = replay_investigation(replay)
    schema = load(ROOT / 'contracts/schemas/investigation-live-evaluation-report.schema.json')
    jsonschema.validate(result['report'], schema)
    write(directory / 'replay.json', result['replay'])
    write(directory / 'report.json', result['report'])
    if replay_investigation(result['replay'])['report'] != result['report']:
        raise ValueError('RECOVERED_REPLAY_MISMATCH')
    recovery = {
        'schema_version': 'investigation-live-recovery.1',
        'result': 'recovered_offline', 'original_error_code': original['error_code'],
        'new_model_calls': 0, 'report_status': result['report']['status'],
        'model_calls': result['report']['model_calls'],
        'accepted_claims': len(result['report']['claims']),
        'unresolved_questions': len(result['report']['unresolved']),
        'review_fallbacks': result['report']['live_evaluation']['review_fallbacks'],
        'production_dispatch': False,
    }
    write(directory / 'recovery.json', recovery)
    print(json.dumps(recovery, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
