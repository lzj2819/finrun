"""Offline host checks for formal reading3; excludes inherited live credentials/opt-ins."""
from datetime import datetime,timezone
import hashlib,json,os
from pathlib import Path
import subprocess,sys,uuid
ROOT=Path(__file__).resolve().parents[1]
def main():
 folder=ROOT/'artifacts/validation'/('reading3-host-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:6]);folder.mkdir()
 env={k:v for k,v in os.environ.items() if not k.startswith(('FINRUN_','DEEPSEEK_'))}
 env.update(PYTHONIOENCODING='utf-8',GOTOOLCHAIN='local',GOPROXY='off',GOCACHE=str(ROOT/'.cache/go-build'),GOMODCACHE=str(ROOT/'.cache/go-mod'))
 go=str(ROOT/'.tools/go1.27.2/go/bin/go.exe')
 sources=sorted([*(ROOT/'python').rglob('*.py'),*(ROOT/'python/finrun_agent/prompts').rglob('*.md'),*(ROOT/'internal').rglob('*.go'),*(ROOT/'internal/runtimeapp/web').glob('*'),*(ROOT/'contracts/schemas').glob('*.json')])
 hashes={p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in sources if p.is_file()}
 checks=[('python-readers',[sys.executable,'-m','unittest','discover','-s','tests/python','-p','test_research_read*.py','-v'],300),('python-legacy-sidecar',[sys.executable,'-m','unittest','discover','-s','tests/python','-p','test_reading_v3.py','-v'],60),('go-build',[go,'build','./...'],240),('go-vet',[go,'vet','./...'],240),('go-tests',[go,'test','-count=1','-json','-timeout=180s','./...'],240),('go-python-reader3',[go,'test','./internal/runtimeapp','-run','TestReader3','-count=1','-v'],120)]
 record={'result':'running','live_model_calls':0,'source_requests':0,'deployed':False,'source_sha256':hashes,'checks':[]}
 for name,cmd,bound in checks:
  current=dict(env)
  if name=='go-python-reader3':current['FINRUN_READER3_FIXTURES']=str(Path(sys.argv[1]).resolve())
  try:
   p=subprocess.run(cmd,cwd=ROOT,env=current,capture_output=True,timeout=bound);raw=p.stdout+p.stderr;code=p.returncode
  except subprocess.TimeoutExpired as e:raw=(e.stdout or b'')+(e.stderr or b'');code='timeout'
  (folder/(name+'.log')).write_bytes(raw);record['checks'].append({'name':name,'command':cmd,'exit_code':code,'log':name+'.log','sha256':hashlib.sha256(raw).hexdigest()})
  (folder/'result.json').write_text(json.dumps(record,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
  if code!=0:break
 record['sources_unchanged']=all(hashlib.sha256((ROOT/p).read_bytes()).hexdigest()==h for p,h in hashes.items())
 protected=json.loads((ROOT/'artifacts/validation/report-b28-offline-20261025T104531Z/baseline.json').read_text(encoding='utf8'))['frozen_sha256']
 protected.update(json.loads((ROOT/'docs/evidence/report-b28-delivery-20261025T115422Z.json').read_text(encoding='utf8'))['artifact_sha256'])
 record['protected_sha256']={p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest()==h for p,h in protected.items()}
 record['result']='pass' if all(v['exit_code']==0 for v in record['checks']) and record['sources_unchanged'] and all(record['protected_sha256'].values()) else 'fail'
 (folder/'result.json').write_text(json.dumps(record,ensure_ascii=False,indent=2)+'\n',encoding='utf8');print(json.dumps({'result':record['result'],'path':str(folder/'result.json')}))
 return int(record['result']!='pass')
if __name__=='__main__':raise SystemExit(main())
