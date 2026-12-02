"""Prepare exact Linux SDK wheels, then build the isolated history data image.

Existing S2/S6 locks, tags and evidence are never rewritten. Network use is
limited to the explicit prepare step; the image build itself is offline.
"""
from __future__ import annotations

import argparse
import datetime as dt
from email.parser import BytesParser
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import urllib.parse
import urllib.request
import uuid
import zipfile

ROOT = Path(__file__).resolve().parents[1]
WHEELS = ROOT / '.cache/history-linux-wheels'
LOCK = ROOT / 'deploy/requirements-history-sdk-linux-py312.lock'


def command(args: list[str], *, timeout=120, env=None) -> str:
    result = subprocess.run(args, capture_output=True, timeout=timeout, env=env)
    # Pip is invoked without credentials/index overrides. Do not reflect proxy
    # configuration or unrelated process environment into evidence.
    if result.returncode:
        raise RuntimeError(result.stderr.decode('utf-8', 'replace')[-4000:] or 'command failed')
    return result.stdout.decode('utf-8', 'replace').strip()


def proxy_environment() -> dict[str, str]:
    env = os.environ.copy()
    for key, value in urllib.request.getproxies().items():
        if key in ('http', 'https'):
            parsed = urllib.parse.urlsplit(value)
            if parsed.hostname in ('localhost', '127.0.0.1', '::1'):
                value = urllib.parse.urlunsplit((parsed.scheme, 'host.docker.internal' + (':' + str(parsed.port) if parsed.port else ''), parsed.path, parsed.query, parsed.fragment))
            env[key.upper() + '_PROXY'] = value
    env['NO_PROXY'] = 'localhost,127.0.0.1,host.docker.internal'
    return env


def wheel_lock() -> tuple[str, list[dict]]:
    entries, seen = [], set()
    for path in sorted(WHEELS.glob('*.whl')):
        with zipfile.ZipFile(path) as wheel:
            names = [n for n in wheel.namelist() if n.endswith('.dist-info/METADATA')]
            if len(names) != 1:
                raise RuntimeError('ambiguous wheel metadata')
            meta = BytesParser().parsebytes(wheel.read(names[0]))
        name = re.sub(r'[-_.]+', '-', meta['Name']).lower()
        if name in seen:
            raise RuntimeError('multiple wheels for one SDK dependency; preserve cache and resolve explicitly')
        seen.add(name)
        entries.append({'name': name, 'version': meta['Version'], 'wheel': path.name, 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()})
    versions = {e['name']: e['version'] for e in entries}
    if versions.get('akshare') != '1.19.1' or versions.get('edgartools') != '5.62.0':
        raise RuntimeError('SDK wheel set does not contain approved versions')
    text = '# Linux amd64 / CPython 3.12; isolated SDK venv, inspected wheel hashes.\n'
    text += '\n'.join(f"{e['name']}=={e['version']} --hash=sha256:{e['sha256']}" for e in entries) + '\n'
    return text, entries


