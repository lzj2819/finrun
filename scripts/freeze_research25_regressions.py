"""Freeze exact approved 2.5 replies and hashes, without model/source calls."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    folder = ROOT / 'artifacts/validation/agent-a25-live-20261024T081128Z-7b6345'
    manifest = json.loads((folder / 'manifest.json').read_text('utf-8'))
    objects = ROOT / '.cache/agent-a25-live-artifacts/history/objects'
    record = {'source_manifest': (folder / 'manifest.json').relative_to(ROOT).as_posix(),
              'source_manifest_sha256': hashlib.sha256((folder / 'manifest.json').read_bytes()).hexdigest(),
              'original_result': manifest['result'], 'budget': manifest['durable_budget'],
              'external_model_calls': 0, 'external_source_requests': 0, 'cases': {}}
    original_bytes = {}
    for market in ('CN', 'HK', 'US'):
        detail = json.loads((folder / (market + '-detail.json')).read_text('utf-8'))
        case = {'frozen': json.loads((folder / 'frozen-inputs' / (market + '.json')).read_text('utf-8')),
                'run_id': detail['run']['id'], 'requests': [], 'model_responses': [], 'admissions': []}
        for step in detail['data']['trace']['steps']:
            if step['kind'] == 'model':
                case['requests'].append({'step': step['step'], 'input_hash': step['input_hash']})
            if not step.get('result_ref') or not step['step'].startswith(('r_planner_', 'r_analyst_', 'r_reviewer_', 'r_accept_')):
                continue
            ref = step['result_ref']
            raw = (objects / ref[:2] / ref).read_bytes()
            assert hashlib.sha256(raw).hexdigest() == ref
            value = json.loads(raw)
            original_bytes[ref] = raw.decode('utf-8')
            key = 'admissions' if step['step'].startswith('r_accept_') else 'model_responses'
            case[key].append({'step': step['step'], 'artifact_ref': ref,
                              'value': value['stdout']['result'] if key == 'admissions' else value})
        record['cases'][market] = case
    assert sum(len(c['requests']) for c in record['cases'].values()) == 16
    path = ROOT / 'contracts/fixtures/research-2.6-reviewer-regressions.json'
    with path.open('x', encoding='utf-8') as out:
        json.dump(record, out, ensure_ascii=False, indent=2)
        out.write('\n')
    with (path.parent / 'research-2.6-reviewer-artifacts.json').open('x', encoding='utf-8') as out:
        json.dump(original_bytes, out, ensure_ascii=False, indent=2)
        out.write('\n')
    print(json.dumps({'fixture': path.relative_to(ROOT).as_posix(), 'model_responses': 16, 'external_model_calls': 0}))


if __name__ == '__main__':
    main()
