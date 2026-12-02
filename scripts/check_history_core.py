"""Append-only host evidence for the history core; no source/model requests."""
from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    uid = dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex[:6]
    folder = ROOT / 'artifacts/validation' / ('i1-history-core-' + uid)
    folder.mkdir(parents=True)
    source = sorted({p for directory, patterns in [('internal', ('*.go','*.sql','*.js','*.html','*.css')), ('cmd', ('*.go',)), ('python', ('*.py',)), ('contracts', ('*.json','*.go')), ('tests/python', ('test_*.py',))] for pattern in patterns for p in (ROOT/directory).rglob(pattern)})
    before = {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in source}
    ps = ['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(ROOT / 'scripts/go.ps1')]
    jobs = {'go-test': [*ps, 'test', '-json', './...'],
            'go-build': [*ps, 'build', './...'],
            'go-vet': [*ps, 'vet', './...'],
            'python-all': [sys.executable, '-m', 'unittest', 'discover', '-s', 'tests/python', '-p', 'test_*.py']}
    env = os.environ.copy()
    env['PYTHONPATH'] = str(ROOT / 'python')
    def run(item):
        name, cmd = item
        try:
            result = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, timeout=180)
            code, out, err = result.returncode, result.stdout, result.stderr
        except subprocess.TimeoutExpired as exc:
            code, out, err = -1, exc.stdout or b'', (exc.stderr or b'') + b'\nHOST_TEST_TIMEOUT\n'
        attachments = {}
        for kind, body in [('stdout', out), ('stderr', err)]:
            path = folder / (name + '-' + kind + '.log')
            path.write_bytes(body)
            attachments[kind] = {'path': path.relative_to(ROOT).as_posix(), 'sha256': hashlib.sha256(body).hexdigest()}
        return name, {'command': cmd, 'exit_code': code, 'result': 'pass' if code == 0 else 'fail', 'logs': attachments}
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = dict(pool.map(run, jobs.items()))
    unchanged = all(hashlib.sha256((ROOT / p).read_bytes()).hexdigest() == digest for p, digest in before.items())
    report = {'stage': 'I1-core-host', 'id': uid, 'checked_at': dt.datetime.now(dt.timezone.utc).isoformat(),
              'result': 'pass' if unchanged and all(r['result'] == 'pass' for r in results.values()) else 'fail',
              'source_unchanged_during_check': unchanged, 'source_sha256': before, 'checks': results,
              'limitations': ['No PostgreSQL/Docker/browser/live-source/live-model assertions in this host check.', 'Optional historical D1 artifacts are read-only; missing artifacts produce explicit test skips.']}
    with (folder / 'manifest.json').open('x', encoding='utf-8') as out:
        json.dump(report, out, ensure_ascii=False, indent=2)
        out.write('\n')
    print(json.dumps({'result': report['result'], 'evidence': str(folder / 'manifest.json'), 'checks': {k: v['result'] for k, v in results.items()}}, ensure_ascii=False))
    return 0 if report['result'] == 'pass' else 1


if __name__ == '__main__':
    raise SystemExit(main())
