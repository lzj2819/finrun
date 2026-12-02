"""Bounded host validation and a source-only offline build package; no Docker/live."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import zipfile

ROOT=Path(__file__).resolve().parents[1]


def main():
    target=Path(sys.argv[1]).resolve();target.mkdir(exist_ok=False)
    fixture=Path(sys.argv[2]).resolve()
    env={k:v for k,v in os.environ.items() if not k.startswith(('FINRUN_','DEEPSEEK_'))}
    env.update(PYTHONIOENCODING='utf-8',GOTOOLCHAIN='local',GOPROXY='off',GOCACHE=str(ROOT/'.cache/go-build'),GOMODCACHE=str(ROOT/'.cache/go-mod'))
    go=ROOT/'.tools/go1.27.2/go/bin/go.exe'
    checks=[('python-reading-all',[sys.executable,'-m','unittest','discover','-s','tests/python','-p','test_research_read*.py','-v'],240),
            ('go-build',[str(go),'build','./...'],240),('go-vet',[str(go),'vet','./...'],240),
            ('go-test',[str(go),'test','-count=1','-json','-timeout=180s','./...'],240),
            ('go-python-export',[str(go),'test','./internal/runtimeapp','-run','TestReader2PythonGeneratedExports','-count=1','-v'],120),
            ('runtime-binary',[str(go),'build','-o',str(target/'finrun-runtime-reader2.exe'),'./cmd/runtime'],240)]
    record={'scope':'host mock and compile only','live_model_calls':0,'new_source_requests':0,'deployed':False,'docker_started':False,'checks':[]}
    for name,command,bound in checks:
        command_env={**env}
        if name=='go-python-export':command_env['FINRUN_READER_FIXTURES']=str(fixture)
        try:
            p=subprocess.run(command,cwd=ROOT,env=command_env,capture_output=True,timeout=bound)
            raw=p.stdout+p.stderr;code=p.returncode
        except subprocess.TimeoutExpired as e:raw=(e.stdout or b'')+(e.stderr or b'');code='timeout'
        (target/(name+'.log')).write_bytes(raw)
        record['checks'].append({'name':name,'command':command,'exit_code':code,'bound_seconds':bound,'log':name+'.log'})
        (target/'result.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf8',newline='\n')
    # A buildable source package with file hashes, NOT a successfully built Agent image.
    files=sorted([*ROOT.joinpath('python').rglob('*.py'),*ROOT.joinpath('python/finrun_agent/prompts').rglob('*.md'),*ROOT.joinpath('contracts/schemas').glob('*.json')])
    source_hashes={p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    with zipfile.ZipFile(target/'agent-source-only.zip','w',compression=zipfile.ZIP_DEFLATED) as z:
        for p in files:z.writestr(p.relative_to(ROOT).as_posix(),p.read_bytes())
        z.writestr('BUILD-NOTICE.txt','Source-only package. Agent image build was not completed; Docker daemon was not started. No live model calls or deployment.\n')
    (target/'agent-source-manifest.json').write_text(json.dumps(source_hashes,ensure_ascii=False,indent=2),encoding='utf8',newline='\n')
    baseline=json.loads((ROOT/'artifacts/validation/report-b28-offline-20261025T104531Z/baseline.json').read_text(encoding='utf8'))
    old=json.loads((ROOT/'docs/evidence/report-b28-delivery-20261025T115422Z.json').read_text(encoding='utf8'))
    record['frozen_2_7_files']={p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest()==h for p,h in baseline['frozen_sha256'].items()}
    record['old_44_artifacts']={p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest()==h for p,h in old['artifact_sha256'].items()}
    record['checked_at']=datetime.now(timezone.utc).isoformat()
    record['result']='pass' if all(c['exit_code']==0 for c in record['checks']) and all(record['frozen_2_7_files'].values()) and all(record['old_44_artifacts'].values()) else 'fail'
    record['files']={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in target.iterdir() if p.is_file() and p.name!='result.json'}
    (target/'result.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf8',newline='\n')
    print(json.dumps({'result':record['result'],'evidence':str(target/'result.json')}))
    return int(record['result']!='pass')


if __name__=='__main__':raise SystemExit(main())
