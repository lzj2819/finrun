"""Independent compact decoding/source and SDK-wire replay; no network."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMPACT = ROOT / 'artifacts/validation/financial-evidence-stage5-compact-20261102-r1'
PROVIDER = ROOT / 'artifacts/validation/financial-evidence-provider-capacity-20261102-r1'
SOURCE = ROOT / 'artifacts/validation/financial-evidence-stage5-preparation-20261102-r1/comparison-pack-r7'


def load(path):
    return json.loads(path.read_text(encoding='utf-8'))


def sha(data):
    return hashlib.sha256(data).hexdigest()


def decode(packed):
    # Deliberately do not import the compression implementation.
    def walk(node):
        if type(node) is list:
            return [walk(v) for v in node]
        if type(node) is dict:
            if list(node) == ['~']:
                return packed['strings'][node['~']]
            return {packed['keys'][int(k)]: walk(v) for k, v in node.items()}
        return node
    return walk(packed['data'])


def main():
    cases = []
    for ticker in ('AAPL', 'MSFT'):
        for arm in ('B', 'C'):
            path = COMPACT / ticker / (arm + '_candidate.json')
            compact, original = load(path), load(SOURCE / ticker / (arm + '_candidate.json'))
            if decode(compact['evidence']) != original['evidence'] or compact['common_task'] != original['common_task']:
                raise ValueError('LOSS_OR_COMMON_TASK_CHANGE')
            measured = PROVIDER / (ticker + '-' + arm)
            measurement, wire = load(measured / 'measurement.json'), (measured / 'request-wire.json').read_bytes()
            if measurement['candidate_sha256'] != sha(path.read_bytes()) or measurement['wire_sha256'] != sha(wire) or measurement['wire_bytes'] != len(wire):
                raise ValueError('MEASUREMENT_CHANGED')
            request = json.loads(wire)
            if json.loads(request['messages'][1]['content']) != compact or request['thinking'] != {'type': 'disabled'}:
                raise ValueError('WIRE_CONTENT_CHANGED')
            if measurement['real_model_calls'] != 0 or measurement['live_execution_allowed']:
                raise ValueError('WRONG_EXECUTION_PROVENANCE')
            cases.append({'ticker': ticker, 'arm': arm, 'complete_evidence_equal': True,
                          'wire_bytes': len(wire), 'offline_tokens': measurement['offline_chat_template_tokens'],
                          'server_equivalence_verified': False})
    files = []
    for directory in (COMPACT, PROVIDER):
        for path in sorted(directory.rglob('*')):
            if path.is_file():
                raw = path.read_bytes()
                files.append({'path': path.relative_to(ROOT).as_posix(), 'bytes': len(raw), 'sha256': sha(raw)})
    result = {'passed': True, 'cases': cases, 'scope': 'lossless program equivalence and SDK capture, not model comprehension or research quality',
              'real_model_calls': 0, 'files_before_audit': files}
    with (PROVIDER / 'independent-audit.json').open('x', encoding='utf-8') as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
    print(json.dumps({'passed': True, 'cases': len(cases)}))


if __name__ == '__main__':
    main()
