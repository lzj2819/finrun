"""Read-only source/schema/replay/privacy audit plus bounded offline regression."""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'python'))
from finrun_data.history_provider import replay,sec_user_agent
from jsonschema import Draft202012Validator


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    out=ROOT/'artifacts/validation'/('d1-history-delivery-'+dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
    out.mkdir(parents=True,exist_ok=False)
    record={'date':'2026-10-20','result':'fail','datasets':[],'sdk_examples':[], 'source_sha256':{},'limitations':[
        'Only listed real companies are verified, not all listed securities.',
        'Fields may be null when no equivalent source mapping is confirmed.',
        'No new Agent/web/monitor integration, model calls or Docker deployment validation.',
        'SEC periods are financial fact ends, not a full historical filing index.',
        'PDF audit is one bank report with eight amounts, not all fields/periods/markets.']}
    try:
        schema=json.loads((ROOT/'contracts/schemas/history-envelope.schema.json').read_bytes())
        Draft202012Validator.check_schema(schema)
        validator=Draft202012Validator(schema)
        for market,code in (('CN','600036'),('CN','601318'),('CN','600030'),('CN','600519'),('HK','00700'),('HK','00005'),('US','AAPL'),('US','JPM')):
            source=max((ROOT/f'artifacts/history/{market}-{code}').glob('*/envelope.json'),key=lambda p:p.stat().st_mtime)
            value=json.loads(source.read_bytes())
            validator.validate(value)
            replay(value)
            data=value['dataset'];assert len(data['display_periods'])==12 and len(data['periods'])==20
            fields=data['periods'][0]['fields']
            record['datasets'].append({'market':market,'code':code,'name':data['company']['name'],'display_periods':12,'fetched_periods':20,'field_slots_per_period':len(fields),'latest_available_fields':sum(f['value_decimal'] is not None for f in fields.values()),'quality':value['quality'],'currencies':sorted({f['currency'] for p in data['periods'] for f in p['fields'].values() if f['value_decimal'] is not None}),'request_count':value['request_count'],'input_hash':value['input_hash'],'envelope':str(source.relative_to(ROOT)),'envelope_sha256':sha(source),'replay':'pass','schema':'pass'})
        for case in ('cn-bank','cn-insurance','cn-broker','hk-tencent','hk-hsbc','us-apple','us-bank'):
            source=max((ROOT/'artifacts/validation').glob('sdk-'+case+'-*/manifest.json'),key=lambda p:p.stat().st_mtime)
            value=json.loads(source.read_bytes());assert value['result']=='pass'
            for raw in value['raw']:
                assert sha(source.parent/raw['path'])==raw['sha256']
            record['sdk_examples'].append({'case':case,'result':'pass','rows':value['rows'],'request_count':len(value['raw']),'manifest':str(source.relative_to(ROOT)),'manifest_sha256':sha(source),'versions':value['sdk_versions']})
        api=max((ROOT/'artifacts/validation').glob('d1-history-api-*/manifest.json'),key=lambda p:p.stat().st_mtime)
        api_result=json.loads(api.read_bytes());assert api_result['result']=='pass' and api_result['owned_server_exited']
        record['real_tcp_api']={'manifest':str(api.relative_to(ROOT)),'sha256':sha(api),'cases':len(api_result['checks']),'result':'pass'}
        pdf=ROOT/'artifacts/validation/d1-bank-pdf-20261020T090804Z-9efe2f/amount-audit.json'
        pdf_result=json.loads(pdf.read_bytes());assert all(r['equal'] for r in pdf_result['checks'])
        record['official_pdf']={'manifest':str(pdf.relative_to(ROOT)),'sha256':sha(pdf),'amount_comparisons':len(pdf_result['checks']),'result':'pass'}
        files=[*list((ROOT/'python/finrun_data').glob('*.py')), ROOT/'contracts/schemas/history-envelope.schema.json',ROOT/'scripts/evaluate_finance_sdks.py',ROOT/'scripts/probe_history_sources.py',ROOT/'scripts/validate_history_api.py',Path(__file__),ROOT/'tests/python/test_history_data.py',ROOT/'deploy/requirements-history-sdk.txt',ROOT/'deploy/requirements-history-sdk-windows-py314.txt']
        for path in files:record['source_sha256'][str(path.relative_to(ROOT))]=sha(path)
        # Identification is used only for a boolean privacy check; never logged.
        identity=sec_user_agent().encode('utf-8');contact=identity.split(b' ')[-1]
        candidates=[p for p in (ROOT/'docs').rglob('*.md') if p.name=='history-data.md'] + files
        for row in record['datasets']:
            p=ROOT/row['envelope'];candidates.append(p)
            value=json.loads(p.read_bytes())
            for raw in value['raw_responses']:
                body=base64.b64decode(raw['body_base64'])
                if identity in body or contact in body:raise RuntimeError('Private SEC identification appeared in source body')
        for path in candidates:
            raw=path.read_bytes()
            if identity in raw or contact in raw:raise RuntimeError('Private SEC identification appeared in shareable output')
        record['private_identification_absent']=True
        env={**os.environ,'PYTHONPATH':str(ROOT/'python'),'PYTHONIOENCODING':'utf-8'}
        result=subprocess.run([sys.executable,'-u','-m','unittest','discover','-s','tests/python','-p','test_*.py'],cwd=ROOT,env=env,capture_output=True,timeout=60)
        output=result.stdout+result.stderr
        (out/'python-tests.log').write_bytes(output)
        text=output.decode('utf-8','replace')
        match=re.search(r'Ran (\d+) tests',text)
        skips=re.search(r'OK \(skipped=(\d+)\)',text)
        assert result.returncode==0 and match
        record['python_regression']={'discovered':int(match[1]),'skipped':int(skips[1]) if skips else 0,'result':'pass','log':str((out/'python-tests.log').relative_to(ROOT)),'log_sha256':sha(out/'python-tests.log'),'skip_scope':'Host lacks langgraph-checkpoint-postgres; previous Linux baseline is separate evidence'}
        record['result']='pass'
    except Exception as exc:
        record['error_type']=type(exc).__name__
    (out/'manifest.json').write_text(json.dumps(record,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    summary=ROOT/'docs/evidence/d1-history-20261020.json'
    summary.write_text(json.dumps(record,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'result':record['result'],'datasets':len(record['datasets']),'sdk_examples':len(record['sdk_examples']),'python_regression':record.get('python_regression'),'error_type':record.get('error_type'),'evidence':str(out/'manifest.json')},ensure_ascii=False),flush=True)
    return 0 if record['result']=='pass' else 2


if __name__=='__main__':raise SystemExit(main())
