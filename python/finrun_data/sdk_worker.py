"""Fixed, process-isolated SDK acquisition. Amounts stay in original JSON bytes.

SDK functions are unmodified. Only the dates exposed to their batch planner
are restricted to the requested window; original source responses are retained.
"""
from __future__ import annotations

import base64
import contextlib
import datetime as dt
import hashlib
import importlib.metadata
import io
import json
import logging
import os
import re
import sys
import time
from urllib.parse import urlsplit

from .errors import DataError
from .sec_profile import inflate_profile


class StopSDK(Exception):
    def __init__(self, code):
        self.code = code


def main() -> int:
    logging.disable(logging.CRITICAL)
    payload = json.loads(sys.stdin.buffer.read(8193))
    market, code = payload['market'], payload['code']
    records, blocked = [], set()
    started, last, total, attempts = time.monotonic(), 0.0, 0, 0
    versions = {}
    byte_limit = min(12 * 1024 * 1024, max(0, int(payload.get('max_raw_bytes', 12 * 1024 * 1024))))
    seconds_limit = min(100, max(1, int(payload.get('max_seconds', 100))))

    def before(url):
        nonlocal last, attempts
        host = urlsplit(str(url)).hostname
        if host not in ('www.sec.gov', 'data.sec.gov', 'emweb.securities.eastmoney.com', 'datacenter.eastmoney.com'):
            raise StopSDK('SDK_UNEXPECTED_HOST')
        if '-submissions-' in str(url) or '/Archives/' in str(url):
            raise StopSDK('SDK_FULL_HISTORY_FORBIDDEN')
        if attempts >= min(24,payload.get('max_requests',24)) or time.monotonic() - started > seconds_limit:
            raise StopSDK('SOURCE_BUDGET_EXCEEDED')
        if host in blocked:
            raise StopSDK('SOURCE_ACCESS_DENIED')
        if (delay := 0.25 - (time.monotonic() - last)) > 0:
            time.sleep(delay)
        last = time.monotonic()
        attempts += 1

    def read_bounded(chunks):
        body = bytearray()
        for chunk in chunks:
            if total + len(body) + len(chunk) > byte_limit:
                raise StopSDK('SOURCE_RESPONSE_TOO_LARGE')
            body.extend(chunk)
        return bytes(body)

    def capture(url, status, body):
        nonlocal total
        total += len(body)
        if total > byte_limit:
            raise StopSDK('SOURCE_RESPONSE_TOO_LARGE')
        url = str(url)
        kind = 'sdk_metadata'
        if 'companyfacts/' in url:
            kind = 'companyfacts'
        elif 'company_tickers_exchange.json' in url:
            kind = 'sec_directory'
        elif '/submissions/' in url:
            kind = 'submissions_history' if '-submissions-' in url else 'submissions'
        else:
            for prefix, name in (('zcfzbAjaxNew','balance_sheet'),('lrbAjaxNew','income_statement'),('xjllbAjaxNew','cash_flow')):
                if prefix in url:
                    kind = name
        timestamp = dt.datetime.now(dt.timezone.utc).isoformat()
        records.append({'id': f'sdk.{len(records)+1:03d}', 'provider': 'edgartools' if market == 'US' else 'akshare',
                        'kind': kind, 'request': {'method': 'GET', 'url': url, 'params': {}, 'form': None},
                        'started_at': timestamp, 'finished_at': timestamp, 'http_status': status,
                        'sha256': hashlib.sha256(body).hexdigest(), 'bytes': len(body),
                        'body_base64': base64.b64encode(body).decode('ascii')})
        if status in (401,403,429):
            blocked.add(urlsplit(url).hostname)
            raise StopSDK('SOURCE_RATE_LIMITED' if status == 429 else 'SOURCE_ACCESS_DENIED')
        if not 200 <= status < 300:
            raise StopSDK('SOURCE_HTTP_ERROR')

    result = {'status':'error', 'records':records, 'versions':versions}
    try:
        import requests
        import httpx
        original_requests = requests.Session.send
        def requests_send(session, request, **kwargs):
            before(request.url)
            kwargs.update(timeout=15, allow_redirects=False, stream=True)
            try:
                response = original_requests(session, request, **kwargs)
                try:
                    body = read_bounded(response.iter_content(65536))
                    response._content = body
                    response._content_consumed = True
                    capture(response.url,response.status_code,body)
                finally:
                    response.close()
            except requests.RequestException:
                raise StopSDK('SOURCE_TRANSPORT_FAILED') from None
            if market == 'CN' and 'DateAjaxNew' in str(request.url):
                # Limit upstream SDK batching, not the captured financial data.
                original_json = response.json
                def requested_dates(*args, **kw):
                    value = original_json(*args, **kw)
                    if isinstance(value, dict) and isinstance(value.get('data'), list):
                        allowed = set(payload['ends'])
                        value['data'] = [r for r in value['data'] if str(r.get('REPORT_DATE',''))[:10] in allowed]
                    return value
                response.json = requested_dates
            return response
        requests.Session.send = requests_send
        original_httpx = httpx.Client.send
        def httpx_send(client, request, **kwargs):
            before(request.url)
            profile = (market == 'US' and payload.get('purpose') == 'identity'
                       and str(request.url) == f"https://data.sec.gov/submissions/CIK{payload.get('cik')}.json")
            if profile:
                request.headers['Accept-Encoding'] = 'gzip'
            request.extensions['timeout'] = {'connect':15,'read':15,'write':15,'pool':15}
            kwargs['follow_redirects'] = False
            kwargs['stream'] = True
            try:
                response = original_httpx(client, request, **kwargs)
                try:
                    encoding = response.headers.get('Content-Encoding', '').lower()
                    if profile and encoding == 'gzip' and response.status_code == 200:
                        # Keep the actual HTTP entity when the expanded JSON would
                        # exhaust the shared budget. Never drop filings or fields.
                        wire = read_bounded(response.iter_raw(65536))
                        try:
                            body = inflate_profile(wire)
                        except DataError as exc:
                            raise StopSDK(exc.code) from exc
                        if len(body) + total > byte_limit:
                            capture(response.url, response.status_code, wire)
                            records[-1].update(body_encoding='gzip', decoded_sha256=hashlib.sha256(body).hexdigest())
                        else:
                            capture(response.url, response.status_code, body)
                    else:
                        body = read_bounded(response.iter_bytes(65536))
                        capture(response.url, response.status_code, body)
                    response._content = body
                finally:
                    response.close()
            except httpx.HTTPError:
                raise StopSDK('SOURCE_TRANSPORT_FAILED') from None
            return response
        httpx.Client.send = httpx_send
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            if market == 'CN':
                import akshare as ak
                versions['akshare'] = importlib.metadata.version('akshare')
                count = {}
                for name, function in (('balance_sheet',ak.stock_balance_sheet_by_report_em),
                                       ('income_statement',ak.stock_profit_sheet_by_report_em),
                                       ('cash_flow',ak.stock_cash_flow_sheet_by_report_em)):
                    frame = function(symbol=payload['exchange'] + code)
                    if frame.empty:
                        raise StopSDK('HISTORY_NOT_FOUND')
                    count[name] = len(frame)
                result['sdk_rows'] = count
            elif market == 'HK' and payload.get('purpose') == 'identity':
                from akshare.stock.stock_profile_em import stock_hk_company_profile_em
                versions['akshare'] = importlib.metadata.version('akshare')
                if stock_hk_company_profile_em(symbol=code).empty:
                    raise StopSDK('HISTORY_IDENTITY_UNCONFIRMED')
                records[-1]['kind'] = 'hk_profile'
            elif market == 'HK':
                from akshare.stock_fundamental.stock_finance_hk_em import _get_hk_financial_report_list
                versions['akshare'] = importlib.metadata.version('akshare')
                if _get_hk_financial_report_list(stock=code).empty:
                    raise StopSDK('HISTORY_NOT_FOUND')
                records[-1]['kind'] = 'report_dates'
            else:
                from edgar import Company, set_identity
                from edgar.httprequests import download_json
                versions['edgartools'] = importlib.metadata.version('edgartools')
                set_identity(os.environ['SEC_USER_AGENT'])
                if payload.get('purpose') == 'identity':
                    cik = payload.get('cik')
                    if not isinstance(cik,str) or not re.fullmatch('[0-9]{10}',cik):
                        raise StopSDK('SDK_INPUT_INVALID')
                    from edgar.entity.submissions import download_entity_submissions_from_sec
                    if download_entity_submissions_from_sec(int(cik)) is None:
                        raise StopSDK('HISTORY_IDENTITY_UNCONFIRMED')
                    records[-1]['kind'] = 'sec_profile'
                else:
                    directory = download_json('https://www.sec.gov/files/company_tickers_exchange.json')
                    names = directory['fields']
                    matches = [dict(zip(names,row)) for row in directory['data'] if row[names.index('ticker')] == code]
                    if len(matches) != 1:
                        raise StopSDK('STOCK_NOT_FOUND')
                    company = Company(matches[0]['cik'])
                    if company.get_facts() is None:
                        raise StopSDK('HISTORY_NOT_FOUND')
                    result['cik'] = str(company.cik).zfill(10)
        result['status'] = 'ok'
    except StopSDK as exc:
        result['error_code'] = exc.code
    except ModuleNotFoundError:
        result['error_code'] = 'SDK_NOT_CONFIGURED'
    except Exception:
        result['error_code'] = 'SDK_ACQUISITION_FAILED'
    result['request_count'] = attempts
    sys.stdout.buffer.write(json.dumps(result,separators=(',',':'),allow_nan=False).encode('utf-8'))
    return 0 if result['status'] == 'ok' else 2


if __name__ == '__main__':
    raise SystemExit(main())
