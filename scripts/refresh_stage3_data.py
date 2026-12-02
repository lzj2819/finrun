"""Replace only an idle S3 validation's data container with the rebuilt image."""
import datetime as dt,json,os,pathlib,subprocess,time,urllib.request
ROOT=pathlib.Path(__file__).resolve().parents[1]

def main():
    cfg=json.loads((ROOT/'.cache/s3-validation.json').read_text('utf8'));uid=cfg['validation_id']
    docker=['docker','--host','npipe:////./pipe/dockerDesktopLinuxEngine']
    record={'validation_id':'V-S3-DATA-REFRESH','checked_at':dt.datetime.now(dt.timezone.utc).isoformat(),'result':'fail'}
    def cmd(args,env=None):
        p=subprocess.run(docker+args,capture_output=True,timeout=40,env=env)
        if p.returncode:raise RuntimeError('Owned validation data replacement failed; check local resources')
        return p.stdout.decode().strip()
    try:
        # All migrations/controller tests use their own deployments. At this
        # point no deployment in this validation DB may still be executing.
        active=cmd(['exec',cfg['postgres_container_id'],'psql','-U','finrun','-d','finrun','-Atc',"SELECT count(*) FROM app.runtime_meta WHERE active_attempt_id IS NOT NULL"])
        if active!='0':raise RuntimeError('An execution slot is still active; replacement refused')
        old=json.loads(cmd(['inspect',cfg['data_container_id']]))[0]
        labels=old['Config'].get('Labels')or{}
        if labels.get('io.finrun.project')!='finrun'or labels.get('io.finrun.validation')!=uid:raise RuntimeError('Data ownership differs')
        image=json.loads(cmd(['image','inspect','finrun-data:s2']))[0]
        if image['Os']!='linux':raise RuntimeError('Expected verified Linux image')
        env=os.environ.copy();injected=[]
        for line in old['Config'].get('Env',[]):
            key,_,value=line.partition('=')
            if key in ('FINRUN_DATA_TOKEN','HTTP_PROXY','HTTPS_PROXY','NO_PROXY'):
                env[key]=value;injected+=['--env',key]
        if env.get('FINRUN_DATA_TOKEN')!=cfg['data_token']:raise RuntimeError('Validation service identity differs')
        cmd(['stop','--time','20',old['Id']])
        state=json.loads(cmd(['inspect','--format','{{json .State}}',old['Id']]))
        if state['Running']:raise RuntimeError('Old data service exit unconfirmed')
        cmd(['rm',old['Id']]);record['previous_container']={'id':old['Id'],'exit_confirmed':True,'removed':True}
        new=cmd(['run','-d','--pull=never','--name','finrun-s3-data-'+uid,'--label','io.finrun.project=finrun','--label','io.finrun.validation='+uid,'--network',cfg['network'],'--network-alias','finance-data','--read-only','--cap-drop=ALL','--security-opt=no-new-privileges=true','--memory=512m','--pids-limit=64','--cpus=1','--tmpfs','/tmp:rw,size=32m,mode=1777',*injected,'-p','127.0.0.1::8090',image['Id']],env)
        cfg['data_container_id']=new;cfg['data_image_id']=image['Id'];cfg['containers'].append(new)
        port=json.loads(cmd(['inspect','--format','{{json .NetworkSettings.Ports}}',new]))['8090/tcp'][0]['HostPort'];cfg['data_url']='http://127.0.0.1:'+port
        (ROOT/'.cache/s3-validation.json').write_text(json.dumps(cfg,indent=2)+'\n',encoding='utf8')
        direct=urllib.request.build_opener(urllib.request.ProxyHandler({}))
        for _ in range(60):
            try:
                with direct.open(cfg['data_url']+'/healthz',timeout=.5)as r:cfg['data_instance_id']=json.load(r)['instance_id']
                break
            except OSError:time.sleep(.1)
        else:raise RuntimeError('Replacement service did not become healthy')
        (ROOT/'.cache/s3-validation.json').write_text(json.dumps(cfg,indent=2)+'\n',encoding='utf8')
        record.update(result='pass',data_image_id=image['Id'],new_container_id=new)
    except(OSError,ValueError,RuntimeError,subprocess.SubprocessError)as exc:record['error']=str(exc)
    p=ROOT/'artifacts/validation/s3-data-refresh.json';p.write_text(json.dumps(record,indent=2)+'\n',encoding='utf8');print(json.dumps({'result':record['result'],'evidence':str(p),'error':record.get('error')}))
    return 0 if record['result']=='pass'else 1
if __name__=='__main__':raise SystemExit(main())
