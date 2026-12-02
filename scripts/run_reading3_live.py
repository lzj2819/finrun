"""Approved 2.8 live acceptance with a retained, independent PostgreSQL ledger.

No source acquisition, production-service changes, automatic run retries, or
budget reset. Private credentials stay in ignored .cache or child process env.
"""
from __future__ import annotations
import argparse,datetime as dt,hashlib,json,os,re,secrets,subprocess,sys,time,uuid,urllib.request,urllib.parse
from pathlib import Path
import model_settings
ROOT=Path(__file__).resolve().parents[1]
PRIVATE=ROOT/'.cache/agent-a28-reading3-live.json'
APPROVAL=ROOT/'docs/evidence/agent-a28-reading3-live-approved-20261026.json'


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--execute-approved',action='store_true',required=True);args=parser.parse_args()
    approval=json.loads(APPROVAL.read_text(encoding='utf-8'))
    REVIEW=ROOT/approval['review'];IMAGE=approval['image_id']
    review=json.loads(REVIEW.read_text(encoding='utf-8'))
    assert all(hashlib.sha256((ROOT/n).read_bytes()).hexdigest()==h for n,h in approval['implementation_sha256'].items())
    assert approval['excluded_scopes']==['agent-a27-live-20261025','agent-a28-reader-live-20261026','agent-a28-reader-recovery-live-20261026']
    assert approval['approved'] and approval['review_sha256']==hashlib.sha256(REVIEW.read_bytes()).hexdigest()
    assert approval['scope']=='agent-a28-reading3-live-20261026' and approval['max_runs']==3 and approval['max_sends_reserved']==18
    assert review['endpoint']=='https://api.deepseek.com/chat/completions' and review['model']=='deepseek-flash'
    assert approval['image_id']==review['image_id']==IMAGE
    assert approval['max_output_tokens']==review['capacity_profile']['max_output_tokens']==393216
    assert approval['per_run_max_sends']==6 and approval['per_run_active_seconds']==600
    build=json.loads((ROOT/approval['agent_build']).read_text(encoding='utf-8'))
    assert hashlib.sha256((ROOT/approval['agent_build']).read_bytes()).hexdigest()==approval['agent_build_sha256']
    assert build['image_id']==IMAGE
    assert all(hashlib.sha256((ROOT/p).read_bytes()).hexdigest()==h for p,h in build['source_sha256'].items())
    for case in review['cases']:
        for example in case['examples']:
            assert hashlib.sha256((ROOT/example['path']).read_bytes()).hexdigest()==example['sha256']
    settings=model_settings.load();assert settings.model=='deepseek-flash'
    uid=dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:6]
    folder=ROOT/'artifacts/validation'/('agent-a28-reading3-live-'+uid);folder.mkdir()
    record={'stage':'A28-approved-live','result':'fail','scope':approval['scope'],'approval':APPROVAL.relative_to(ROOT).as_posix(),
        'approval_sha256':hashlib.sha256(APPROVAL.read_bytes()).hexdigest(),'review_sha256':approval['review_sha256'],'endpoint':review['endpoint'],'model':settings.model,'max_runs':3,'max_sends_reserved':18,
        'external_source_requests':0,'image_id':IMAGE,'go_started':False,'checks':[],'cleanup':[]}
    env={k:v for k,v in os.environ.items() if not k.startswith(('DEEPSEEK_','FINRUN_'))}
    docker=['docker','--host','npipe:////./pipe/dockerDesktopLinuxEngine'];owned=[];cfg=None
    def savecfg():
        temp=PRIVATE.with_suffix('.tmp');temp.write_text(json.dumps(cfg,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');os.replace(temp,PRIVATE)
    def run(argv,*,data=None,timeout=30,check=True):
        result=subprocess.run(argv,input=data,capture_output=True,cwd=ROOT,env=env,timeout=timeout)
        if check and result.returncode:raise RuntimeError('Local setup/check command failed (exit '+str(result.returncode)+')')
        return result
    def d(*argv,**kw):return run([*docker,*argv],**kw)
    def psql(sql,*,check=True):return d('exec','-i',cfg['postgres'],'psql','-U','finrun','-d','finrun','-v','ON_ERROR_STOP=1','-At',data=sql.encode(),check=check)
    def existing(kind,name):
        value=d(kind,'inspect',name,check=False)
        if value.returncode:return None
        obj=json.loads(value.stdout)[0]
        labels=(obj.get('Config',{}) if kind=='container' else obj).get('Labels') or {}
        if labels.get('io.finrun.a28-reading3-live')!=cfg['id']:raise RuntimeError('Resource ownership mismatch')
        return obj
    try:
        record['phase']='private_ledger_setup'
        if PRIVATE.exists():
            if PRIVATE.is_symlink() or PRIVATE.stat().st_size>65536:raise RuntimeError('Private live state invalid')
            cfg=json.loads(PRIVATE.read_text(encoding='utf-8'))
            assert cfg['approval_hash']==hashlib.sha256(APPROVAL.read_bytes()).hexdigest() and cfg['image']==IMAGE
            # Never create a new volume when a prior live ledger disappears.
            if not existing('volume',cfg['volume']):raise RuntimeError('Existing budget volume missing; refusing reset')
        else:
            ident=secrets.token_hex(6)
            cfg={'id':ident,'approval_hash':hashlib.sha256(APPROVAL.read_bytes()).hexdigest(),'image':IMAGE,
                'volume':'finrun-a28-reading3-live-ledger-'+ident,'network':'finrun-a28-reading3-live-'+ident,'postgres':'finrun-a28-reading3-live-pg-'+ident,
                'pg_password':secrets.token_urlsafe(36),'cp_owner_password':secrets.token_urlsafe(36),'cp_worker_password':secrets.token_urlsafe(36),
                'checkpoint_setup':False,'ledger_volume_created':False}
            savecfg()
            d('volume','create','--label','io.finrun.a28-reading3-live='+ident,cfg['volume']);cfg['ledger_volume_created']=True;savecfg()
        if not existing('network',cfg['network']):d('network','create','--label','io.finrun.a28-reading3-live='+cfg['id'],cfg['network'])
        env.update(POSTGRES_PASSWORD=cfg['pg_password'],POSTGRES_USER='finrun',POSTGRES_DB='finrun')
        pg=existing('container',cfg['postgres'])
        if pg and pg['State']['Running']:raise RuntimeError('Live ledger already running; refusing concurrent execution')
        if pg:d('rm',cfg['postgres'])
        pgimage=json.loads(d('image','inspect','postgres:16-alpine').stdout)[0]['Id']
        d('run','-d','--pull=never','--name',cfg['postgres'],'--label','io.finrun.a28-reading3-live='+cfg['id'],'--network',cfg['network'],'--network-alias','postgres',
          '--publish','127.0.0.1::5432','--env','POSTGRES_PASSWORD','--env','POSTGRES_USER','--env','POSTGRES_DB',
          '--mount','type=volume,source='+cfg['volume']+',target=/var/lib/postgresql/data','--memory','512m','--pids-limit','128',pgimage)
        record['postgres_started']=True
        for _ in range(120):
            if d('exec',cfg['postgres'],'pg_isready','-h','127.0.0.1','-U','finrun','-d','finrun',timeout=15,check=False).returncode==0:break
            time.sleep(.2)
        else:raise RuntimeError('Live ledger unavailable')
        if not cfg['checkpoint_setup']:
            record['phase']='checkpoint_setup'
            sql=f"""REVOKE CREATE ON SCHEMA public FROM PUBLIC;
CREATE ROLE cp_owner LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD '{cfg['cp_owner_password']}';
CREATE ROLE cp_worker LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD '{cfg['cp_worker_password']}';
CREATE SCHEMA langgraph AUTHORIZATION cp_owner;
ALTER ROLE cp_owner SET search_path=langgraph;ALTER ROLE cp_worker SET search_path=langgraph;
GRANT USAGE ON SCHEMA langgraph TO cp_worker;
ALTER DEFAULT PRIVILEGES FOR ROLE cp_owner IN SCHEMA langgraph GRANT SELECT,INSERT,UPDATE,DELETE ON TABLES TO cp_worker;
ALTER DEFAULT PRIVILEGES FOR ROLE cp_owner IN SCHEMA langgraph GRANT USAGE,SELECT,UPDATE ON SEQUENCES TO cp_worker;
CREATE SCHEMA app AUTHORIZATION finrun;REVOKE ALL ON SCHEMA app FROM PUBLIC,cp_owner,cp_worker;"""
            psql(sql)
            name='finrun-a28-reading3-live-setup-'+uid;owned.append(name)
            d('run','-i','--name',name,'--pull=never','--label','io.finrun.a28-reading3-live='+cfg['id'],'--network',cfg['network'],'--read-only','--cap-drop','ALL',
              '--security-opt','no-new-privileges=true','--entrypoint','python',IMAGE,'-m','finrun_agent.research_v28','checkpoint.setup',
              data=json.dumps({'checkpoint_dsn':f'postgresql://cp_owner:{cfg["cp_owner_password"]}@postgres/finrun'}).encode()+b'\n',timeout=45)
            cfg['checkpoint_setup']=True;savecfg()
        # Load the exact previously reviewed frozen hashes from retained local artifacts.
        record['phase']='approved_frozen_inputs'
        fixtures=folder/'frozen-inputs';fixtures.mkdir()
        for case in review['cases']:
            sha=case['frozen_hash'];assert re.fullmatch('[a-f0-9]{64}',sha)
            raw=(ROOT/'.cache/agent-a1-live-artifacts/history/objects'/sha[:2]/sha).read_bytes()
            assert hashlib.sha256(raw).hexdigest()==sha
            (fixtures/(case['market']+'.json')).write_bytes(raw)
        port=json.loads(d('container','inspect','--format','{{json .NetworkSettings.Ports}}',cfg['postgres']).stdout)['5432/tcp'][0]['HostPort']
        env.update(FINRUN_TEST_DSN=f'postgresql://finrun:{cfg["pg_password"]}@127.0.0.1:{port}/finrun?sslmode=disable',
            FINRUN_A28_READING3_APPROVED_LIVE=approval['scope'],FINRUN_A1_IMAGE=IMAGE,FINRUN_A1_NETWORK=cfg['network'],FINRUN_A1_DOCKER_HOST=docker[2],
            FINRUN_A1_CP_DSN=f'postgresql://cp_worker:{cfg["cp_worker_password"]}@postgres/finrun',FINRUN_A1_FIXTURES=str(fixtures),FINRUN_A1_OUTPUT=str(folder),
            FINRUN_A1_ARTIFACTS=str(ROOT/'.cache/agent-a28-reading3-live-artifacts'),DEEPSEEK_API_KEY=settings.key,
            GOTOOLCHAIN='local',GOPROXY='off',GOCACHE=str(ROOT/'.cache/go-build'),GOMODCACHE=str(ROOT/'.cache/go-mod'))
        proxy=urllib.request.getproxies().get('https','')
        if proxy:
            parsed=urllib.parse.urlsplit(proxy if '://' in proxy else 'http://'+proxy)
            if parsed.hostname in ('127.0.0.1','localhost'):
                proxy=urllib.parse.urlunsplit(parsed._replace(netloc=parsed.netloc.replace(parsed.hostname,'host.docker.internal')))
            env['FINRUN_A1_MODEL_PROXY']=proxy
        record['go_started']=True
        record['phase']='approved_live_go_runtime'
        with (folder/'go-stdout.log').open('wb') as stdout,(folder/'go-stderr.log').open('wb') as stderr:
            process=subprocess.Popen([str(ROOT/'.tools/go1.27.2/go/bin/go.exe'),'test','-count=1','-json','-timeout=34m','./internal/runtimeapp','-run','^TestResearchV28Reading3ApprovedLive$'],cwd=ROOT,env=env,stdout=stdout,stderr=stderr)
            try:code=process.wait(timeout=2050)
            except subprocess.TimeoutExpired:process.terminate();process.wait(timeout=10);raise RuntimeError('Live controller exceeded its bound; ledger retained')
        record['go_exit_code']=code
        budget=psql("SELECT json_build_object('scope',scope,'runs',(SELECT count(*) FROM app.history_live_validation_runs r WHERE r.scope=b.scope),'sends_reserved',sends_reserved,'approval_ref',approval_ref) FROM app.history_live_validation_budget b WHERE scope='agent-a28-reading3-live-20261026';").stdout.decode().strip()
        if budget:record['durable_budget']=json.loads(budget)
        contexts=psql("SELECT coalesce(json_agg(json_build_object('run_id',c.run_id,'model_step',c.model_step,'context_ref',c.context_ref,'input_hash',c.input_hash,'operation_id',o.id,'attempt_id',o.attempt_id,'model_ref',o.result_ref) ORDER BY c.run_id,c.model_step),'[]'::json) FROM app.research_model_contexts c JOIN app.operations o ON o.run_id=c.run_id AND o.logical_key=c.model_step AND o.input_hash=c.input_hash WHERE o.kind='model' AND o.status='completed' AND o.execution_exited;").stdout
        with (folder/'review-dispatch-contexts.json').open('x',encoding='utf-8') as out:
            json.dump(json.loads(contexts),out,ensure_ascii=False,indent=2);out.write('\n')
        record['result']='pass' if code==0 else 'fail'
    except Exception as exc:
        record['error']=type(exc).__name__ # Do not emit DSNs, provider bodies or private configuration.
    finally:
        # Preserve the ledger and a usable manifest even if any cleanup command fails.
        record['cleanup_complete']=False
        (folder/'progress.json').write_text(json.dumps(record,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        if cfg and record.get('postgres_started'):
            children=[]
            try:
                found=d('ps','-aq','--filter','label=io.finrun.deployment=agent-a28-reading3-live-20261026',check=False)
                if found.returncode==0:children=found.stdout.decode().split()
                else:record['children_query']='unknown'
            except Exception as exc:record['children_query']='unknown';record['children_query_error']=type(exc).__name__
            for name in list(dict.fromkeys(children+owned)):
                item={'resource':name,'removed':False,'state':'unknown'}
                try:
                    result=d('rm','-f',name,check=False,timeout=15)
                    item['removed']=result.returncode==0 or b'no such' in (result.stdout+result.stderr).lower()
                    item['state']='removed_or_not_found' if item['removed'] else 'unknown'
                except Exception as exc:item['error']=type(exc).__name__
                record['cleanup'].append(item)
            try:
                d('stop','--time','10',cfg['postgres'],check=False,timeout=20)
                check=d('container','inspect',cfg['postgres'],check=False,timeout=15)
                info=json.loads(check.stdout)[0] if check.returncode==0 else None
                record['postgres_stopped']=bool(info and not info['State']['Running'])
            except Exception as exc:record['postgres_stopped']=False;record['postgres_cleanup_error']=type(exc).__name__
            record['ledger_volume_retained']=cfg['volume'];record['ledger_config_retained']=PRIVATE.relative_to(ROOT).as_posix()
            try:
                d('network','disconnect',cfg['network'],cfg['postgres'],check=False,timeout=15)
                record['network_removed']=d('network','rm',cfg['network'],check=False,timeout=15).returncode==0
            except Exception as exc:record['network_removed']=False;record['network_cleanup_error']=type(exc).__name__
            record['cleanup_complete']=record.get('children_query')!='unknown' and all(x['removed'] for x in record['cleanup']) and record['postgres_stopped'] and record['network_removed']
            if not record['cleanup_complete']:record['result']='fail'
        for log in ('go-stdout.log','go-stderr.log'):
            path=folder/log
            if path.exists():
                data=path.read_bytes()
                if settings.key.encode() in data:path.write_bytes(data.replace(settings.key.encode(),b'[REDACTED]'))
        record['source_sha256']={p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in [ROOT/'internal/runtimeapp/research28_reading3_live_test.go',ROOT/'internal/taskstore/history_live.go',ROOT/'internal/runtimeapp/runtime.go',Path(__file__).resolve()]}
        record['artifact_sha256']={p.relative_to(folder).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.rglob('*') if p.is_file()}
        (folder/'manifest.json').write_text(json.dumps(record,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        print(json.dumps({'result':record['result'],'evidence':str(folder/'manifest.json'),'budget':record.get('durable_budget'),'error':record.get('error')},ensure_ascii=True))
    return int(record['result']!='pass')

if __name__=='__main__':raise SystemExit(main())
