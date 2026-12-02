"""Bounded public-source research; raw evidence only, never model/config access."""
from __future__ import annotations

import datetime as dt
import argparse
import gzip
import io
import json
from pathlib import Path
import sys
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'python'))
from finrun_data.sources import parse_source_json
from probe_sources import Probe


def decoded(raw: bytes) -> dict:
    if raw.startswith(b'\x1f\x8b'):
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
            raw = stream.read(1_048_577)
        if len(raw) > 1_048_576:
            raise ValueError('Decompressed response exceeds probe bound')
    return parse_source_json(raw)


def main() -> int:
    args = argparse.ArgumentParser()
    args.add_argument('--phase', choices=('all', 'remaining', 'hk-native'), default='all')
    phase = args.parse_args().phase
    root = Path(__file__).resolve().parents[1]
    out = root / 'artifacts/validation' / ('d1-history-probe-' + dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex[:6])
    out.mkdir(parents=True)
    probe = Probe(out, 20, 200)
    try:
        base = 'https://emweb.securities.eastmoney.com/PC_HSF10/NewFinanceAnalysis/'
        for code, ctype in (('600036', '3'), ('601318', '2'), ('600030', '1')):
            if phase == 'hk-native':
                continue
            if phase == 'remaining' and code != '600030':
                continue
            _, raw = probe.request('eastmoney', 'report_dates', code, base + 'zcfzbDateAjaxNew',
                                   {'companyType': ctype, 'reportDateType': '0', 'code': 'SH' + code})
            if raw is None:
                break
            rows = decoded(raw).get('data', [])
            dates = sorted({row['REPORT_DATE'][:10] for row in rows}, reverse=True)[:2]
            for kind, endpoint in (('balance_sheet', 'zcfzbAjaxNew'), ('income_statement', 'lrbAjaxNew'), ('cash_flow', 'xjllbAjaxNew')):
                _, body = probe.request('eastmoney', kind, code, base + endpoint,
                                        {'companyType': ctype, 'reportDateType': '0', 'reportType': '1', 'dates': ','.join(dates), 'code': 'SH' + code})
                if body is None:
                    return 2
        url = 'https://datacenter.eastmoney.com/securities/api/data/v1/get'
        for code in ('00700', '00005'):
            _, raw = probe.request('eastmoney_hk', 'periods', code, url, {
                'reportName': 'RPT_CUSTOM_HKSK_APPFN_CASHFLOW_SUMMARY',
                'columns': 'SECUCODE,SECURITY_CODE,SECURITY_NAME_ABBR,START_DATE,REPORT_DATE,FISCAL_YEAR,CURRENCY,ACCOUNT_STANDARD,REPORT_TYPE',
                'filter': '(SECUCODE="' + code + '.HK")', 'source': 'F10', 'client': 'PC'})
            if raw is None:
                break
            entries = decoded(raw).get('result', {}).get('data', [])
            if not entries:
                continue
            dates = sorted({r['REPORT_DATE'][:10] for r in entries[0]['REPORT_LIST']}, reverse=True)[:2]
            if phase == 'hk-native':
                for kind, name in (('native_balance', 'RPT_HKF10_FN_BALANCE'), ('native_income', 'RPT_HKF10_FN_INCOME'), ('native_cash', 'RPT_CUSTOM_HKSK_APPFN_CASHFLOW')):
                    probe.request('eastmoney_hk', kind, code, url, {
                        'reportName': name, 'columns': 'ALL',
                        'filter': '(SECUCODE="' + code + '.HK")(REPORT_DATE in (' + ','.join("'" + d + "'" for d in dates) + '))',
                        'pageNumber': '1', 'pageSize': '500', 'sortTypes': '-1', 'sortColumns': 'REPORT_DATE', 'source': 'F10', 'client': 'PC'})
                continue
            for kind, name in (('balance_sheet', 'BALANCE'), ('income_statement', 'INCOME'), ('cash_flow', 'CASHFLOW')):
                _, body = probe.request('eastmoney_hk', kind, code, url, {
                    'reportName': 'RPT_HKF10_FN_' + name + '_PC', 'columns': 'ALL',
                    'filter': '(SECUCODE="' + code + '.HK")(REPORT_DATE in (' + ','.join("'" + d + "'" for d in dates) + '))',
                    'pageNumber': '1', 'pageSize': '500', 'sortTypes': '-1,1', 'sortColumns': 'REPORT_DATE,STD_ITEM_CODE', 'source': 'F10', 'client': 'PC'})
                if body is None:
                    return 2
    finally:
        (out / 'manifest.json').write_text(json.dumps({'scope': 'source discovery; not standardized financial correctness', 'records': probe.records}, ensure_ascii=False, indent=2), encoding='utf-8')
        print('Evidence:', out / 'manifest.json', flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