def main() -> int:
    if hasattr(__import__('sys').stdout, 'reconfigure'):
        __import__('sys').stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser()
    parser.add_argument('--prepare', action='store_true', help='Download wheels in a Linux Python3.12 container')
    args = parser.parse_args()
    uid = uuid.uuid4().hex[:12]
    record = {'stage': 'I1', 'kind': 'history-data-image', 'id': uid, 'result': 'fail', 'checked_at': dt.datetime.now(dt.timezone.utc).isoformat()}
    context = ROOT / '.cache' / ('history-data-build-' + uid)
    context.mkdir(parents=True)
    try:
        endpoint = command(['docker', 'context', 'inspect', '--format', '{{.Endpoints.docker.Host}}'], timeout=15)
        if not (endpoint.startswith('npipe:////./pipe/') or endpoint == 'unix:///var/run/docker.sock'):
            raise RuntimeError('only local Docker Engine is supported')
        docker = ['docker', '--host', endpoint]
        base = json.loads((ROOT / 'deploy/base-image.json').read_text())['local_image_id']
        inspected = json.loads(command([*docker, 'image', 'inspect', base], timeout=15))[0]
        if inspected['Id'] != base or inspected['Os'] != 'linux' or inspected['Architecture'] != 'amd64':
            raise RuntimeError('base image identity/platform mismatch')
        if args.prepare:
            WHEELS.mkdir(parents=True, exist_ok=True)
            name = 'finrun-history-wheel-' + uid
            try:
                command([*docker, 'run', '--name', name, '--pull=never', '--label', 'io.finrun.project=finrun', '--label', 'io.finrun.history-build=' + uid,
                         '--memory=1g', '--memory-swap=1g', '--cpus=1', '--pids-limit=128', '--read-only', '--cap-drop=ALL', '--security-opt=no-new-privileges=true',
                         '--tmpfs', '/tmp:rw,size=268435456,mode=1777', '--mount', f'type=bind,source={WHEELS},target=/wheels',
                         '--mount', f'type=bind,source={ROOT / "deploy/requirements-history-sdk.txt"},target=/requirements.txt,readonly',
                         '--env', 'HTTP_PROXY', '--env', 'HTTPS_PROXY', '--env', 'NO_PROXY', base, 'python', '-m', 'pip', 'wheel',
                         '--isolated', '--disable-pip-version-check', '--no-cache-dir', '--prefer-binary', '--wheel-dir', '/wheels', '-r', '/requirements.txt'], timeout=600, env=proxy_environment())
            finally:
                # Exact name is generated above; do not enumerate/delete other
                # containers, volumes, networks or historic build evidence.
                subprocess.run([*docker, 'rm', '-f', name], capture_output=True, timeout=20)
        lock_text, entries = wheel_lock()
        if LOCK.exists() and LOCK.read_text(encoding='utf-8') != lock_text:
            raise RuntimeError('existing Linux lock differs; refusing to overwrite version evidence')
        if not LOCK.exists():
            with LOCK.open('x', encoding='utf-8') as out:
                out.write(lock_text)
        record['wheels'] = entries
        shutil.copytree(WHEELS, context / 'sdk-wheels')
        shutil.copytree(ROOT / '.cache/s2-wheels', context / 'data-wheels')
        shutil.copyfile(ROOT / 'deploy/requirements-data.lock', context / 'requirements-data.lock')
        (context / 'requirements-sdk.lock').write_text(lock_text, encoding='utf-8')
        record['source_sha256'] = {}
        for package in ('finrun_data', 'finrun_tools'):
            target = context / 'python' / package
            target.mkdir(parents=True)
            for path in sorted((ROOT / 'python' / package).glob('*.py')):
                if path.is_symlink():
                    raise RuntimeError('source links are not build inputs')
                shutil.copyfile(path, target / path.name)
                record['source_sha256'][path.relative_to(ROOT).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
        shutil.copyfile(ROOT / 'THIRD_PARTY_NOTICES.md', context / 'THIRD_PARTY_NOTICES.md')
        shutil.copytree(ROOT / 'contracts/reference', context / 'contracts/reference')
        for path in sorted((ROOT / 'contracts/reference').glob('*.json')):
            record['source_sha256'][path.relative_to(ROOT).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
        shutil.copytree(ROOT / 'LICENSES', context / 'LICENSES')
        dockerfile = f'''FROM python:3.12-slim@{base}
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/opt/finrun/python HOME=/tmp
WORKDIR /opt/finrun
COPY data-wheels /data-wheels
COPY requirements-data.lock /opt/finrun/requirements-data.lock
RUN python -m pip install --no-index --find-links=/data-wheels --require-hashes --no-cache-dir -r requirements-data.lock
COPY sdk-wheels /sdk-wheels
COPY requirements-sdk.lock /opt/finrun/requirements-sdk.lock
RUN python -m venv /opt/finrun-sdk && /opt/finrun-sdk/bin/python -m pip install --no-index --find-links=/sdk-wheels --require-hashes --no-cache-dir -r requirements-sdk.lock
COPY python /opt/finrun/python
COPY contracts/reference /opt/finrun/contracts/reference
COPY THIRD_PARTY_NOTICES.md /opt/finrun/THIRD_PARTY_NOTICES.md
COPY LICENSES /opt/finrun/LICENSES
ENV FINRUN_SDK_PYTHON=/opt/finrun-sdk/bin/python FINRUN_SDK_WORK_DIR=/tmp/finrun-sdk FINRUN_HISTORY_CACHE_DIR=/var/lib/finrun-history
USER 10001:10001
ENTRYPOINT ["python","-m","finrun_data"]
'''
        (context / 'Dockerfile').write_text(dockerfile, encoding='utf-8')
        tag = 'finrun-data:history-' + uid
        command([*docker, 'build', '--network=none', '--pull=false', '--provenance=false', '--sbom=false', '-t', tag, str(context)], timeout=600)
        record['image_id'] = command([*docker, 'image', 'inspect', tag, '--format', '{{.Id}}'], timeout=15)
        record['image_reference'] = tag
        record['result'] = 'pass'
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        record['error'] = str(exc)
    output = ROOT / 'artifacts/validation' / ('i1-history-image-' + uid + '.json')
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('x', encoding='utf-8') as out:
        json.dump(record, out, ensure_ascii=False, indent=2)
        out.write('\n')
    print(json.dumps({'result': record['result'], 'evidence': str(output), 'image_id': record.get('image_id'), 'error': record.get('error')}, ensure_ascii=False))
    return 0 if record['result'] == 'pass' else 1


if __name__ == '__main__':
    raise SystemExit(main())
