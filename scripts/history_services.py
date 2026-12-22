"""Independent owned history deployment; private configuration and retained volumes.

Defaults to mock models. I2 history_view never dispatches a model, in either mode.
The S7 service script/configuration/images are left intact.
"""
from __future__ import annotations
import argparse
import http.client
import json
import os
from pathlib import Path
import secrets
import socket
import sys
import time
import urllib.request
from urllib.parse import urlsplit

import stage7_services as base

ROOT=Path(__file__).resolve().parents[1]
base.CACHE=ROOT/'.cache/history-services.json'
INVESTIGATION_EVIDENCE_TARGET = '/run/finrun/investigation-evidence'
INVESTIGATION_PREPARATION_TARGET = '/run/finrun/investigation-preparation'


def investigation_evidence_path(value):
    path = Path(value).resolve(strict=True)
    if not path.is_dir() or ',' in str(path):
        raise base.ServiceError('INVESTIGATION_EVIDENCE_DIR_INVALID')
    return str(path)


def configure_investigation(cfg, args):
    if args.investigation_evidence_dir:
        cfg['investigation_evidence_dir'] = investigation_evidence_path(args.investigation_evidence_dir)
        cfg['investigation_enabled'] = True
    elif args.disable_investigation:
        cfg.pop('investigation_evidence_dir', None)
        cfg.pop('investigation_preparation_dir', None)
        cfg['investigation_enabled'] = False
    elif cfg.get('investigation_enabled') and cfg.get('investigation_evidence_dir'):
        cfg['investigation_evidence_dir'] = investigation_evidence_path(cfg['investigation_evidence_dir'])
    if args.investigation_preparation_dir or cfg.get('investigation_preparation_dir'):
        if not cfg.get('investigation_enabled') or not cfg.get('investigation_evidence_dir'):
            raise base.ServiceError('INVESTIGATION_PREPARATION_REQUIRES_EVIDENCE_DIR')
        preparation = Path(investigation_evidence_path(args.investigation_preparation_dir or cfg['investigation_preparation_dir']))
        evidence = Path(cfg['investigation_evidence_dir'])
        if preparation.is_relative_to(evidence) or evidence.is_relative_to(preparation):
            raise base.ServiceError('INVESTIGATION_PREPARATION_REQUIRES_SEPARATE_DIR')
        cfg['investigation_preparation_dir'] = str(preparation)

def load_config():
    path=base.CACHE
    if path.is_symlink() or not path.is_file() or path.stat().st_size>65536:
        raise base.ServiceError('HISTORY_CONFIG_MISSING')
    cfg=json.loads(path.read_text('utf8'))
    import re
    if not re.fullmatch('[0-9a-f]{12}',cfg.get('validation_id','')) or cfg.get('deployment')!='history-'+cfg['validation_id']:
        raise base.ServiceError('HISTORY_CONFIG_INVALID')
    return cfg
base.load_config=load_config

