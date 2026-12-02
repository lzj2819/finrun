"""Repeat affected public effect/diagnostic checks after final prefix audit."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import uuid

from agent_a0_baseline import CHILD

ROOT = Path(__file__).resolve().parents[1]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    original = ROOT / 'artifacts/validation/agent-a26-20261024T113849Z-b06c61/manifest.json'
    host = json.loads(original.read_text('utf-8'))
    changed = sorted(n for n, h in host['source_hashes'].items() if sha(ROOT / n) != h)
    assert changed == sorted(['scripts/build_agent_image.py', 'contracts/schemas/research-effect-request-2.6.schema.json',
                               'tests/python/test_research_reviewer_repair.py']), changed
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex[:6]
    folder = ROOT / 'artifacts/validation' / ('agent-a26-contract-followup-' + stamp)
    folder.mkdir()
    paths = [ROOT / n for n in changed if n != 'scripts/build_agent_image.py'] + [Path(__file__)]
    hashes = {p.relative_to(ROOT).as_posix(): sha(p) for p in paths}
    result = subprocess.run([sys.executable, '-c', CHILD, 'test_research_effects', 'test_research_reviewer',
                             'test_research_reviewer_repair', 'test_contract_schema'], cwd=ROOT, capture_output=True, timeout=35)
    (folder / 'stdout.log').write_bytes(result.stdout)
    (folder / 'stderr.log').write_bytes(result.stderr)
    counts = next(json.loads(line.split('=', 1)[1]) for line in result.stdout.decode().splitlines() if line.startswith('A0_RESULTS_JSON='))
    unchanged = all(sha(ROOT / n) == h for n, h in hashes.items())
    record = {'result': 'pass' if result.returncode == 0 and unchanged else 'fail',
        'original_host': original.relative_to(ROOT).as_posix(), 'original_host_sha256': sha(original),
        'changed_files': changed, 'results': counts, 'source_unchanged': unchanged, 'source_sha256': hashes,
        'external_model_calls': 0, 'external_source_requests': 0,
        'note': 'Repeated affected tests, not additional unique tests. Runtime/image code unchanged; build-only change has its own follow-up.',
        'artifact_sha256': {p.name: sha(p) for p in folder.iterdir() if p.is_file()}}
    (folder / 'manifest.json').write_text(json.dumps(record, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'result': record['result'], 'tests_run': counts['tests_run'], 'evidence': (folder / 'manifest.json').relative_to(ROOT).as_posix()}))


if __name__ == '__main__':
    main()
