"""Owned Linux image, SDK, real-source -> Go freeze -> ACK evidence.

Live data acquisition is explicit (--live); no model configuration is read.
Only containers created with this invocation's random names are removed.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import time
import uuid

import httpx
from build_history_data_image import proxy_environment

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser()
    parser.add_argument('--image', required=True)
    parser.add_argument('--worker-image', help='Fixed agent image for its separate network-disabled test suite')
    parser.add_argument('--live', action='store_true')
    parser.add_argument('--analysis', action='store_true', help='Validate companion industry/fiscal evidence')
    args = parser.parse_args()
    uid = dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex[:6]
    folder = ROOT / 'artifacts/validation' / ('i1-history-container-' + uid)
    folder.mkdir(parents=True)
    record = {'stage': 'I1-container', 'id': uid, 'result': 'fail', 'checks': [], 'external_model_calls': 0, 'live_sources': args.live, 'cleanup': []}
    containers = []
    docker = None

    def execute(argv, *, timeout=45, env=None, label='command', check=True):
        result = subprocess.run(argv, capture_output=True, timeout=timeout, env=env)
        paths = {}
        for kind, data in [('stdout', result.stdout), ('stderr', result.stderr)]:
            target = folder / f'{label}-{kind}.log'
            if target.exists():
                raise RuntimeError('evidence attachment name reused')
            target.write_bytes(data)
            paths[kind] = {'path': target.relative_to(ROOT).as_posix(), 'sha256': hashlib.sha256(data).hexdigest()}
        record['checks'].append({'name': label, 'exit_code': result.returncode, 'logs': paths})
        if check and result.returncode:
            raise RuntimeError(label + ' failed; retained logs')
        return result

    try:
        endpoint = subprocess.run(['docker', 'context', 'inspect', '--format', '{{.Endpoints.docker.Host}}'], capture_output=True, check=True, timeout=15).stdout.decode().strip()
        if not (endpoint.startswith('npipe:////./pipe/') or endpoint == 'unix:///var/run/docker.sock'):
            raise RuntimeError('nonlocal Docker context rejected')
        docker = ['docker', '--host', endpoint]
        image = json.loads(subprocess.run([*docker, 'image', 'inspect', args.image], capture_output=True, check=True, timeout=15).stdout)[0]
        if image['Id'] != args.image or image['Os'] != 'linux' or image['Architecture'] != 'amd64':
            raise RuntimeError('image must be fixed Linux amd64 content ID')
        record['image_id'] = image['Id']
        policy = ['--pull=never', '--read-only', '--cap-drop=ALL', '--security-opt=no-new-privileges=true', '--memory=1g', '--memory-swap=1g', '--cpus=1', '--pids-limit=128', '--tmpfs', '/tmp:rw,size=268435456,mode=1777', '--label', 'io.finrun.project=finrun', '--label', 'io.finrun.history-validation=' + uid]
        name = 'finrun-history-tests-' + uid
        containers.append(name)
        probe = "import importlib.metadata,json,os,subprocess,sys; assert os.getuid()==10001; subprocess.run([os.environ['FINRUN_SDK_PYTHON'],'-c',\"import akshare,edgar,importlib.metadata; print(importlib.metadata.version('akshare'),importlib.metadata.version('edgartools'))\"],check=True); result=subprocess.run([sys.executable,'-m','unittest','test_history_data','test_history_analysis','test_history_quota','test_history_identity','test_history_hk_mapping'],env={**os.environ,'PYTHONPATH':'/opt/finrun/python:/testsrc/tests/python'}); raise SystemExit(result.returncode)"
        execute([*docker, 'run', '--name', name, *policy, '--network=none', '--mount', f'type=bind,source={ROOT / "tests/python"},target=/testsrc/tests/python,readonly', '--mount', f'type=bind,source={ROOT / "contracts"},target=/testsrc/contracts,readonly', '--entrypoint', 'python', args.image, '-c', probe], timeout=60, label='linux-sdk-and-tests')
        if args.worker_image:
            worker = json.loads(subprocess.run([*docker,'image','inspect',args.worker_image],capture_output=True,check=True,timeout=15).stdout)[0]
            if worker['Id'] != args.worker_image or worker['Os'] != 'linux':raise RuntimeError('worker image must be fixed Linux content ID')
            record['worker_image_id']=worker['Id'];name='finrun-history-agent-tests-'+uid;containers.append(name)
            execute([*docker,'run','--name',name,*policy,'--network=none','--mount',f'type=bind,source={ROOT / "tests/python"},target=/testsrc/tests/python,readonly','--mount',f'type=bind,source={ROOT / "contracts"},target=/testsrc/contracts,readonly','--env','PYTHONPATH=/opt/finrun/python:/testsrc/tests/python','--entrypoint','python',args.worker_image,'-m','unittest','test_history_metrics','test_history_reports','test_history_worker','test_history_workflow','test_agent_controls','test_agent_workflow','test_agent_monitor_context'],timeout=90,label='linux-agent-tools-and-workflow')
        if args.live:
            sys.path.insert(0, str(ROOT / 'python'))
            from finrun_data.history_provider import sec_user_agent
            env = proxy_environment()
            env['FINRUN_DATA_TOKEN'] = secrets.token_urlsafe(36)
            env['SEC_USER_AGENT'] = sec_user_agent()
            volume = 'finrun-history-cache-' + uid
            execute([*docker, 'volume', 'create', '--label', 'io.finrun.project=finrun', '--label', 'io.finrun.history-validation=' + uid, volume], label='cache-volume')
            record['retained_cache_volume'] = volume
            helper = 'finrun-history-init-' + uid
            containers.append(helper)
            execute([*docker, 'run', '--name', helper, *policy, '--network=none', '--user', '0:0', '--cap-add=CHOWN', '--mount', f'type=volume,source={volume},target=/var/lib/finrun-history', '--entrypoint', 'python', args.image, '-c', "import os; os.chmod('/var/lib/finrun-history',0o700); os.chown('/var/lib/finrun-history',10001,10001)"], label='cache-uid')
            with socket.socket() as listener:
                listener.bind(('127.0.0.1', 0))
                port = listener.getsockname()[1]
            server = 'finrun-history-data-' + uid
            containers.append(server)
            execute([*docker, 'run', '-d', '--name', server, *policy, '--publish', f'127.0.0.1:{port}:8090', '--mount', f'type=volume,source={volume},target=/var/lib/finrun-history', '--env', 'FINRUN_DATA_TOKEN', '--env', 'SEC_USER_AGENT', '--env', 'HTTP_PROXY', '--env', 'HTTPS_PROXY', '--env', 'NO_PROXY', args.image], env=env, label='service-start')
            base = f'http://127.0.0.1:{port}'
            with httpx.Client(base_url=base, timeout=3, trust_env=False) as client:
                for _ in range(60):
                    try:
                        response = client.get('/healthz')
                        if response.status_code == 200:
                            break
                    except httpx.HTTPError:
                        pass
                    time.sleep(0.2)
                else:
                    raise RuntimeError('owned data service readiness timeout')
                assert client.post('/v1/operations', json={}).status_code == 401
                for market, code in [('CN', '600519'), ('HK', '00700'), ('US', 'AAPL')]:
                    first = None
                    for refresh in [True, False]:
                        case = market.lower() + ('-network' if refresh else '-cache')
                        run = 'i1-' + uuid.uuid4().hex
                        artifact_root = folder / 'frozen'
                        argv = [str(ROOT / '.cache/finrun-history.exe'), '--url', base, '--market', market, '--code', code, '--run', run, '--artifacts', str(artifact_root)]
                        if refresh:
                            argv.append('--refresh')
                        if args.analysis:
                            argv.append('--analysis')
                        result = execute(argv, timeout=175, env=env, label=case)
                        summary = json.loads(result.stdout)
                        assert summary['status'] == 'completed' and summary['acked'] and summary['exit_confirmed']
                        frozen = summary['frozen']
                        ref = frozen['envelope']
                        path = artifact_root / 'history/objects' / ref['sha256'][:2] / ref['sha256']
                        raw = path.read_bytes()
                        assert len(raw) == ref['size_bytes'] and hashlib.sha256(raw).hexdigest() == ref['sha256']
                        value = json.loads(raw)
                        state = value['cache']
                        if args.analysis:
                            analysis_ref=frozen['analysis_envelope']
                            analysis_path=artifact_root/'history/objects'/analysis_ref['sha256'][:2]/analysis_ref['sha256']
                            analysis_raw=analysis_path.read_bytes()
                            assert hashlib.sha256(analysis_raw).hexdigest()==analysis_ref['sha256']
                            companion=json.loads(analysis_raw)
                            state=companion['cache']
                            assert companion['metadata']['eligibility']['state']=='nonfinancial'
                        assert state['state'] == ('network' if refresh else 'hit')
                        assert len(value['dataset']['periods'])==20 and len(value['dataset']['display_periods'])==12
                        if refresh:
                            first = value['input_hash']
                        else:
                            assert value['input_hash'] == first and state['requests_this_call'] == 0
                        status = client.get('/v1/operations/' + summary['operation_id'], headers={'x-finrun-token': env['FINRUN_DATA_TOKEN'], 'x-finrun-instance': summary['instance_id']})
                        assert status.status_code == 410
                        record.setdefault('cases', []).append({'market': market, 'code': code, 'analysis': args.analysis, 'cache_state': state['state'], 'input_hash': value['input_hash'], 'fetched_periods': len(value['dataset']['periods']), 'display_periods': len(value['dataset']['display_periods']), 'quality': value['quality'], 'requests_this_call': state['requests_this_call'], 'go_frozen': frozen, 'receipt_ref': summary['receipt_ref'], 'acked': True})
                        print(json.dumps({'case': case, 'result': 'pass', 'quality': value['quality']}, ensure_ascii=True), flush=True)
        record['result'] = 'pass'
    except (OSError, RuntimeError, ValueError, AssertionError, subprocess.SubprocessError, httpx.HTTPError) as exc:
        record['error'] = type(exc).__name__ + ': ' + str(exc)
    finally:
        if docker:
            for name in reversed(containers):
                result = subprocess.run([*docker, 'rm', '-f', name], capture_output=True, timeout=25)
                record['cleanup'].append({'container': name, 'removed': result.returncode == 0})
        record['checked_at'] = dt.datetime.now(dt.timezone.utc).isoformat()
        if not all(r['removed'] for r in record['cleanup']):
            record['result'] = 'fail'
        with (folder / 'manifest.json').open('x', encoding='utf-8') as out:
            json.dump(record, out, ensure_ascii=False, indent=2)
            out.write('\n')
        print(json.dumps({'result': record['result'], 'evidence': str(folder / 'manifest.json'), 'cases': len(record.get('cases', [])), 'error': record.get('error')}, ensure_ascii=False), flush=True)
    return 0 if record['result'] == 'pass' else 1


if __name__ == '__main__':
    raise SystemExit(main())