def record(kind,value):
    path=ROOT/'artifacts/validation'/('history-'+kind+'-'+base.dt.datetime.now(base.dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+secrets.token_hex(3)+'.json')
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('x',encoding='utf8') as f:json.dump(value,f,ensure_ascii=False,indent=2)
    return str(path.relative_to(ROOT))
base._record=lambda kind,value:ROOT/record(kind,value)

def directory_path():
    return base.CACHE.parent / 'finrun-directory'


def runtime(cfg):
    mode=cfg.get('model_mode','mock')
    if mode not in ('mock','live'):raise base.ServiceError('HISTORY_MODEL_MODE_INVALID')
    settings=base.model_settings.load() if mode=='live' else None
    if cfg.get('live_validation'):
        active=base.psql("SELECT (SELECT count(*) FROM app.history_monitors WHERE enabled AND removed_at IS NULL)+(SELECT count(*) FROM app.monitors WHERE enabled AND removed_at IS NULL);",cfg=cfg).stdout.decode().strip()
        if active!='0':raise base.ServiceError('LIVE_VALIDATION_REQUIRES_NO_ENABLED_SUBSCRIPTIONS')
    env={
        'FINRUN_DATABASE_URL':cfg['internal_dsn'],'FINRUN_DEPLOYMENT':cfg['deployment'],
        'FINRUN_BIND':'0.0.0.0:8080','FINRUN_ORIGIN':cfg['runtime_url'],
        'FINRUN_DOCKER_HOST':'unix:///var/run/docker.sock','FINRUN_ARTIFACTS':'/var/lib/finrun/artifacts',
        'FINRUN_WORKER_IMAGE':cfg['legacy_agent_image_id'],'FINRUN_HISTORY_WORKER_IMAGE':cfg['agent_image_id'],
        'FINRUN_HISTORY_ENABLED':'1','FINRUN_WORKER_NETWORK':cfg['network'],'FINRUN_WORKER_URL':'http://runtime:8080',
        'FINRUN_TOOL_IMAGE':cfg['tool_image_id'],'FINRUN_DATA_URL':'http://finance-data:8090','FINRUN_DATA_TOKEN':cfg['data_token'],
        'FINRUN_AGENT_ENABLED':'1','FINRUN_MODEL_MODE':mode,'DEEPSEEK_API_KEY':settings.key if settings else 'sk-controlled-history-no-external-request',
        'DEEPSEEK_MODEL':settings.model if settings else 'deepseek-flash','FINRUN_CHECKPOINT_DSN':cfg['checkpoint_dsn'],
        'FINRUN_HISTORY_LIVE_VALIDATION':'1' if cfg.get('live_validation') else '0',
        'FINRUN_RESEARCH_V28_ENABLED':'1' if cfg.get('research_v28_enabled') else '0',
        'FINRUN_INVESTIGATION_ENABLED':'1' if cfg.get('investigation_enabled') else '0',
        'FINRUN_RESEARCH_V28_PRODUCTION_APPROVED':'1' if cfg.get('research_v28_production_approved') else '0',
        'FINRUN_RESEARCH_V27_ENABLED':'1' if cfg.get('research_v27_enabled') else '0',
        'FINRUN_RESEARCH_V27_PRODUCTION_APPROVED':'1' if cfg.get('research_v27_production_approved') else '0',
        'FINRUN_MODEL_PROXY':base._proxy().get('HTTPS_PROXY',base._proxy().get('HTTP_PROXY','')) if mode=='live' else '',
        'FINRUN_MONITOR_ENABLED':'1','FINRUN_MONITOR_SAMPLE_FILE':'/opt/finrun/contracts/fixtures/monitor_sample_versions.json',
    }
    args=['run','-d','--pull=never','--name','finrun-history-runtime-'+cfg['validation_id']+'-'+secrets.token_hex(3),*base._labels(cfg,'runtime'),
          '--network',cfg['network'],'--network-alias','runtime','--publish',f"127.0.0.1:{cfg['port']}:8080",
          '--mount','type=bind,source=/var/run/docker.sock,target=/var/run/docker.sock',
          '--mount','type=volume,source='+cfg['artifacts_volume']+',target=/var/lib/finrun/artifacts',
          '--read-only','--cap-drop=ALL','--security-opt=no-new-privileges=true','--memory=512m','--pids-limit=128','--cpus=1','--tmpfs','/tmp:rw,size=32m,mode=1777']
    if cfg.get('investigation_enabled') and cfg.get('investigation_evidence_dir'):
        source = investigation_evidence_path(cfg['investigation_evidence_dir'])
        env['FINRUN_INVESTIGATION_EVIDENCE_DIR'] = INVESTIGATION_EVIDENCE_TARGET
        args += ['--mount', f'type=bind,source={source},target={INVESTIGATION_EVIDENCE_TARGET},readonly']
        if cfg.get('investigation_preparation_dir'):
            queue = investigation_evidence_path(cfg['investigation_preparation_dir'])
            env['FINRUN_INVESTIGATION_PREPARATION_DIR'] = INVESTIGATION_PREPARATION_TARGET
            args += ['--mount', f'type=bind,source={queue},target={INVESTIGATION_PREPARATION_TARGET}']
    directory = directory_path()
    directory.mkdir(parents=True, exist_ok=True)
    if ',' in str(directory):
        raise base.ServiceError('DIRECTORY_PATH_INVALID')
    args += ['--mount', f'type=bind,source={directory},target=/run/finrun/directory,readonly']
    cfg['directory_mounted'] = True
    for key in env:args+=['--env',key]
    ident=base._text(*args,cfg['runtime_image_id'],env=env);cfg['containers'].append(ident);cfg['runtime_container_id']=ident;base._save(cfg)
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for _ in range(150):
        if not base._owned(ident,cfg)['state']['Running']:raise base.ServiceError('HISTORY_RUNTIME_EXITED')
        try:
            with opener.open(cfg['runtime_url']+'/healthz',timeout=1) as response:
                if response.status==200 and json.load(response).get('ready'):return
        except (OSError,ValueError):pass
        time.sleep(.2)
    raise base.ServiceError('HISTORY_RUNTIME_NOT_READY')

def start_data(cfg):
    sys.path.insert(0, str(ROOT / 'python'))
    try:
        from finrun_data.history_provider import sec_user_agent
        identity = sec_user_agent()
    except ImportError:
        raise base.ServiceError('HISTORY_HOST_DEPENDENCY') from None
    except ValueError:
        raise base.ServiceError('SEC_IDENTIFICATION_REQUIRED') from None
    env = {**base._proxy(), 'FINRUN_DATA_TOKEN': cfg['data_token'], 'SEC_USER_AGENT': identity}
    cmd=['run','-d','--pull=never','--name','finrun-history-data-'+cfg['validation_id']+'-'+secrets.token_hex(3),*base._labels(cfg,'finance-data'),
         '--network',cfg['network'],'--network-alias','finance-data','--read-only','--cap-drop=ALL','--security-opt=no-new-privileges=true',
         '--memory=1g','--memory-swap=1g','--pids-limit=128','--cpus=1','--tmpfs','/tmp:rw,size=256m,mode=1777',
         '--mount','type=volume,source='+cfg['cache_volume']+',target=/var/lib/finrun-history']
    for key in env:cmd+=['--env',key]
    data=base._text(*cmd,cfg['data_image_id'],env=env);cfg['containers'].append(data);cfg['data_container_id']=data;base._save(cfg)
    for _ in range(150):
        result=base._docker('exec',data,'python','-c',"import urllib.request;urllib.request.urlopen('http://127.0.0.1:8090/healthz',timeout=1)",check=False)
        if result.returncode==0:break
        time.sleep(.2)
    else:raise base.ServiceError('HISTORY_DATA_NOT_READY')


def start(args):
    with socket.socket() as listener:
        listener.bind(('127.0.0.1',args.port)) # Never stop an existing service.
    if base.CACHE.exists():
        cfg=load_config()
        if not cfg.get('cleaned'):raise base.ServiceError('HISTORY_SERVICES_ALREADY_ACTIVE')
        if cfg['port']!=args.port:raise base.ServiceError('HISTORY_SAVED_PORT_DIFFERS')
    else:
        uid=secrets.token_hex(6)
        cfg={'validation_id':uid,'deployment':'history-'+uid,'network':'finrun_history_'+uid,'volume':'finrun-history-pg-'+uid,
             'artifacts_volume':'finrun-history-artifacts-'+uid,'cache_volume':'finrun-history-cache-'+uid,'port':args.port,
             'runtime_url':f'http://127.0.0.1:{args.port}','containers':[],'created_at':base._now(),'cleaned':True,
             'data_token':secrets.token_urlsafe(36)}
        password=secrets.token_urlsafe(36);cfg['pg_password']=password;cfg['internal_dsn']=base._dsn('finrun',password,'postgres')
    configure_investigation(cfg, args)
    for key,ref in {'postgres_image_id':'postgres:16-alpine','data_image_id':args.data_image,'runtime_image_id':args.runtime_image,
                    'agent_image_id':args.worker_image,'legacy_agent_image_id':'finrun-agent:s6','tool_image_id':'finrun-tools:s6'}.items():cfg[key]=base._image(ref)
    if args.model_mode:cfg['model_mode']=args.model_mode
    if args.model_mode or args.live_validation:cfg['live_validation']=bool(args.live_validation)
    cfg['containers']=[];cfg['cleaned']=False;base._save(cfg)
    evidence={'stage':'history-services','checked_at':base._now(),'result':'fail','external_model_calls':0,'deployment':cfg['deployment']}
    try:
        base._text('network','create','--label','io.finrun.project=finrun','--label','io.finrun.validation='+cfg['validation_id'],cfg['network'])
        for volume in (cfg['volume'],cfg['artifacts_volume'],cfg['cache_volume']):
            base._text('volume','create','--label','io.finrun.project=finrun','--label','io.finrun.validation='+cfg['validation_id'],volume)
        pg_env={'POSTGRES_USER':'finrun','POSTGRES_DB':'finrun','POSTGRES_PASSWORD':cfg['pg_password']}
        pg=base._text('run','-d','--pull=never','--name','finrun-history-pg-'+cfg['validation_id'],*base._labels(cfg,'postgres'),
            '--network',cfg['network'],'--network-alias','postgres','--env','POSTGRES_USER','--env','POSTGRES_DB','--env','POSTGRES_PASSWORD',
            '--publish','127.0.0.1::5432','--mount','type=volume,source='+cfg['volume']+',target=/var/lib/postgresql/data','--memory=512m','--pids-limit=128',cfg['postgres_image_id'],env=pg_env)
        cfg['containers'].append(pg);cfg['postgres_container_id']=pg
        port=base._owned(pg,cfg)['ports']['5432/tcp'][0]['HostPort'];cfg['dsn']=base._dsn('finrun',cfg['pg_password'],'127.0.0.1',port);base._save(cfg)
        for _ in range(150):
            if base.psql('SELECT 1;',cfg=cfg,check=False).returncode==0:break
            time.sleep(.2)
        else:raise base.ServiceError('HISTORY_PG_NOT_READY')
        if not cfg.get('checkpoint_setup_complete'):evidence['checkpoint_role_checks']=base._setup_roles(cfg)
        helper='finrun-history-cache-init-'+cfg['validation_id'];ident=base._text('run','-d','--pull=never','--name',helper,*base._labels(cfg,'cache-init'),
            '--network','none','--user','0:0','--cap-drop=ALL','--cap-add=CHOWN','--security-opt=no-new-privileges=true',
            '--mount','type=volume,source='+cfg['cache_volume']+',target=/var/lib/finrun-history','--entrypoint','python',cfg['data_image_id'],'-c',
            "import os;os.chmod('/var/lib/finrun-history',0o700);os.chown('/var/lib/finrun-history',10001,10001)")
        cfg['containers'].append(ident);base._save(cfg);base._text('wait',ident);base._stop_remove(ident,cfg)
        start_data(cfg)
        runtime(cfg);cfg['services_ready']=True;evidence['result']='pass';return cfg
    finally:
        evidence['images']={k:v for k,v in cfg.items() if k.endswith('_image_id')};cfg['services_evidence']=record('services',evidence);base._save(cfg)

def service_status(cfg: dict) -> dict:
    """Probe only the locally configured runtime, without proxies or redirects."""
    url = cfg['runtime_url']
    address = urlsplit(url)
    if (address.scheme != 'http' or address.hostname != '127.0.0.1'
            or not address.port or url != f'http://127.0.0.1:{address.port}'):
        raise base.ServiceError('HISTORY_CONFIG_INVALID')
    result = dict(ready=False, url=url, config='.cache/history-services.json',
                  http_reachable=False, execution_backend='unknown')
    if cfg.get('cleaned'):
        return dict(result, state='cleaned')
    connection = http.client.HTTPConnection(address.hostname, address.port, timeout=2)
    try:
        connection.request('GET', '/healthz')
        response = connection.getresponse()
        result['http_reachable'] = True
        if response.status not in (200, 503):
            return dict(result, state='invalid_health')
        payload = response.read(8193)
        if len(payload) > 8192:
            return dict(result, state='invalid_health')
        health = json.loads(payload)
        if (not isinstance(health, dict) or type(health.get('ready')) is not bool
                or health.get('execution_backend') not in ('available', 'unavailable')):
            return dict(result, state='invalid_health')
        result['execution_backend'] = health['execution_backend']
        if response.status == 503 or not health['ready']:
            return dict(result, state='not_ready')
        if health['execution_backend'] == 'unavailable':
            return dict(result, state='degraded')
        return dict(result, state='ready', ready=True)
    except (OSError, http.client.HTTPException):
        return dict(result, state='unreachable')
    except (ValueError, RecursionError):
        return dict(result, state='invalid_health')
    finally:
        connection.close()


def main():
    import history_control
    parser = argparse.ArgumentParser(description='FinRun 本机服务管理')
    parser.add_argument('action', choices=['start','stop','restart','cleanup','status','refresh-directory','update'])
    parser.add_argument('--port', type=int)
    parser.add_argument('--pretty', action='store_true', help='以中文显示检查结果')
    parser.add_argument('--open', action='store_true', help='就绪后打开本机工作台')
    parser.add_argument('--data-image');parser.add_argument('--worker-image');parser.add_argument('--runtime-image');parser.add_argument('--model-mode',choices=['mock','live']);parser.add_argument('--live-validation',action='store_true')
    investigation = parser.add_mutually_exclusive_group()
    investigation.add_argument('--investigation-evidence-dir', help='enable report investigation using a trusted, read-only evidence directory')
    investigation.add_argument('--enable-filings', action='store_true', help='使用本机默认的独立公告目录')
    investigation.add_argument('--disable-investigation', action='store_true', help='disable report investigation and remove the evidence mount')
    parser.add_argument('--investigation-preparation-dir', help='enable the separate trusted CN filing preparation queue')
    args=parser.parse_args()
    if args.enable_filings and args.investigation_preparation_dir:
        parser.error('default and custom filing directories cannot be combined')
    if args.investigation_preparation_dir and args.disable_investigation:
        parser.error('cannot configure preparation when investigation is disabled')
    if args.action not in ('start', 'restart') and (args.enable_filings or args.investigation_evidence_dir or args.disable_investigation or args.investigation_preparation_dir):
        parser.error('investigation options require start or restart')
    if args.port is not None and not 1 <= args.port <= 65535:
        parser.error('port must be within 1..65535')
    try:
        if args.enable_filings:
            root = base.CACHE.parent / 'filings'
            for folder in ('queue','evidence','pdf'):
                (root / folder).mkdir(parents=True, exist_ok=True)
            args.investigation_evidence_dir = str(root / 'evidence')
            args.investigation_preparation_dir = str(root / 'queue')
        out = history_control.manage(sys.modules[__name__], args)
        failed = args.action in ('start', 'restart', 'update') and not out.get('ready')
        if args.open and out.get('ready'):
            import webbrowser
            webbrowser.open(out['url'] + '/#/research')
    except (base.ServiceError, base.model_settings.ConfigurationError, OSError, ValueError, KeyError) as exc:
        code = str(exc) if isinstance(exc, base.ServiceError) else type(exc).__name__
        out = dict(ready=False, result='fail', error=code, hint=history_control.hint(code))
        failed = True
    print(history_control.describe(out) if args.pretty else json.dumps(out, ensure_ascii=True))
    return int(failed)


if __name__=='__main__':raise SystemExit(main())
