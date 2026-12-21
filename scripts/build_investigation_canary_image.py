"""从已验证 Agent 镜像构建不部署的 investigation canary 源码 overlay。"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tarfile
import uuid

ROOT = Path(__file__).resolve().parents[1]
DOCKER = ['docker', '--host', 'npipe:////./pipe/dockerDesktopLinuxEngine']


def call(*args, data=None, timeout=60):
    result = subprocess.run([*DOCKER, *args], input=data, capture_output=True, timeout=timeout)
    if result.returncode:
        raise RuntimeError(result.stderr.decode('utf-8', 'replace')[:1200])
    return result.stdout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', required=True, help='已验证本地 Agent 的完整 sha256 镜像 ID')
    args = parser.parse_args()
    inspected = json.loads(call('image', 'inspect', args.base))[0]
    if inspected['Id'] != args.base or inspected['Os'] != 'linux':
        raise ValueError('base image identity/platform mismatch')
    records = [json.loads(path.read_text(encoding='utf-8'))
               for pattern in ('history-agent-image-*.json', 'history-agent-*-overlay-*.json')
               for path in (ROOT / 'artifacts/validation').glob(pattern)]
    base_record = next((row for row in records if row.get('image_id') == args.base), None)
    if base_record is None:
        raise ValueError('base image has no retained source evidence')
    lock_record = base_record
    while not lock_record.get('lock_sha256') and lock_record.get('base_image'):
        lock_record = next((row for row in records if row.get('image_id') == lock_record['base_image']), {})
    if not lock_record.get('lock_sha256'):
        # 早期S6基座的构建证据已按清理方案移出项目；本overlay不安装或改变
        # 依赖，使用仓库保留的完整锁文件作为本次交付的锁定引用。
        lock_sha256 = hashlib.sha256((ROOT / 'deploy/requirements-history-agent.lock').read_bytes()).hexdigest()
    else:
        lock_sha256 = lock_record['lock_sha256']
    record = {'stage': 'HISTORY', 'validation_id': 'V-INVESTIGATION-CANARY-OVERLAY',
              'result': 'fail', 'checked_at': dt.datetime.now(dt.timezone.utc).isoformat(),
              'base_image_id': args.base, 'lock_sha256': lock_sha256,
              'source_sha256': {}, 'build_method': 'labelled networkless source-only overlay; no dependency resolution',
              'external_model_calls': 0, 'cleanup_complete': False}
    name = 'finrun-investigation-overlay-' + uuid.uuid4().hex
    created = False
    try:
        call('create', '--name', name, '--pull', 'never', '--label', 'io.finrun.project=finrun',
             '--label', 'io.finrun.investigation_overlay=' + name, args.base)
        created = True
        buffer = io.BytesIO()
        sources = []
        for package in ('finrun_agent', 'finrun_data', 'finrun_worker', 'finrun_tools'):
            for source in sorted((ROOT / 'python' / package).rglob('*')):
                if not source.is_file() or source.is_symlink():
                    continue
                relative = source.relative_to(ROOT / 'python')
                if source.suffix == '.py' or (package == 'finrun_agent' and len(relative.parts) > 2
                                              and relative.parts[1] == 'prompts' and source.suffix == '.md'):
                    sources.append(source)
        sources.extend(sorted((ROOT / 'contracts/reference').glob('*.json')))
        with tarfile.open(fileobj=buffer, mode='w') as archive:
            for source in sources:
                if not source.is_file() or source.is_symlink():
                    raise ValueError('overlay source is not a regular file')
                key = source.relative_to(ROOT).as_posix()
                raw = source.read_bytes()
                record['source_sha256'][key] = hashlib.sha256(raw).hexdigest()
                info = tarfile.TarInfo('opt/finrun/' + key)
                info.size, info.mode, info.mtime = len(raw), 0o644, 0
                archive.addfile(info, io.BytesIO(raw))
        call('cp', '-', name + ':/', data=buffer.getvalue(), timeout=90)
        tag = 'finrun-agent:investigation-canary-' + uuid.uuid4().hex[:12]
        call('commit', name, tag, timeout=180)
        image_id = call('image', 'inspect', tag, '--format', '{{.Id}}').decode().strip()
        record['image_id'], record['image_tag'] = image_id, tag
        call('run', '--rm', '--pull', 'never', '--network', 'none', '--read-only', '--cap-drop', 'ALL',
             '--security-opt', 'no-new-privileges=true', '--tmpfs', '/tmp:rw,size=32m,mode=1777',
             '--entrypoint', 'python', image_id, '-c',
             'import finrun_agent.investigation_v1, finrun_agent.investigation_v1.effects, finrun_data.sec_retrieval_v4; from finrun_agent.investigation_v1.prompts import prompt_text; assert prompt_text("planner"); print("INVESTIGATION_CANARY_IMPORT_AND_PROMPTS_OK")',
             timeout=45)
        record['result'] = 'pass'
    except Exception as exc:
        record['error'] = type(exc).__name__ + ': ' + str(exc)
    finally:
        if created:
            found = json.loads(call('inspect', name))[0]
            if (found.get('Config', {}).get('Labels') or {}).get('io.finrun.investigation_overlay') != name:
                record['cleanup_error'] = 'ownership mismatch; cleanup refused'
            else:
                call('rm', '-f', name)
                record['cleanup_complete'] = True
        path = ROOT / 'artifacts/validation' / ('history-agent-image-' + dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '.json')
        path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'result': record['result'], 'image_id': record.get('image_id'), 'evidence': str(path),
                      'error': record.get('error')}, ensure_ascii=False))
    return int(record['result'] != 'pass')


if __name__ == '__main__':
    raise SystemExit(main())
