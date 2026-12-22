"""Local History deployment lifecycle. The existing provisioner owns volumes and credentials."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import time

import build_runtime_image
import company_directory
from filing_worker_control import FilingWorker, exclusive
import stage7_services as base

ROOT = Path(__file__).resolve().parents[1]
ROLES = {'postgres': 'postgres', 'data': 'finance-data', 'runtime': 'runtime'}
IMAGES = {'runtime': 'history-runtime-image-*.json', 'data': 'i1-history-image-*.json',
          'agent': 'history-agent-image-*.json'}
HINTS = {
    'DOCKER_NOT_READY': '请启动 Docker Desktop 并切换到 Linux 容器，再点击启动。',
    'SEC_IDENTIFICATION_REQUIRED': '请在 .env.sec.local 配置 SEC_USER_AGENT，参见 docs/SETUP.md。',
    'HISTORY_HOST_DEPENDENCY': '请检查 Python 环境和项目主机依赖，参见 docs/SETUP.md。',
    'PORT_IN_USE': '本机端口已被占用。请先检查占用程序，未停止其他服务。',
    'HISTORY_CONFIG_MISSING': '尚未部署。按 docs/SETUP.md 准备本机镜像和配置，再首次启动。',
    'HISTORY_IMAGES_REQUIRED': '未找到完整镜像。按 docs/SETUP.md 构建后指定三个镜像 ID。',
    'HISTORY_SAVED_PORT_DIFFERS': '指定端口和已保存部署不一致。请省略 --port 使用原端口。',
    'SERVICE_BUSY': '已有管理操作正在执行，请等待后重试。',
    'RUNTIME_NOT_IDLE': '仍有任务或监测在执行，请等待结束后重试。',
    'WORKER_OR_TOOL_RESOURCES_REMAIN': '仍有执行容器，请等待任务完成并检查 Docker 状态。',
    'FILING_WORKER_BUSY': '公告进程仍在处理请求或目录冲突，请稍后检查状态。未强制终止进程。',
    'HISTORY_CONTAINER_MISSING': '原容器不完整或无法检查。请先核对 Docker、部署标识及保留卷，勿删除本机配置。',
    'RESOURCE_OWNERSHIP_MISMATCH': '容器角色或部署标识不匹配。请核对原部署，未操作不匹配的容器。',
    'HISTORY_IMAGE_MISSING': '缺少本机镜像。请重新构建，使用 restart 指定对应镜像 ID。',
    'HISTORY_IMAGE_BUILD_FAILED': '镜像构建失败。请检查工具链、离线依赖和 artifacts/validation 构建记录。',
    'HISTORY_RUNTIME_NOT_READY': '工作台未就绪。请检查本机端口占用、数据库及 Docker 挂载。',
    'HISTORY_PG_NOT_READY': '数据库未就绪。请检查 PostgreSQL 容器及数据库卷。',
    'HISTORY_DATA_NOT_READY': '数据服务未就绪。请检查数据镜像、缓存卷及 SEC 本机标识。',
    'ConfigurationError': '模型配置不可用，请检查本机私有配置，不要公开密钥。',
}


def hint(code):
    return HINTS.get(code, '请运行 python scripts/history_services.py status --pretty 并参考 docs/SETUP.md。')


def manifests(kind):
    directory = ROOT / 'artifacts/validation'
    for path in sorted(directory.glob(IMAGES[kind]), key=lambda f: f.stat().st_mtime, reverse=True):
        try:
            row = json.loads(path.read_bytes())
        except (OSError, ValueError):
            continue
        if (isinstance(row, dict) and row.get('result') == 'pass' and not row.get('dependencies_only')
                and re.fullmatch(r'sha256:[a-f0-9]{64}', str(row.get('image_id', '')))):
            yield row


def image_version(kind, image_id):
    row = next((r for r in manifests(kind) if r['image_id'] == image_id), None)
    if not row or not row.get('source_sha256'):
        return 'unknown'
    expected = row['source_sha256']
    if kind == 'runtime':
        return 'current' if build_runtime_image.build_inputs() == expected else 'outdated'
    packages = ['finrun_data', 'finrun_tools'] if kind == 'data' else ['finrun_agent', 'finrun_worker', 'finrun_tools']
    include_refs = kind == 'data' or any(k.startswith('python/finrun_data/') for k in expected)
    if kind == 'agent' and include_refs:
        packages.append('finrun_data')
    paths = [p for package in packages for p in (ROOT / 'python' / package).rglob('*.py')]
    if kind == 'agent':
        paths.extend((ROOT / 'python/finrun_agent/prompts').rglob('*.md'))
    if include_refs:
        paths.extend((ROOT / 'contracts/reference').glob('*.json'))
    actual = {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    return 'current' if actual == expected else 'outdated'


def rebuild(kind, previous):
    commands = {'runtime': ['build_runtime_image.py', '--stage', 'HISTORY'],
                'agent': ['build_investigation_canary_image.py', '--base', previous],
                'data': ['build_history_data_image.py']}
    script, *flags = commands[kind]
    try:
        completed = subprocess.run([sys.executable, '-B', str(ROOT / 'scripts' / script), *flags],
                                   cwd=ROOT, env=base._child_env({'PYTHONUTF8': '1'}), capture_output=True,
                                   timeout=900, check=True)
        ident = json.loads(completed.stdout.splitlines()[-1])['image_id']
        if base._image(ident) == ident and image_version(kind, ident) == 'current':
            return ident
    except (subprocess.SubprocessError, KeyError, IndexError, ValueError, OSError):
        pass
    raise base.ServiceError('HISTORY_IMAGE_BUILD_FAILED')


def docker_ready():
    try:
        return base._text('info', '--format', '{{.OSType}}', timeout=6) == 'linux'
    except base.ServiceError:
        return False


def ensure_docker():
    if docker_ready():
        return
    if os.name == 'nt':
        executable = Path(os.getenv('ProgramFiles', 'C:/Program Files')) / 'Docker/Docker/Docker Desktop.exe'
        if executable.is_file():
            subprocess.Popen([str(executable)], creationflags=subprocess.CREATE_NO_WINDOW,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=base._child_env())
            deadline = time.monotonic() + 90
            while time.monotonic() < deadline:
                time.sleep(2)
                if docker_ready():
                    return
    raise base.ServiceError('DOCKER_NOT_READY')


def container(cfg, kind):
    ident = cfg.get(kind + '_container_id', '')
    if not re.fullmatch('[0-9a-f]{64}', ident):
        raise base.ServiceError('HISTORY_CONTAINER_MISSING')
    try:
        info = base._owned(ident, cfg)
    except base.ServiceError as exc:
        if str(exc) == 'DOCKER_OPERATION_FAILED':
            raise base.ServiceError('HISTORY_CONTAINER_MISSING') from None
        raise
    if info['id'] != ident or info['labels'].get('io.finrun.service') != ROLES[kind]:
        raise base.ServiceError('RESOURCE_OWNERSHIP_MISMATCH')
    return info


def worker(cfg):
    if not cfg.get('investigation_enabled') or not cfg.get('investigation_preparation_dir'):
        return None
    queue = Path(cfg['investigation_preparation_dir'])
    evidence = Path(cfg['investigation_evidence_dir'])
    cache = Path(cfg.get('filing_cache_dir') or queue.parent / 'pdf')
    paths = [p.resolve() for p in (queue, evidence, cache)]
    if any(i != j and a.is_relative_to(b) for i, a in enumerate(paths) for j, b in enumerate(paths)):
        raise base.ServiceError('INVESTIGATION_PREPARATION_REQUIRES_SEPARATE_DIR')
    return FilingWorker(queue, evidence, cache)


def healthy(cfg, kind):
    if kind == 'postgres':
        return base.psql('SELECT 1;', cfg=cfg, check=False).returncode == 0
    return base._docker('exec', cfg['data_container_id'], 'python', '-c',
                        "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8090/healthz',timeout=2)",
                        timeout=8, check=False).returncode == 0


def status(app, cfg):
    if cfg is None:
        return dict(ready=False, state='unconfigured', docker=docker_ready(), hint=hint('HISTORY_CONFIG_MISSING'))
    result = app.service_status(cfg)
    agent = worker(cfg)
    result.update(docker=docker_ready(), model_mode=cfg.get('model_mode', 'mock'),
                  filings=agent.state() if agent else 'disabled', directory=company_directory.summary(app.directory_path()),
                  versions={k: image_version(k, cfg.get(k + '_image_id')) for k in IMAGES}, services={})
    issues = []
    for kind in ROLES:
        state = 'unknown'
        if cfg.get('cleaned'):
            state = 'removed'
        elif result['docker']:
            try:
                info = container(cfg, kind)
                if info['image'] != cfg.get(kind + '_image_id'):
                    state = 'image_mismatch'
                elif not info['state']['Running']:
                    state = 'stopped'
                elif kind == 'runtime':
                    state = 'ready' if result['ready'] else 'not_ready'
                else:
                    state = 'ready' if healthy(cfg, kind) else 'not_ready'
            except base.ServiceError as exc:
                state = 'unavailable'
                issues.append(hint(str(exc)))
        result['services'][kind] = state
    if not result['docker']:
        issues.append(hint('DOCKER_NOT_READY'))
    elif cfg.get('agent_image_id') and not cfg.get('cleaned'):
        try:
            if base._image(cfg['agent_image_id']) != cfg['agent_image_id']:
                raise base.ServiceError('HISTORY_IMAGE_MISSING')
        except base.ServiceError:
            result['versions']['agent'] = 'missing'
            issues.append(hint('HISTORY_IMAGE_MISSING'))
    if not all(v == 'ready' for v in result['services'].values()):
        result['ready'] = False
        if not cfg.get('cleaned'):
            if all(v == 'stopped' for v in result['services'].values()):
                result['state'] = 'stopped'
            elif result['state'] == 'ready':
                result['state'] = 'not_ready'
            issues.append('双击 FinRun.cmd 恢复服务，仍未就绪时检查端口或重启。')
    if result['ready'] and result['filings'] not in ('ready', 'disabled'):
        issues.append('公告处理不可用。请点击启动恢复进程，检查 PyMuPDF、队列和证据目录。')
    if not cfg.get('directory_mounted') or any(v['state'] != 'ready' for v in result['directory'].values()):
        issues.append('证券目录未更新或未挂载。请启动或刷新目录，也可直接输入代码。')
    if 'outdated' in result['versions'].values():
        issues.append('源码与镜像有差异。空闲时双击“更新 FinRun.cmd”构建并应用更新。')
    if 'unknown' in result['versions'].values():
        issues.append('缺少对应构建记录，无法核实镜像版本。')
    result['warnings'] = list(dict.fromkeys(issues))
    result['fully_ready'] = result['ready'] and not issues
    return result



def wait_service(cfg, kind):
    for _ in range(50):
        if healthy(cfg, kind):
            return
        time.sleep(.4)
    raise base.ServiceError('HISTORY_PG_NOT_READY' if kind == 'postgres' else 'HISTORY_DATA_NOT_READY')


def resume(cfg, kind):
    info = container(cfg, kind)
    if info['image'] != cfg[kind + '_image_id']:
        raise base.ServiceError('RESOURCE_OWNERSHIP_MISMATCH')
    if not info['state']['Running']:
        base._docker('start', info['id'])
    if kind != 'runtime':
        wait_service(cfg, kind)
    if kind == 'postgres':
        port = container(cfg, kind)['ports']['5432/tcp'][0]['HostPort']
        cfg['dsn'] = base._dsn('finrun', cfg['pg_password'], '127.0.0.1', port)
        base._save(cfg)


def require_idle(cfg):
    base._idle(cfg)
    sql = ("SELECT count(*) FROM app.history_monitor_checks c JOIN app.history_monitors m ON m.id=c.monitor_id "
           f"WHERE m.deployment='{cfg['deployment']}' AND c.finished_at IS NULL;")
    if base.psql(sql, cfg=cfg).stdout.strip() != b'0':
        raise base.ServiceError('RUNTIME_NOT_IDLE')


def halt(cfg, kind):
    info = container(cfg, kind)
    if info['state']['Running']:
        base._docker('stop', '--time', '40', info['id'], timeout=55)
        if container(cfg, kind)['state']['Running']:
            raise base.ServiceError('SERVICE_EXIT_UNCONFIRMED')


def stop_worker(cfg):
    agent = worker(cfg)
    if agent and not agent.stop():
        raise base.ServiceError('FILING_WORKER_BUSY')


def stop(app, cfg, cleanup):
    if cfg.get('cleaned'):
        stop_worker(cfg)
        return dict(ready=False, state='cleaned')
    # The provisioner also records partial deployments before all IDs exist.
    if cleanup and not cfg.get('services_ready') and not all(cfg.get(k + '_container_id') for k in ROLES):
        stop_worker(cfg)
        out = base.cleanup()
        out['retained_volumes'].append(cfg['cache_volume'])
        out.update(ready=False, state='cleaned')
        return out
    services = {k: container(cfg, k)['state']['Running'] for k in ROLES}
    if cleanup or services['runtime'] or services['postgres']:
        resume(cfg, 'postgres')
        require_idle(cfg)
    stop_worker(cfg)
    if cleanup:
        out = base.cleanup()
        out['retained_volumes'].append(cfg['cache_volume'])
        out.update(ready=False, state='cleaned')
        app.record('cleanup', out)
        return out
    halt(cfg, 'runtime')
    if services['postgres'] or services['runtime']:
        require_idle(cfg)
    halt(cfg, 'data')
    halt(cfg, 'postgres')
    cfg['services_ready'] = False
    base._save(cfg)
    return dict(ready=False, state='stopped', filings='stopped', url=cfg['runtime_url'])


def resolve_images(cfg, args):
    refs = {'runtime': args.runtime_image, 'data': args.data_image, 'agent': args.worker_image}
    resolved = {}
    for kind, ref in refs.items():
        key = kind + '_image_id'
        ref = ref or cfg.get(key)
        if not ref:
            # Only use images from successful local builds with matching sources.
            for record in manifests(kind):
                ident = record['image_id']
                try:
                    if image_version(kind, ident) == 'current' and base._image(ident) == ident:
                        ref = ident
                        break
                except base.ServiceError:
                    continue
        if not ref:
            raise base.ServiceError('HISTORY_IMAGES_REQUIRED')
        try:
            ident = base._image(ref)
        except base.ServiceError:
            raise base.ServiceError('HISTORY_IMAGE_MISSING') from None
        if args.action == 'update' and image_version(kind, ident) == 'outdated':
            ident = rebuild(kind, ident)
        resolved[key] = ident
    return resolved


def activate(app, cfg, args):
    if cfg and args.port is not None and cfg['port'] != args.port:
        raise base.ServiceError('HISTORY_SAVED_PORT_DIFFERS')
    if cfg and cfg['runtime_url'] != f"http://127.0.0.1:{cfg['port']}":
        raise base.ServiceError('HISTORY_CONFIG_INVALID')
    target = dict(cfg or {})
    app.configure_investigation(target, args)
    agent = worker(target)
    if args.model_mode:
        target['model_mode'] = args.model_mode
    if args.model_mode or args.live_validation:
        target['live_validation'] = bool(args.live_validation)
    if target.get('model_mode') == 'live':
        base.model_settings.load()
    images = resolve_images(target, args)
    target.update(images)
    company_directory.summary(app.directory_path(), refresh=True)
    if not cfg or cfg.get('cleaned'):
        args.port = args.port or target.get('port', 8080)
        args.runtime_image = images['runtime_image_id']
        args.worker_image = images['agent_image_id']
        args.data_image = images['data_image_id']
        try:
            target = app.start(args)
        except OSError as exc:
            if exc.errno in (48, 98, 10048):
                raise base.ServiceError('PORT_IN_USE') from None
            raise
    else:
        for kind in ROLES:
            info = container(cfg, kind)
            if info['image'] != cfg[kind + '_image_id']:
                raise base.ServiceError('RESOURCE_OWNERSHIP_MISMATCH')
            if kind == 'runtime' and not info['state']['Running']:
                with socket.socket() as probe:
                    if probe.connect_ex(('127.0.0.1', cfg['port'])) == 0:
                        raise base.ServiceError('PORT_IN_USE')
        resume(cfg, 'postgres')
        target['dsn'] = cfg['dsn']
        change_data = cfg['data_image_id'] != target['data_image_id']
        replace = (args.action == 'restart' or not cfg.get('directory_mounted') or target != cfg)
        if replace:
            replace_services(app, cfg, target, change_data)
        else:
            resume(target, 'data')
            resume(target, 'runtime')
            for _ in range(80):
                if app.service_status(target)['ready']:
                    break
                time.sleep(.25)
        target['services_ready'] = app.service_status(target)['ready']
        base._save(target)
    if agent:
        try:
            agent.start()
        except OSError:
            # The main workbench remains usable, status reports a degraded filing service.
            pass
    return status(app, target)


def replace_services(app, cfg, target, change_data):
    # Keep stopped old containers until the replacement has passed its health probes.
    require_idle(cfg)
    stop_worker(cfg)
    halt(cfg, 'runtime')
    require_idle(cfg)
    target['containers'] = list(cfg['containers'])
    try:
        if change_data:
            halt(cfg, 'data')
            app.start_data(target)
        else:
            resume(target, 'data')
        app.runtime(target)
        if not app.service_status(target)['ready']:
            raise base.ServiceError('HISTORY_RUNTIME_NOT_READY')
    except Exception:
        for kind in ('runtime', 'data'):
            key = kind + '_container_id'
            if cfg[key] != target[key]:
                base._stop_remove(target[key], target)
        base._save(cfg)
        resume(cfg, 'data')
        resume(cfg, 'runtime')
        old_worker = worker(cfg)
        if old_worker:
            old_worker.start()
        raise
    for kind in ('runtime', 'data'):
        key = kind + '_container_id'
        if cfg[key] != target[key]:
            base._stop_remove(cfg[key], cfg)
    target['containers'] = [target[k + '_container_id'] for k in ROLES]
    base._save(target)


def manage(app, args):
    base.CACHE.parent.mkdir(parents=True, exist_ok=True)
    with exclusive(base.CACHE.with_suffix('.lock')) as locked:
        if not locked:
            raise base.ServiceError('SERVICE_BUSY')
        cfg = app.load_config() if base.CACHE.exists() else None
        if args.action == 'status':
            return status(app, cfg)
        if args.action == 'refresh-directory':
            return dict(state='directory', directory=company_directory.summary(
                app.directory_path(), refresh=True, force=True))
        if args.action in ('stop', 'cleanup'):
            if not cfg:
                raise base.ServiceError('HISTORY_CONFIG_MISSING')
            if not docker_ready() and not cfg['cleaned']:
                stop_worker(cfg)
                raise base.ServiceError('DOCKER_NOT_READY')
            return stop(app, cfg, args.action == 'cleanup')
        ensure_docker()
        return activate(app, cfg, args)


def describe(out):
    labels = {'ready':'正常','unknown':'未知','stopped':'已停止','disabled':'未启用','unavailable':'不可用',
              'current':'与源码一致','outdated':'需更新','cleaned':'已清理，保留数据卷','unconfigured':'未部署',
              'missing':'缺失','stale':'缓存过期','not_ready':'未就绪','directory':'证券目录检查完成',
              'degraded':'执行后端不可用','unresponsive':'心跳超时','unreachable':'无法访问','removed':'已移除'}
    lines = ['FinRun  ' + labels.get(out.get('state'), out.get('error', '操作失败'))]
    if 'docker' in out:
        lines.append('Docker  ' + ('正常' if out['docker'] else '未运行'))
    if out.get('execution_backend'):
        lines.append('执行后端  ' + {'available':'可用','unavailable':'不可用','unknown':'未知'}[out['execution_backend']])
    if 'model_mode' in out:
        lines.append('模型模式  ' + ('真实模型，深度研究和订阅可能计费' if out['model_mode']=='live' else '模拟模型'))
    for name, state in out.get('services', {}).items():
        lines.append({'postgres':'数据库','data':'财务数据','runtime':'工作台'}[name]+'  '+labels.get(state,state))
    if 'filings' in out:
        lines.append('公告进程  ' + labels.get(out['filings'], out['filings']))
    for name, item in out.get('directory', {}).items():
        lines.append({'CN':'沪深','HK':'港股','US':'美股'}[name] + '目录  ' + str(item['count']) + '  ' + labels.get(item['state'],item['state']))
    for name, value in out.get('versions', {}).items():
        lines.append({'runtime':'工作台','agent':'研究','data':'数据'}[name]+'镜像  '+labels.get(value,value))
    if out.get('ready'):
        lines.append(out['url']+'/#/research')
    if out.get('hint'):
        lines.append(out['hint'])
    return '\n'.join(lines + out.get('warnings', []))
