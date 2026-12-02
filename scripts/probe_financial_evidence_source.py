"""Fixed-case public SEC metadata feasibility probe; never invokes a model."""
from __future__ import annotations

import datetime as dt
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'python'))
from finrun_data.history_provider import sec_user_agent


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--expansion', action='store_true', help='Inspect only the three remaining preselected companies')
    args = parser.parse_args()
    cases = [('NVDA', '0001045810'), ('AMZN', '0001018724'), ('COST', '0000909832')] if args.expansion else [('AAPL', '0000320193'), ('MSFT', '0000789019')]
    output = ROOT / 'artifacts/validation' / ('financial-evidence-source-probe-' + dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
    output.mkdir(exist_ok=False)
    rows = []
    started = time.monotonic()
    identity = sec_user_agent()
    with httpx.Client(follow_redirects=False, timeout=15, headers={'User-Agent': identity, 'Accept': 'application/json', 'Accept-Encoding': 'identity'}) as client:
        for ticker, cik in cases:
            if time.monotonic() - started >= 45:
                rows.append({'ticker': ticker, 'status': 'probe_time_limit'})
                break
            url = f'https://data.sec.gov/submissions/CIK{cik}.json'
            row = {'ticker': ticker, 'cik': cik, 'url': url, 'started_at': dt.datetime.now(dt.timezone.utc).isoformat()}
            try:
                with client.stream('GET', url) as response:
                    row['http_status'] = response.status_code
                    data = bytearray()
                    for chunk in response.iter_bytes(65536):
                        if len(data) + len(chunk) > 4 * 1024 * 1024:
                            raise ValueError('metadata_size_limit')
                        if time.monotonic() - started >= 45:
                            raise ValueError('probe_time_limit')
                        data.extend(chunk)
                raw = bytes(data)
                raw_name = f'{ticker}-submissions.raw'
                (output / raw_name).write_bytes(raw)
                row.update(raw_path=raw_name, bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())
                if response.status_code != 200:
                    row['status'] = 'source_http_failure'
                else:
                    obj = json.loads(raw)
                    recent = obj['filings']['recent']
                    keys = ['form', 'reportDate', 'filingDate', 'accessionNumber', 'primaryDocument']
                    if len({len(recent[k]) for k in keys}) != 1 or str(obj['cik']).zfill(10) != cik:
                        raise ValueError('metadata_identity_or_columns_invalid')
                    filings = [dict(zip(keys, values)) for values in zip(*(recent[k] for k in keys)) if values[0] in ('10-K', '10-K/A')]
                    row.update(status='metadata_ok', company_name=obj['name'], filings=filings, historical_files=obj['filings'].get('files', []))
            except Exception as exc:
                # Error class only: request headers and private identity never enter evidence.
                row.update(status='probe_failure', error_type=type(exc).__name__)
            row['finished_at'] = dt.datetime.now(dt.timezone.utc).isoformat()
            rows.append(row)
            if row.get('http_status') in (401, 403, 429) or row['status'] != 'metadata_ok':
                break
            time.sleep(0.3)
    result = {'kind': 'real_source_metadata_probe', 'limits': {'requests': len(cases), 'metadata_bytes_each': 4194304, 'seconds': 45}, 'requests': rows, 'elapsed_seconds': time.monotonic() - started, 'model_calls': 0, 'production_touched': False, 'documents_downloaded': 0}
    (output / 'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'output': str(output), 'results': [{'ticker': r['ticker'], 'status': r['status'], 'http_status': r.get('http_status')} for r in rows]}))
    return 0 if len(rows) == len(cases) and all(r['status'] == 'metadata_ok' for r in rows) else 2


if __name__ == '__main__':
    raise SystemExit(main())
