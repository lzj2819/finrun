"""Read-only fixed-image audit launcher; no model or data-source networking."""
import argparse
from pathlib import Path
from datetime import datetime,timezone
import hashlib,json,subprocess,uuid
ROOT=Path(__file__).resolve().parents[1]
IMAGE='sha256:298d88ae53dc2d67041d7eee25a161c184f01ee54132643aca8aae7d17e9071e'
def main():
 parser=argparse.ArgumentParser();parser.add_argument('--folder',required=True);args=parser.parse_args()
 folder=Path(args.folder).resolve();assert folder.is_relative_to(ROOT/'artifacts/validation')
 ident=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:6];name='finrun-reading3-audit-'+ident
 docker=['docker','--host','npipe:////./pipe/dockerDesktopLinuxEngine']
 command=[*docker,'run','--name',name,'--pull=never','--label','io.finrun.reading3-audit='+ident,'--network','none','--read-only','--cap-drop=ALL','--security-opt=no-new-privileges=true','--memory=768m','--pids-limit=128','--tmpfs','/tmp:rw,size=134217728,mode=1777']
 for relative in ('scripts','internal','cmd','contracts','docs/evidence','tests','go.mod','go.sum','artifacts/validation'):
  command+=['--mount',f'type=bind,source={ROOT/relative},target=/opt/finrun/{relative},readonly']
 command+=['--mount',f'type=bind,source={folder},target=/opt/finrun/artifacts/validation/{folder.name}','--mount',f'type=bind,source={ROOT/".cache/agent-a28-reading3-live-artifacts/history/objects"},target=/opt/finrun/.cache/agent-a28-reading3-live-artifacts/history/objects,readonly','--entrypoint','python',IMAGE,'/opt/finrun/scripts/audit_reading3_live.py','--folder','/opt/finrun/artifacts/validation/'+folder.name]
 record={'stage':'reading3-fixed-Linux-exact-audit','result':'fail','image_id':IMAGE,'network':'none','external_model_calls':0,'source_requests':0,'auditor_sha256':hashlib.sha256((ROOT/'scripts/audit_reading3_live.py').read_bytes()).hexdigest(),'container':name}
 try:
  p=subprocess.run(command,capture_output=True,timeout=180);record['exit_code']=p.returncode
  for label,raw in [('stdout',p.stdout),('stderr',p.stderr)]:(folder/('audit-linux-'+ident+'-'+label+'.log')).write_bytes(raw)
  if p.returncode==0:record['result']='pass'
 except subprocess.TimeoutExpired:record['error']='TimeoutExpired'
 finally:
  try:
   q=subprocess.run([*docker,'inspect',name],capture_output=True,timeout=15)
   if q.returncode==0:
    obj=json.loads(q.stdout)[0];assert obj['Config']['Labels']['io.finrun.reading3-audit']==ident
    record['execution_exited']=not obj['State']['Running'];record['container_exit_code']=obj['State']['ExitCode']
    q=subprocess.run([*docker,'rm','-f',name],capture_output=True,timeout=15);record['removed']=q.returncode==0
   else:record['removed']=b'no such' in q.stderr.lower()
  except Exception as exc:record['removed']=False;record['cleanup_error']=type(exc).__name__
  if not record.get('removed'):record['result']='fail'
  (folder/('audit-linux-'+ident+'.json')).write_text(json.dumps(record,ensure_ascii=False,indent=2)+'\n',encoding='utf8');print(json.dumps(record))
 return int(record['result']!='pass')
if __name__=='__main__':raise SystemExit(main())
