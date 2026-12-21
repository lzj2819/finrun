"""Real PostgreSQL history/legacy regressions in an owned ephemeral database."""
from __future__ import annotations
import datetime as dt
import argparse
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time
import urllib.parse
import uuid

ROOT = Path(__file__).resolve().parents[1]


def verified_investigation(path: Path) -> str:
    """Require a matching, successful separate run, never blanket-allow skipped tests."""
    manifest = json.loads(path.read_bytes())
    test = {'cashflow-pilot': 'TestReportBoundCashflowPilot',
            'all': 'TestInvestigationRealContainerFlow'}.get(manifest.get('focus'))
    log = 'go-worker-tool-postgres-e2e-stdout.log'
    raw = (path.parent / log).read_bytes()
    if (not test or manifest.get('workflow') != 'investigation' or manifest.get('result') != 'pass'
            or manifest.get('cleanup_complete') is not True
            or manifest['artifact_sha256'].get(log) != hashlib.sha256(raw).hexdigest()):
        raise ValueError('incompatible investigation evidence')
    tracked = manifest['source_sha256']
    for key in ('internal/runtimeapp/investigation_e2e_test.go' if test == 'TestInvestigationRealContainerFlow'
                else 'internal/runtimeapp/cashflow_pilot_e2e_test.go', 'internal/runtimeapp/investigation.go'):
        if tracked.get(key) != hashlib.sha256((ROOT / key).read_bytes()).hexdigest():
            raise ValueError('stale investigation evidence')
    events = [json.loads(line) for line in raw.splitlines()]
    if not any(e.get('Test') == test and e.get('Action') == 'pass'
               and e.get('Package') == 'finrun/internal/runtimeapp' for e in events):
        raise ValueError('missing passing investigation test')
    return test


