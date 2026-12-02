"""Restore the exact stopped primary 2.7 containers after an idle SQL gate."""
from datetime import datetime,timezone
import hashlib,json,time,uuid
from pathlib import Path
import history_services as s
ROOT=Path(__file__).resolve().parents[1]
def main():
 b=s.base;c=s.load_config();raw=b.CACHE.read_bytes()
 assert c['model_mode']=='live' and c['research_v27_enabled'] and c['research_v27_production_approved'] and not c.get('research_v28_enabled')
 stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:6]
 path=ROOT/'docs/evidence'/('reading3-original-primary-restore-'+stamp+'.json')
 r={'result':'fail','phase':'observe','production_version':'2.7','configuration_changed':False,'external_model_calls':0,'external_source_requests':0,'config_sha256':hashlib.sha256(raw).hexdigest(),'before':{}}
 try:
  for key in ('postgres_container_id','data_container_id','runtime_container_id'):
   item=b._owned(c[key],c);assert not item['state']['Running']
   r['before'][key]={'id':c[key],'image':item['image'],'running':False,'exit_code':item['state']['ExitCode'],'finished_at':item['state'].get('FinishedAt'),'oom_killed':item['state'].get('OOMKilled')}
  r['phase']='start_original_postgres';b._text('start',c['postgres_container_id'])
  for _ in range(80):
   if b.psql('SELECT 1;',cfg=c,check=False).returncode==0:break
   time.sleep(.25)
  else:raise RuntimeError('Original PG readiness unavailable')
  sql="SELECT count(*) FROM app.runs WHERE status='queued'; SELECT count(*) FROM app.runs WHERE status IN ('starting','running'); SELECT count(*) FROM app.runtime_meta WHERE active_attempt_id IS NOT NULL; SELECT (SELECT count(*) FROM app.history_monitors WHERE enabled AND removed_at IS NULL)+(SELECT count(*) FROM app.monitors WHERE enabled AND removed_at IS NULL); SELECT (SELECT count(*) FROM app.history_monitor_checks WHERE finished_at IS NULL)+(SELECT count(*) FROM app.monitor_checks WHERE finished_at IS NULL);"
  counts=b.psql(sql,cfg=c).stdout.decode().strip().splitlines();r['idle_counts']={'queued_runs':counts[0],'active_runs':counts[1],'active_attempts':counts[2],'enabled_subscriptions':counts[3],'unfinished_checks':counts[4]}
  assert counts==['0']*5,'Original DB not idle; scheduler not started'
  b._idle(c)
  schema=b.psql("SELECT max(version) FROM app.schema_versions; SELECT to_regclass('app.research_model_contexts') IS NOT NULL;",cfg=c).stdout.decode().strip().splitlines();assert int(schema[0])>=10 and schema[1]=='t';r['schema_version']=int(schema[0]);r['research_model_contexts_present']=True
  r['phase']='start_original_data_and_runtime'
  b._text('start',c['data_container_id']);b._text('start',c['runtime_container_id'])
  for key in r['before']:
   item=b._owned(c[key],c);assert item['state']['Running'] and item['image']==r['before'][key]['image']
  assert b.CACHE.read_bytes()==raw;r.update(result='pass',phase='original_containers_restored',original_ids_images_preserved=True,original_config_bytes_preserved=True)
 except Exception as exc:r['error']=type(exc).__name__
 finally:
  path.write_text(json.dumps(r,ensure_ascii=False,indent=2)+'\n',encoding='utf8');print(json.dumps({'result':r['result'],'phase':r['phase'],'evidence':path.relative_to(ROOT).as_posix(),'model_calls':0,'source_requests':0}))
 return int(r['result']!='pass')
if __name__=='__main__':raise SystemExit(main())
