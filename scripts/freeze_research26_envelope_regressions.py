"""Freeze original 2.6 responses and dispatch hashes; no provider or source access."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / 'artifacts/validation/agent-a26-live-20261024T121434Z-736c53'


def main():
    original = FOLDER / 'manifest.json'
    manifest = json.loads(original.read_text('utf-8'))
    assert manifest['result'] == 'fail' and manifest['durable_budget']['sends_reserved'] == 15
    fixture = {'schema_version': 'research-envelope-regressions.2.7', 'source_manifest': original.relative_to(ROOT).as_posix(),
               'source_manifest_sha256': hashlib.sha256(original.read_bytes()).hexdigest(),
               'budget': manifest['durable_budget'], 'cases': {}, 'external_model_calls': 0}
    for market in ('CN', 'HK', 'US'):
        detail = json.loads((FOLDER / (market + '-detail.json')).read_text('utf-8'))
        case = {'run_id': detail['run']['id'], 'error_code': detail['error_code'],
                'frozen': json.loads((FOLDER / 'frozen-inputs' / (market + '.json')).read_text('utf-8')),
                'steps': [], 'objects': {}}
        for step in detail['data']['trace']['steps']:
            ref = step.get('result_ref')
            if not ref or not step['step'].startswith('r_'):
                continue
            raw = (ROOT / '.cache/agent-a26-live-artifacts/history/objects' / ref[:2] / ref).read_bytes()
            assert hashlib.sha256(raw).hexdigest() == ref
            case['objects'][ref] = raw.decode('utf-8')
            case['steps'].append({k: step[k] for k in ('step', 'kind', 'input_hash', 'result_ref')})
        fixture['cases'][market] = case
    path = ROOT / 'contracts/fixtures/research-2.7-envelope-regressions.json'
    with path.open('x', encoding='utf-8') as out:
        json.dump(fixture, out, ensure_ascii=False, indent=2)
        out.write('\n')
    print(json.dumps({'fixture': path.relative_to(ROOT).as_posix(), 'bytes': path.stat().st_size,
                      'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}))


if __name__ == '__main__':
    main()
