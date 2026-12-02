"""Record isolated host checks without inherited live opt-ins or credentials."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import uuid

ROOT=Path(__file__).resolve().parents[1]


def main():
    folder=ROOT/'artifacts/validation'/('report-b28-host-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:6])
    folder.mkdir()
    sources=[*ROOT.joinpath('python/finrun_agent/research_v28').glob('*.py'),
             *ROOT.joinpath('python/finrun_agent/prompts/research-v2.8').glob('*.md'),
             *ROOT.joinpath('contracts/schemas').glob('*2.8*.json'),ROOT/'contracts/schemas/research-reading.schema.json',
             *ROOT.joinpath('tests/python').glob('test_research_reading*.py')]
    record={'result':'running','external_model_calls':0,'new_source_requests':0,
            'source_sha256':{p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in sources},'checks':[]}
    env={k:v for k,v in os.environ.items() if not k.startswith(('FINRUN_','DEEPSEEK_'))}
    env['PYTHONIOENCODING']='utf-8'
    for name,pattern,bound in [('reading-contract','test_research_reading.py',90),('reading-graph','test_research_reading_workflow.py',180)]:
        try:
            result=subprocess.run([sys.executable,'-m','unittest','discover','-s','tests/python','-p',pattern,'-v'],cwd=ROOT,env=env,capture_output=True,timeout=bound)
            raw,code=result.stdout+result.stderr,result.returncode
        except subprocess.TimeoutExpired as error:raw,code=(error.stdout or b'')+(error.stderr or b''),'timeout'
        (folder/(name+'.log')).write_bytes(raw)
        record['checks'].append({'name':name,'exit_code':code,'bound_seconds':bound,'log':name+'.log'})
        (folder/'result.json').write_text(json.dumps(record,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        if code!=0:break
    record['frozen_2_7_unchanged']=all(hashlib.sha256((ROOT/p).read_bytes()).hexdigest()==h for p,h in json.loads((ROOT/'artifacts/validation/report-b28-offline-20261025T104531Z/baseline.json').read_text(encoding='utf-8'))['frozen_sha256'].items())
    record['source_unchanged']=all(hashlib.sha256((ROOT/p).read_bytes()).hexdigest()==h for p,h in record['source_sha256'].items())
    record['result']='pass' if record['source_unchanged'] and record['frozen_2_7_unchanged'] and all(v['exit_code']==0 for v in record['checks']) else 'fail'
    (folder/'result.json').write_text(json.dumps(record,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'result':record['result'],'evidence':str(folder/'result.json')},ensure_ascii=False))
    return int(record['result']!='pass')


if __name__=='__main__':raise SystemExit(main())
