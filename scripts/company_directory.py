"""Public listing names only. No search terms, credentials or user history in the index."""
from __future__ import annotations

import concurrent.futures
import json
import os
from pathlib import Path
import re
import sys
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
SOURCES = {
    'CN': 'https://www.cninfo.com.cn/new/data/szse_stock.json',
    'HK': 'https://www.cninfo.com.cn/new/data/hke_stock.json',
    'US': 'https://www.sec.gov/files/company_tickers_exchange.json',
}
MAX_BYTES = 8 << 20
TTL = 7 * 86400


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def download(market):
    if market == 'US':
        sys.path.insert(0, str(ROOT / 'python'))
        from finrun_data.history_provider import sec_user_agent
        headers = {'User-Agent': sec_user_agent()}
    else:
        headers = {'Referer': 'https://www.cninfo.com.cn/'}
    request = urllib.request.Request(SOURCES[market], headers=headers)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    with opener.open(request, timeout=8) as response:
        raw = response.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES or response.status != 200:
            raise ValueError('invalid directory')
    return parse(market, json.loads(raw))


def parse(market, data):
    if market == 'US':
        fields = data['fields']
        records = (dict(zip(fields, row)) for row in data['data'])
    else:
        records = data['stockList']
    by_code = {}
    for row in records:
        if market == 'US':
            code, name, initials = row.get('ticker'), row.get('name'), ''
            if row.get('exchange') not in ('Nasdaq', 'NYSE', 'NYSE American', 'CBOE'):
                continue
            pattern = r'[A-Z][A-Z0-9.-]{0,14}'
        else:
            code, name, initials = row.get('code'), row.get('zwjc'), row.get('pinyin') or ''
            if row.get('category') != ('A股' if market == 'CN' else '港股'):
                continue
            pattern = r'(?:00|30|60|68)[0-9]{4}' if market == 'CN' else r'[0-9]{5}'
        if (not isinstance(code, str) or not re.fullmatch(pattern, code)
                or not isinstance(name, str) or not 0 < len(name.strip()) <= 150 or not name.isprintable()):
            continue
        key = initials.lower() if isinstance(initials, str) and re.fullmatch('[a-zA-Z0-9]{1,24}', initials) else ''
        by_code[code] = [code, name.strip(), key]
    return sorted(by_code.values())


def read(directory):
    path = directory / 'companies.json'
    try:
        if path.is_symlink() or path.stat().st_size > MAX_BYTES:
            return {}
        data = json.loads(path.read_bytes())
        return {m: part for m, part in data.items() if m in SOURCES and isinstance(part, dict)
                and isinstance(part.get('rows'), list) and isinstance(part.get('updated'), int)}
    except (OSError, ValueError, AttributeError):
        return {}


def summary(directory, force=False, refresh=False):
    data = read(directory)
    now = int(time.time())
    due = [m for m in SOURCES if not 0 <= now - data.get(m, {}).get('updated', 0) < TTL]
    if refresh and (due or force):
        directory.mkdir(parents=True, exist_ok=True)
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
            requests = {m: pool.submit(download, m) for m in (SOURCES if force else due)}
            for market, request in requests.items():
                try:
                    rows = request.result()
                    if len(rows) < max(100, len(data.get(market, {}).get('rows', [])) // 2):
                        continue
                    data[market] = {'updated': now, 'rows': rows}
                except Exception:
                    # Never replace a usable market with an error page or partial response.
                    continue
        raw = json.dumps(data, ensure_ascii=False, separators=(',', ':')).encode()
        if len(raw) > MAX_BYTES:
            raise ValueError('directory too large')
        pending = directory / 'companies.tmp'
        pending.write_bytes(raw)
        os.replace(pending, directory / 'companies.json')
    return {m: {'count': len(data.get(m, {}).get('rows', [])),
                'state': 'missing' if m not in data else
                'ready' if 0 <= now - data[m]['updated'] < TTL else 'stale'} for m in SOURCES}
