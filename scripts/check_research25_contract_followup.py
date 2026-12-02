"""Bounded contract follow-up after two schema-only changes to the full run."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import uuid

from agent_a0_baseline import CHILD

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'artifacts/validation/agent-a25-20261024T075156Z-4864b2/manifest.json'
CHANGED = ['contracts/schemas/research-validation-2.5.schema.json', 'tests/python/test_research_analyst.py']


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    original = json.loads(BASE.read_text(encoding='utf-8'))
    assert all(g['exit_code'] == 0 for g in original['groups'])
    changed = sorted(n for n, h in original['source_hashes'].items() if sha(ROOT / n) != h)
    assert changed == sorted(CHANGED), changed
    folder = ROOT / 'artifacts/validation' / ('agent-a25-contract-followup-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex[:6])
    folder.mkdir()
    record = {'external_model_calls': 0, 'external_source_requests': 0, 'original_host': BASE.relative_to(ROOT).as_posix(),
              'original_host_sha256': sha(BASE), 'changed_files': changed,
              'source_sha256': {n: sha(ROOT / n) for n in CHANGED + [Path(__file__).relative_to(ROOT).as_posix()]},
              'modules': ['test_research_tools', 'test_research_effects', 'test_research_analyst']}
    env = {**os.environ, 'PYTHONPATH': str(ROOT / 'python') + os.pathsep + str(ROOT / 'tests/python'), 'PYTHONIOENCODING': 'utf-8'}
    result = subprocess.run([sys.executable, '-c', CHILD, *record['modules']], cwd=ROOT, env=env,
                            capture_output=True, timeout=35)
    record['exit_code'] = result.returncode
    for label, raw in [('stdout', result.stdout), ('stderr', result.stderr)]:
        path = folder / (label + '.log')
        path.write_bytes(raw)
    for line in result.stdout.decode('utf-8', 'replace').splitlines():
        if line.startswith('A0_RESULTS_JSON='):
            record['results'] = json.loads(line.split('=', 1)[1])
    record['source_unchanged'] = all(sha(ROOT / n) == h for n, h in record['source_sha256'].items())
    results = record.get('results', {})
    record['result'] = 'pass' if result.returncode == 0 and results.get('tests_run') == 54 and not any(results.get(k, 1) for k in ('failures', 'errors', 'skips')) and record['source_unchanged'] else 'fail'
    record['artifact_sha256'] = {p.name: sha(p) for p in folder.iterdir() if p.is_file()}
    (folder / 'manifest.json').write_text(json.dumps(record, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'result': record['result'], 'evidence': (folder / 'manifest.json').relative_to(ROOT).as_posix(),
                      'tests': results.get('tests_run')}))
    return int(record['result'] != 'pass')


if __name__ == '__main__':
    raise SystemExit(main())