def main() -> int:
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser()
    parser.add_argument('--reader-fixtures')
    parser.add_argument('--brief-fixture')
    parser.add_argument('--investigation-manifest', type=Path, action='append', default=[],
                        help='Separate isolated Docker acceptance evidence for investigation tests')
    args = parser.parse_args()
    uid = dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex[:6]
    folder = ROOT / 'artifacts/validation' / ('i1-history-pg-' + uid)
    folder.mkdir(parents=True)
    name = 'finrun-history-pg-' + uid
    record = {'stage': 'I1-postgres', 'id': uid, 'result': 'fail', 'external_model_calls': 0}
    docker = None
    try:
        endpoint = subprocess.run(['docker', 'context', 'inspect', '--format', '{{.Endpoints.docker.Host}}'], capture_output=True, check=True, timeout=15).stdout.decode().strip()
        if not (endpoint.startswith('npipe:////./pipe/') or endpoint == 'unix:///var/run/docker.sock'):
            raise RuntimeError('nonlocal Docker context rejected')
        docker = ['docker', '--host', endpoint]
        image = json.loads(subprocess.run([*docker, 'image', 'inspect', 'postgres:16-alpine'], capture_output=True, check=True, timeout=15).stdout)[0]
        if image['Os'] != 'linux' or image['Architecture'] != 'amd64':
            raise RuntimeError('PostgreSQL image platform mismatch')
        record['postgres_image_id'] = image['Id']
        env = {k:v for k,v in os.environ.items() if not k.startswith(('FINRUN_','DEEPSEEK_'))}
        if args.brief_fixture:
            env['FINRUN_BRIEF_FIXTURE'] = str(Path(args.brief_fixture).resolve())
        if args.reader_fixtures:env['FINRUN_READER_FIXTURES']=str(Path(args.reader_fixtures).resolve())
        env['POSTGRES_PASSWORD'] = secrets.token_urlsafe(36)
        subprocess.run([*docker, 'run', '-d', '--pull=never', '--name', name, '--label', 'io.finrun.project=finrun', '--label', 'io.finrun.history-validation=' + uid,
                        '--env', 'POSTGRES_PASSWORD', '--env', 'POSTGRES_USER=finrun', '--env', 'POSTGRES_DB=finrun', '--publish', '127.0.0.1::5432',
                        '--memory=512m', '--memory-swap=512m', '--cpus=1', '--pids-limit=128', '--tmpfs', '/var/lib/postgresql/data:rw,size=536870912', image['Id']], env=env, capture_output=True, check=True, timeout=20)
        for _ in range(60):
            ready = subprocess.run([*docker, 'exec', name, 'pg_isready', '-h', '127.0.0.1', '-U', 'finrun', '-d', 'finrun'], capture_output=True, timeout=15)
            if ready.returncode == 0:
                break
            time.sleep(0.2)
        else:
            raise RuntimeError('owned PostgreSQL readiness timeout')
        ports = json.loads(subprocess.run([*docker, 'inspect', '--format', '{{json .NetworkSettings.Ports}}', name], capture_output=True, check=True, timeout=15).stdout)
        env['FINRUN_TEST_DSN'] = 'postgresql://finrun:' + urllib.parse.quote(env['POSTGRES_PASSWORD']) + '@127.0.0.1:' + ports['5432/tcp'][0]['HostPort'] + '/finrun?sslmode=disable'
        env['FINRUN_S3_TEST_DSN'] = env['FINRUN_TEST_DSN']
        paths = [*sorted((ROOT / 'internal/taskstore').glob('*.go')), *sorted((ROOT / 'internal/taskstore').glob('*.sql')), *sorted((ROOT / 'internal/taskapi').glob('*.go')), *sorted((ROOT / 'internal/runtimeapp').glob('*.go'))]
        record['source_sha256'] = {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
        cmd = ['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(ROOT / 'scripts/go.ps1'), 'test', '-count=1', '-json', '-timeout=110s', './internal/taskstore', './internal/taskapi', './internal/runtimeapp']
        result = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, timeout=120)
        for kind, data in [('stdout', result.stdout), ('stderr', result.stderr)]:
            path = folder / ('go-' + kind + '.log')
            path.write_bytes(data)
            record[kind] = {'path': path.relative_to(ROOT).as_posix(), 'sha256': hashlib.sha256(data).hexdigest()}
        record['exit_code'] = result.returncode
        actions = []
        for line in result.stdout.splitlines():
            try:
                value = json.loads(line)
            except ValueError:
                continue
            if value.get('Test') and value.get('Action') in ('pass', 'fail', 'skip'):
                actions.append({k: value[k] for k in ('Action', 'Package', 'Test')})
        record['tests'] = actions
        record['source_unchanged_during_check'] = all(hashlib.sha256((ROOT / p).read_bytes()).hexdigest() == digest for p, digest in record['source_sha256'].items())
        opt_in = {'TestReader3PythonGeneratedExports','TestResearchV28RecoveryApprovedLive','TestResearchV28Reading3ApprovedLive','TestResearchV28LocalLiveContainerGate','TestResearchV28ApprovedLive','TestResearchV28RealContainerFlow','TestResearchV26ApprovedLive','TestResearchV27ApprovedLive','TestResearchV26RealContainerFlow','TestResearchV27RealContainerFlow','TestResearchV25ApprovedLive','TestResearchV25RealContainerFlow','TestResearchV24ApprovedLive','TestResearchV24RealContainerFlow','TestResearchV2RealContainerFlow', 'TestResearchV23RealContainerFlow', 'TestResearchV22RealContainerFlow','TestResearchV21RealContainerFlow', 'TestResearchV2ApprovedLive', 'TestResearchV21ApprovedLive', 'TestResearchV22ApprovedLive', 'TestResearchV23ApprovedLive'}
        verified = {verified_investigation(path): str(path) for path in args.investigation_manifest}
        record['separately_verified'] = verified
        opt_in.update(verified)
        record['separate_opt_in_skips'] = [t for t in actions if t['Action']=='skip' and t['Test'] in opt_in]
        record['result'] = 'pass' if result.returncode == 0 and record['source_unchanged_during_check'] and not any(t['Action']=='fail' or t['Action']=='skip' and t['Test'] not in opt_in for t in actions) else 'fail'
    except subprocess.TimeoutExpired as exc:
        record['error'] = 'TimeoutExpired: bounded isolated PostgreSQL check'
        for kind, raw in [('stdout', exc.stdout), ('stderr', exc.stderr)]:
            data = raw or b''
            if isinstance(data, str): data = data.encode('utf-8')
            path = folder / ('partial-' + kind + '.log')
            path.write_bytes(data)
            record['partial_' + kind] = {'path': path.relative_to(ROOT).as_posix(), 'sha256': hashlib.sha256(data).hexdigest()}
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        # CalledProcessError does not print the environment or database password.
        record['error'] = type(exc).__name__ + ': ' + str(exc)
    finally:
        if docker:
            cleanup = subprocess.run([*docker, 'rm', '-f', name], capture_output=True, timeout=25)
            record['owned_postgres_removed'] = cleanup.returncode == 0
            if cleanup.returncode:
                record['result'] = 'fail'
        record['checked_at'] = dt.datetime.now(dt.timezone.utc).isoformat()
        with (folder / 'manifest.json').open('x', encoding='utf-8') as out:
            json.dump(record, out, ensure_ascii=False, indent=2)
            out.write('\n')
        print(json.dumps({'result': record['result'], 'evidence': str(folder / 'manifest.json'), 'test_results': len(record.get('tests', [])), 'error': record.get('error')}, ensure_ascii=False))
    return 0 if record['result'] == 'pass' else 1


if __name__ == '__main__':
    raise SystemExit(main())
