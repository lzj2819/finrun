"""Run unmodified public SDK examples in an isolated, bounded child process.

The instrumentation records public response bodies, not headers, contact details
or SDK debug logs. It does not replace JSON parsing or alter SDK query results.
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
from decimal import Decimal
import hashlib
import importlib.metadata
import io
import json
import logging
import os
from pathlib import Path
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import uuid

ROOT = Path(__file__).resolve().parents[1]
CASES = ('cn-bank', 'cn-insurance', 'cn-broker', 'hk-tencent', 'hk-hsbc', 'us-apple', 'us-bank')


def child(case: str, out: Path) -> int:
    sys.path.insert(0, str(ROOT / 'python'))
    logging.disable(logging.CRITICAL)
    import requests
    import httpx
    records = []
    total = 0
    blocked = set()
    last = 0.0
    def capture(url, status, body):
        nonlocal total
        total += len(body)
        name = f'raw-{len(records)+1:03d}.body'
        (out / name).write_bytes(body)
        records.append({'url': str(url), 'status': status, 'bytes': len(body),
                        'sha256': hashlib.sha256(body).hexdigest(), 'path': name})
        if status in (401,403,429):
            blocked.add(urllib.parse.urlsplit(str(url)).hostname)
            raise RuntimeError('SDK_SOURCE_ACCESS_STOP')
        if total > 16 * 1024 * 1024:
            raise RuntimeError('SDK_RESPONSE_BUDGET')
    def before(url):
        nonlocal last
        if len(records) >= 32 or urllib.parse.urlsplit(str(url)).hostname in blocked:
            raise RuntimeError('SDK_REQUEST_BUDGET_OR_ACCESS_STOP')
        delay = 0.2 - (time.monotonic() - last)
        if delay > 0:
            time.sleep(delay)
        last = time.monotonic()
    original_requests = requests.Session.send
    def requests_send(session, request, **kwargs):
        before(request.url)
        kwargs['timeout'] = 15
        result = original_requests(session, request, **kwargs)
        capture(result.url, result.status_code, result.content)
        return result
    requests.Session.send = requests_send
    original_httpx = httpx.Client.send
    def httpx_send(client, request, **kwargs):
        before(request.url)
        request.extensions['timeout'] = {'connect':15,'read':15,'write':15,'pool':15}
        result = original_httpx(client, request, **kwargs)
        capture(result.url, result.status_code, result.read())
        return result
    httpx.Client.send = httpx_send
    record = {'case':case, 'result':'fail', 'started_at':dt.datetime.now(dt.timezone.utc).isoformat(), 'raw':records,
              'limits':{'requests':32,'response_total_bytes':16*1024*1024,'child_seconds':100},
              'sdk_versions':{p:importlib.metadata.version(p) for p in ('akshare','edgartools')},
              'scope':'unmodified SDK financial example; not application integration or all-market guarantee'}
    try:
        # Keep progress bars and identification logs private and ephemeral.
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            if case.startswith('cn-'):
                import akshare as ak
                code = {'cn-bank':'SH600036','cn-insurance':'SH601318','cn-broker':'SH600030'}[case]
                frame = ak.stock_profit_sheet_by_report_em(symbol=code)
                record['function'] = 'akshare.stock_profit_sheet_by_report_em'
                record['code'] = code
            elif case.startswith('hk-'):
                import akshare as ak
                code = '00700' if case == 'hk-tencent' else '00005'
                frame = ak.stock_financial_hk_report_em(stock=code, symbol='资产负债表', indicator='报告期')
                record['function'] = 'akshare.stock_financial_hk_report_em'
                record['code'] = code
            else:
                from finrun_data.history_provider import sec_user_agent
                from edgar import Company, set_identity
                set_identity(sec_user_agent())
                code = 'AAPL' if case == 'us-apple' else 'JPM'
                company = Company(code)
                facts = company.get_facts()
                if facts is None:
                    raise RuntimeError('SDK_NO_COMPANY_FACTS')
                frame = facts.to_dataframe()
                record['function'] = 'edgar.Company.get_facts().to_dataframe'
                record['code'] = code
        if frame.empty:
            raise RuntimeError('SDK_EMPTY_DATAFRAME')
        frame.to_csv(out / 'sdk-output.csv', index=False, encoding='utf-8-sig')
        record.update(result='pass', rows=len(frame), columns=list(frame.columns), dtypes={str(k):str(v) for k,v in frame.dtypes.items()}, blocked_hosts=sorted(blocked))
        date_col = next((c for c in ('REPORT_DATE','period_end','end') if c in frame.columns), None)
        if date_col:
            periods = sorted(set(str(x)[:10] for x in frame[date_col].dropna()), reverse=True)
            record.update(period_count=len(periods), latest_periods=periods[:12])
        # Compare raw Decimal literals to SDK DataFrame scalar representations.
        # This audits precision only; it does not change the SDK result.
        comparisons = []
        if case.startswith('cn-'):
            for raw in records:
                if 'lrbAjaxNew' not in raw['url']:
                    continue
                obj = json.loads((out / raw['path']).read_bytes(), parse_float=Decimal)
                for row in obj.get('data', []):
                    matched = frame.loc[frame['REPORT_DATE'].astype(str) == row['REPORT_DATE']]
                    for key in ('OPERATE_INCOME','PARENT_NETPROFIT','NETPROFIT'):
                        if row.get(key) is None or matched.empty:
                            continue
                        scalar = matched.iloc[0][key]
                        comparisons.append({'date':row['REPORT_DATE'][:10],'field':key,'raw_decimal':str(row[key]),
                                            'sdk_scalar':str(scalar),'equal_decimal':Decimal(str(scalar))==Decimal(str(row[key]))})
            record['decimal_comparisons'] = comparisons
            record['decimal_mismatches'] = sum(not c['equal_decimal'] for c in comparisons)
    except Exception as exc:
        # Do not persist str(exc): SDK errors can contain request headers.
        record.update(error_type=type(exc).__name__, blocked_hosts=sorted(blocked))
    finally:
        record['finished_at'] = dt.datetime.now(dt.timezone.utc).isoformat()
        (out / 'manifest.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps({k:record[k] for k in ('case','result','rows','period_count','decimal_mismatches','error_type') if k in record},ensure_ascii=False),flush=True)
    return 0 if record['result']=='pass' else 2


def main() -> int:
    sys.stdout.reconfigure(encoding='utf-8')
    parser=argparse.ArgumentParser()
    parser.add_argument('--case',choices=CASES,required=True)
    parser.add_argument('--child',type=Path)
    args=parser.parse_args()
    if args.child:
        return child(args.case,args.child)
    out=ROOT/'artifacts/validation'/('sdk-'+args.case+'-'+dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:6])
    out.mkdir(parents=True)
    env=os.environ.copy()
    for key,value in urllib.request.getproxies().items():
        if key in ('http','https'):
            env[key+'_proxy']=value
    env['EDGAR_LOCAL_DATA_DIR']=str(out/'sdk-cache')
    env['PYTHONIOENCODING']='utf-8'
    executable=ROOT/'.cache/sdk-evaluation-venv/Scripts/python.exe'
    try:
        result=subprocess.run([str(executable),str(Path(__file__).resolve()),'--case',args.case,'--child',str(out)],env=env,capture_output=True,timeout=100)
        # Only emit our child's JSON summary, never unfiltered third-party logs.
        for line in result.stdout.decode('utf-8','replace').splitlines():
            if line.startswith('{"case":'):
                print(line,flush=True)
        code=result.returncode
    except subprocess.TimeoutExpired:
        (out/'timeout.json').write_text(json.dumps({'case':args.case,'result':'timeout','seconds':100}),encoding='utf-8')
        print(json.dumps({'case':args.case,'result':'timeout'}),flush=True)
        code=2
    print('Evidence:',out/'manifest.json',flush=True)
    return code


if __name__=='__main__':
    raise SystemExit(main())
