"""Bounded CN/HK/SEC history adapters. No model access or currency conversion."""
from __future__ import annotations

import asyncio
import base64
import datetime as dt
import hashlib
import os
from pathlib import Path
import re
import time

import httpx

from .errors import DataError
from .history_model import (CN_INDUSTRY_POLICY, CN_INDUSTRY_POLICY_V2, CN_INDUSTRY_POLICY_V3, CURRENCIES, FETCH_COUNT, FIELD_MAP, empty_fields, fact,
                            finish, iso_date, symbol, HK_MAPPING_VERSION, MAPPING_VERSION)
from .sources import _Session, FINANCE_BASE, parse_source_json, utc_now
from .normalization import TYPE_NAMES
from .selection import SHANGHAI
from .sdk_acquire import acquire as sdk_acquire

HK_URL = 'https://datacenter.eastmoney.com/securities/api/data/v1/get'
CN_TABLES = {'balance_sheet': 'zcfzb', 'income_statement': 'lrb', 'cash_flow': 'xjllb'}
HK_TABLES = {'balance_sheet': 'RPT_HKF10_FN_BALANCE', 'income_statement': 'RPT_HKF10_FN_INCOME',
             'cash_flow': 'RPT_CUSTOM_HKSK_APPFN_CASHFLOW'}
# Exact labels only; no fuzzy mapping or cash-equivalents == monetary-funds guess.
HK_LABELS = {
    'revenue': ('营业额', '营业收入', '经营收入总额'),
    'parent_net_profit': ('股东应占溢利', '本公司拥有人应占溢利'),
    'net_profit': ('除税后溢利',), 'operating_cash_flow': ('经营业务现金净额',),
    'total_assets': ('总资产',), 'total_liabilities': ('总负债',),
    'operating_cost': ('营业成本', '销售成本', '收入成本'),
    'monetary_funds': ('货币资金',), 'short_term_borrowings': ('短期贷款',),
    'long_term_borrowings': ('长期贷款',),
    'noncurrent_liabilities_due_one_year': ('一年内到期的非流动负债',),
    'current_assets': ('流动资产合计',), 'current_liabilities': ('流动负债合计',),
    'accounts_receivable': ('应收帐款', '应收账款'), 'inventory': ('存货',),
    'capital_expenditure': ('购建固定资产、无形资产和其他长期资产支付的现金',),
    'total_equity': ('总权益', '股东权益合计')}
US_TAGS = {
    'revenue': ('RevenueFromContractWithCustomerExcludingAssessedTax', 'Revenues', 'SalesRevenueNet'),
    'parent_net_profit': ('NetIncomeLoss',), 'net_profit': ('ProfitLoss',),
    'operating_cash_flow': ('NetCashProvidedByUsedInOperatingActivities',),
    'total_assets': ('Assets',), 'total_liabilities': ('Liabilities',),
    'operating_cost': ('CostOfRevenue', 'CostOfGoodsAndServicesSold'),
    'short_term_borrowings': ('ShortTermBorrowings',),
    'current_assets': ('AssetsCurrent',), 'current_liabilities': ('LiabilitiesCurrent',),
    'accounts_receivable': ('AccountsReceivableNetCurrent',), 'inventory': ('InventoryNet',),
    'total_equity': ('StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest',)}


def sec_user_agent() -> str:
    value = os.environ.get('SEC_USER_AGENT', '')
    if not value:
        path = Path(__file__).resolve().parents[2] / '.env.sec.local'
        if path.is_file():
            # Read only the dedicated identification file, never the model .env.
            if path.stat().st_size > 4096:
                raise DataError('SEC_CONFIG_INVALID', 'SEC本机识别配置过大')
            lines = path.read_text(encoding='utf-8-sig').splitlines()
            values = [line.split('=', 1)[1].strip().strip('"\'') for line in lines if line.startswith('SEC_USER_AGENT=')]
            value = values[0] if len(values) == 1 else ''
    if not re.fullmatch(r'[^\r\n]{1,100} [A-Za-z0-9.!#$%&\x27*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}', value):
        raise DataError('SEC_CONFIG_REQUIRED', '请在本机配置含项目名和真实联系邮箱的SEC_USER_AGENT；不要在聊天中发送配置')
    return value


class HistorySession(_Session):
    def __init__(self, client: httpx.AsyncClient, as_of: dt.date, user_agent: str | None = None):
        super().__init__(client, 32, 8, 15.0, as_of)
        self.user_agent = user_agent
        self.started = time.monotonic()
        self.last_request = 0.0

    async def request(self, provider, kind, url, *, params=None, form=None, json_response=True):
        # Sequential requests stay below SEC's published 10/sec fair-access cap.
        delay = 0.25 - (time.monotonic() - self.last_request)
        if delay > 0:
            await asyncio.sleep(delay)
        if self.request_count >= 32 or time.monotonic() - self.started >= 120:
            raise DataError('SOURCE_BUDGET_EXCEEDED', '历史取数达到32次或120秒上限')
        self.last_request = time.monotonic()
        self.request_count += 1
        headers = {'User-Agent': self.user_agent if provider == 'sec' else 'FinRunHistory/1.0',
                   'Accept': 'application/json,text/html;q=0.9'}
        if provider == 'sec' and not self.user_agent:
            raise DataError('SEC_CONFIG_REQUIRED', 'SEC识别配置尚未完成')
        if provider != 'sec':
            headers['Referer'] = 'https://www.cninfo.com.cn/' if provider == 'cninfo' else 'https://emweb.securities.eastmoney.com/'
        started = utc_now()
        try:
            async with asyncio.timeout(min(15, max(0.1, 120 - (time.monotonic() - self.started)))):
                async with self.client.stream('POST' if form is not None else 'GET', url, params=params, data=form,
                                              headers=headers, timeout=15, follow_redirects=False) as response:
                    raw = bytearray()
                    async for chunk in response.aiter_bytes():
                        if len(raw) + len(chunk) + self.raw_bytes > 12 * 1024 * 1024:
                            raise DataError('SOURCE_RESPONSE_TOO_LARGE', '历史原始响应超过12MiB总上限')
                        raw.extend(chunk)
                    body = bytes(raw)
                    self.raw_bytes += len(body)
                    record = {'id': f'raw.{len(self.raw_responses)+1:03d}', 'provider': provider, 'kind': kind,
                              'request': {'method': 'POST' if form is not None else 'GET', 'url': url, 'params': params or {}, 'form': form},
                              'started_at': started, 'finished_at': utc_now(), 'http_status': response.status_code,
                              'sha256': hashlib.sha256(body).hexdigest(), 'bytes': len(body),
                              'body_base64': base64.b64encode(body).decode('ascii')}
                    self.raw_responses.append(record)
                    if response.status_code in (401, 403, 429):
                        raise DataError('SOURCE_RATE_LIMITED' if response.status_code == 429 else 'SOURCE_ACCESS_DENIED', '来源限制访问，停止本次取数，不自动重试或绕过')
                    if not 200 <= response.status_code < 300:
                        raise DataError('SOURCE_HTTP_ERROR', '来源返回非成功状态')
                    return (parse_source_json(body) if json_response else body.decode('utf-8-sig')), record
        except (httpx.TransportError, TimeoutError) as exc:
            raise DataError('SOURCE_TRANSPORT_FAILED', '来源传输失败；未使用旧缓存冒充新结果') from exc


def rows(obj: dict, nested=False) -> list[dict]:
    value = obj.get('result') if nested else obj
    if not isinstance(value, dict) or not isinstance(value.get('data'), list) or not all(isinstance(r, dict) for r in value['data']):
        raise DataError('SOURCE_FORMAT_CHANGED', '来源未返回有效数据列表')
    return value['data']


def normalize_cn(company: dict, ends: list[str], responses: list[dict], context: dict) -> dict:
    tables = {kind: {} for kind in CN_TABLES}
    for record in responses:
        if record['kind'] not in tables:
            continue
        for row in rows(parse_source_json(base64.b64decode(record['body_base64']))):
            end = iso_date(row.get('REPORT_DATE'))
            if row.get('SECURITY_CODE') != company['code'] or row.get('SECUCODE') != company['code'] + '.' + company['exchange'] or end not in ends:
                raise DataError('DATA_IDENTITY_MISMATCH', '三表证券身份或请求期间不匹配')
            if end in tables[record['kind']]:
                raise DataError('DATA_VERSION_AMBIGUOUS', '同一报表期间返回多行')
            if row.get('CURRENCY') != 'CNY' or row.get('AMOUNT_UNIT') not in (None, '元', 'yuan') or row.get('CONSOLIDATION') not in (None, '合并', 'consolidated'):
                raise DataError('DATA_SCOPE_UNCONFIRMED', '币种、金额单位或合并范围未确认')
            period_type = {'03-31':'Q1','06-30':'H1','09-30':'Q3','12-31':'FY'}.get(end[5:])
            if period_type is None or row.get('REPORT_TYPE') not in TYPE_NAMES[period_type]:
                raise DataError('DATA_SCOPE_UNCONFIRMED', '报告期或累计报表类型未确认')
            tables[record['kind']][end] = row, record
    periods = []
    for end in ends:
        fields = empty_fields(end)
        for name, (kind, raw_name) in FIELD_MAP.items():
            entry = tables[kind].get(end)
            if entry is None:
                continue
            row, record = entry
            fields[name] = fact(row.get(raw_name), reason='source_field_absent' if raw_name not in row else None,
                                ref=record['sha256'], label=raw_name, source_field=raw_name, currency='CNY', end=end,
                                start=None if kind == 'balance_sheet' else end[:4] + '-01-01',
                                basis='instant' if kind == 'balance_sheet' else 'duration')
        periods.append({'period_end': end, 'report_type': {'03-31':'Q1','06-30':'H1','09-30':'Q3','12-31':'FY'}[end[5:]],
                        'accounting_standard': 'source_consolidated_cn', 'fields': fields})
    company_data = {'market': 'CN', 'code': company['code'], 'exchange': company['exchange'], 'name': company['name'],
                   'source_company_id': company['org_id'], 'sector_template': company['company_type'], 'industry': company['industry']}
    industry_policy = company.get('industry_mapping_version')
    if industry_policy in (CN_INDUSTRY_POLICY_V2, CN_INDUSTRY_POLICY_V3, CN_INDUSTRY_POLICY):
        company_data['industry_policy'] = industry_policy
    return finish(company_data,
                  periods, responses, context['observed_at'], context, len(responses))


# DATE_TYPE_CODE expresses the cumulative stage within the issuer's fiscal year.
HK_STAGES = {'003': (3, '一季报', '第一季度报告'), '002': (6, '中报', '中期报告'),
             '004': (9, '三季报', '第三季度报告'), '001': (12, '年报', '年度报告')}


def hk_fiscal_match(row: dict, meta: dict, end: str, standard_end: str) -> bool:
    """Confirm an offset standard date using the original fiscal close and report list."""
    stage = HK_STAGES.get(row.get('DATE_TYPE_CODE'))
    if not stage or meta.get('REPORT_TYPE') not in stage[1:] or row.get('REPORT_TYPE') != meta['REPORT_TYPE']:
        return False
    if (not meta.get('ACCOUNT_STANDARD') or row.get('ACCOUNT_STANDARD') != meta['ACCOUNT_STANDARD']
            or any(meta.get(k) != row.get(k) for k in ('SECUCODE', 'SECURITY_CODE', 'FISCAL_YEAR'))):
        return False
    try:
        start = dt.date.fromisoformat(iso_date(meta.get('START_DATE')))
        close = dt.date.fromisoformat(iso_date(row.get('ORIG_FISCAL_YEAR')))
    except ValueError:
        return False
    if start.day != 1 or start.month == 1 or row.get('FISCAL_YEAR') not in (
            f'{close.month}-{close.day}', close.strftime('%m-%d')):
        return False
    def last_day(first_month: int, months: int) -> dt.date:
        years, month = divmod(first_month - 1 + months, 12)
        return dt.date(start.year + years, month + 1, 1) - dt.timedelta(days=1)
    return (last_day(start.month, 12) == close and last_day(start.month, stage[0]).isoformat() == end
            and last_day(1, stage[0]).isoformat() == standard_end)


def hk_report_list(responses: list[dict]) -> dict[str, dict | None]:
    records = [r for r in responses if r['kind'] == 'report_dates']
    if not records:
        return {}
    data = rows(parse_source_json(base64.b64decode(records[0]['body_base64'])), True)
    if len(records) != 1 or len(data) != 1 or not isinstance(data[0].get('REPORT_LIST'), list):
        raise DataError('DATA_VERSION_AMBIGUOUS', '港股报告期间来源不唯一')
    result = {}
    for item in data[0]['REPORT_LIST']:
        end = iso_date(item.get('REPORT_DATE'))
        result[end] = item if end not in result else None
    return result


def normalize_hk(code: str, metadata: list[dict], responses: list[dict], context: dict, *, mapping: str = HK_MAPPING_VERSION) -> dict:
    if mapping not in (MAPPING_VERSION, HK_MAPPING_VERSION):
        raise DataError('HISTORY_INTEGRITY_FAILED', '不支持的港股映射版本')
    by_end = {iso_date(r['REPORT_DATE']): r for r in metadata}
    if len(by_end) != len(metadata):
        raise DataError('DATA_VERSION_AMBIGUOUS', '港股报告期间列表不唯一')
    originals = hk_report_list(responses)
    if any(r['kind'] == 'report_dates' for r in responses) and any(originals.get(end) != meta for end, meta in by_end.items()):
        raise DataError('DATA_PERIOD_MISMATCH', '港股报告期与原始期间列表冲突')
    tables = {kind: {} for kind in HK_TABLES}
    company_name, templates = None, set()
    for record in responses:
        kind = record['kind']
        if kind not in tables:
            continue
        for entry in rows(parse_source_json(base64.b64decode(record['body_base64'])), True):
            items = entry.get('VALUE_LIST') if kind == 'cash_flow' else [entry]
            if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
                raise DataError('SOURCE_FORMAT_CHANGED', '港股现金流嵌套结构变化')
            end = iso_date(entry.get('REPORT_DATE'))
            for row in items:
                if row.get('SECUCODE') != code + '.HK' or row.get('SECURITY_CODE') != code or end not in by_end:
                    raise DataError('DATA_IDENTITY_MISMATCH', '港股证券身份或期间不匹配')
                if row.get('REPORT_DATE') and iso_date(row['REPORT_DATE']) != end:
                    raise DataError('DATA_PERIOD_MISMATCH', '港股嵌套科目报告期不一致')
                standard_end = iso_date(row['STD_REPORT_DATE']) if row.get('STD_REPORT_DATE') else end
                if standard_end != end and (not originals or not hk_fiscal_match(row, by_end[end], end, standard_end)):
                    raise DataError('DATA_PERIOD_MISMATCH', '港股实际报告期、标准报告期与原始财年证据不一致')
                currency = row.get('CURRENCY_CODE') or row.get('CURRENCY_ABBR')
                if (not isinstance(currency, str) or not re.fullmatch('[A-Z]{3}', currency)
                        or (row.get('CURRENCY_ABBR') and row['CURRENCY_ABBR'] != currency)
                        or CURRENCIES.get(by_end[end].get('CURRENCY'), by_end[end].get('CURRENCY')) != currency):
                    raise DataError('DATA_SCOPE_UNCONFIRMED', '港股原币与报告摘要币种冲突，不自动换汇')
                company_name = row.get('SECURITY_NAME_ABBR')
                templates.add(row.get('ORG_TYPE'))
                tables[kind].setdefault(end, []).append((row, record, currency))
    periods = []
    for end, meta in sorted(by_end.items(), reverse=True):
        fields = empty_fields(end)
        for name, (kind, _) in FIELD_MAP.items():
            matches = [item for item in tables[kind].get(end, []) if item[0].get('ITEM_NAME') in HK_LABELS[name]]
            if name == 'revenue' and mapping == HK_MAPPING_VERSION:
                # Direct consolidated total only. Never add turnover + Others,
                # or fall back to a similarly named component/subtotal.
                matches = [item for item in tables[kind].get(end, []) if item[0].get('ITEM_NAME') == '营运收入' and item[0].get('STD_ITEM_CODE') == '004001999']
                fields[name]['missing_reason'] = 'total_revenue_unconfirmed'
            if len(matches) > 1:
                fields[name]['missing_reason'] = 'source_field_ambiguous'
                continue
            if not matches:
                continue
            row, record, currency = matches[0]
            start = None
            if kind != 'balance_sheet':
                try:
                    start = iso_date(row.get('START_DATE'))
                    if start > end or (meta.get('START_DATE') and start != iso_date(meta['START_DATE'])):
                        start = None
                except ValueError:
                    start = None
                if not start:
                    fields[name]['missing_reason'] = 'duration_start_unconfirmed'
                    continue
            fields[name] = fact(row.get('AMOUNT'), reason=None, ref=record['sha256'], label=row.get('ITEM_NAME'),
                                source_field=row.get('STD_ITEM_CODE'), currency=currency, start=start, end=end,
                                basis='instant' if kind == 'balance_sheet' else 'duration')
        periods.append({'period_end': end, 'report_type': meta['REPORT_TYPE'],
                        'accounting_standard': meta.get('ACCOUNT_STANDARD'), 'fields': fields})
    if not company_name:
        raise DataError('HISTORY_NOT_FOUND', '港股无可核实证券身份的财务科目')
    return finish({'market': 'HK', 'code': code, 'exchange': 'HK', 'name': company_name,
                   'source_company_id': code + '.HK', 'sector_template': ','.join(sorted(str(t) for t in templates))},
                  periods, responses, context['observed_at'], context, len(responses), mapping=mapping)


def normalize_us(code: str, cik: str, submissions: dict, facts: dict, responses: list[dict], context: dict) -> dict:
    if str(facts.get('cik', '')).zfill(10) != cik or str(submissions.get('cik', '')).zfill(10) != cik or code not in submissions.get('tickers', []):
        raise DataError('DATA_IDENTITY_MISMATCH', 'SEC公司身份、CIK及交易代码不一致')
    filings = submissions.get('filings', {}).get('recent', {})
    periods = {}
    for form, end, filed in zip(filings.get('form', []), filings.get('reportDate', []), filings.get('filingDate', [])):
        if form not in ('10-K', '10-Q', '20-F', '40-F') or not end or end > context['as_of'] or filed > context['as_of']:
            continue
        periods.setdefault(iso_date(end), form)
    ends = sorted(periods, reverse=True)[:FETCH_COUNT]
    taxonomy = facts.get('facts', {}).get('us-gaap', {})
    ref = next(r['sha256'] for r in responses if r['kind'] == 'companyfacts')
    result = []
    for end in ends:
        fields = empty_fields(end)
        for name, (kind, _) in FIELD_MAP.items():
            # No US tag is invented for Chinese monetary-funds/loan/combined
            # capital-expenditure definitions; unmatched raw concepts survive.
            for tag in US_TAGS.get(name, ()):
                concept = taxonomy.get(tag)
                if not isinstance(concept, dict):
                    continue
                units = concept.get('units', {})
                currencies = [c for c in units if re.fullmatch('[A-Z]{3}', c)]
                if len(currencies) != 1:
                    fields[name]['missing_reason'] = 'source_currency_ambiguous'
                    break
                currency = currencies[0]
                candidates = []
                for row in units[currency]:
                    if row.get('end') != end or row.get('form') not in ('10-K', '10-Q', '20-F', '40-F', '10-K/A', '10-Q/A', '20-F/A', '40-F/A') or row.get('filed', '9999') > context['as_of']:
                        continue
                    if kind != 'balance_sheet':
                        if not row.get('start'):
                            continue
                        days = (dt.date.fromisoformat(end) - dt.date.fromisoformat(iso_date(row['start']))).days
                        if not 60 <= days <= 380:
                            continue
                    elif row.get('start'):
                        continue
                    candidates.append(row)
                if not candidates:
                    continue
                if kind != 'balance_sheet':
                    earliest = min(r['start'] for r in candidates)
                    candidates = [r for r in candidates if r['start'] == earliest]
                latest = max(r['filed'] for r in candidates)
                selected = [r for r in candidates if r['filed'] == latest]
                values = {str(r.get('val')) for r in selected}
                if len(values) != 1:
                    fields[name]['missing_reason'] = 'source_fact_ambiguous'
                    break
                row = selected[0]
                fields[name] = fact(row.get('val'), reason=None, ref=ref, label=concept.get('label', tag),
                                    source_field='us-gaap:' + tag, currency=currency,
                                    start=None if kind == 'balance_sheet' else iso_date(row['start']), end=end,
                                    basis='instant' if kind == 'balance_sheet' else 'duration')
                break
        report_type = 'XBRL context: ' + periods[end] if context.get('period_policy') else periods[end]
        result.append({'period_end': end, 'report_type': report_type, 'accounting_standard': 'us-gaap' if taxonomy else 'unmapped_taxonomy', 'fields': fields})
    return finish({'market': 'US', 'code': code, 'exchange': ','.join(submissions.get('exchanges', [])),
                   'name': submissions.get('name'), 'source_company_id': cik, 'sector_template': str(submissions.get('sic') or 'not_classified')},
                  result, responses, context['observed_at'], context, len(responses))


class HistoryProvider:
    def __init__(self, client: httpx.AsyncClient | None = None, *, as_of: dt.date | None = None):
        self.client = client
        self.as_of = as_of or dt.datetime.now(SHANGHAI).date()

    async def fetch(self, market: str, code: str) -> dict:
        code = symbol(market, code)
        ua = sec_user_agent() if market == 'US' else None
        if self.client is not None:
            return await self._fetch(HistorySession(self.client, self.as_of, ua), market, code)
        async with httpx.AsyncClient(limits=httpx.Limits(max_connections=2, max_keepalive_connections=1), follow_redirects=False) as client:
            return await self._fetch(HistorySession(client, self.as_of, ua), market, code)

    async def _fetch(self, session: HistorySession, market: str, code: str) -> dict:
        context = {'market': market, 'code': code, 'observed_at': utc_now(), 'as_of': self.as_of.isoformat()}
        try:
            async with asyncio.timeout(120):
                if market == 'CN':
                    company = await session.company(code, allow_financial=True, allow_unknown_industry=True)
                    announcement = await session.discover(company)
                    if announcement['is_revision']:
                        raise DataError('REVISION_DATA_UNCONFIRMED', '最新公告存在未核实修订，原始证据保留，停止标准化')
                    obj, _ = await session.request('eastmoney_finance', 'report_dates', FINANCE_BASE + 'zcfzbDateAjaxNew',
                                                   params={'companyType': company['company_type'], 'reportDateType': '0', 'code': company['exchange'] + company['code']})
                    ends = sorted({iso_date(r['REPORT_DATE']) for r in rows(obj) if iso_date(r['REPORT_DATE']) <= announcement['period']['end']}, reverse=True)[:FETCH_COUNT]
                    if not ends or ends[0] != announcement['period']['end']:
                        raise DataError('LATEST_DATA_PENDING', '最新公告与结构化报表最新期间不一致')
                    acquired = await sdk_acquire({'market':'CN', 'code':company['code'], 'exchange':company['exchange'], 'ends':ends, 'max_requests':32-session.request_count})
                    self._merge(session, acquired)
                    context['sdk'] = acquired['versions']
                    context.update(company=company, ends=ends, announcement=announcement, request_count=session.request_count)
                    return normalize_cn(company, ends, session.raw_responses, context)
                if market == 'HK':
                    acquired = await sdk_acquire({'market':'HK','code':code})
                    self._merge(session, acquired)
                    context['sdk'] = acquired['versions']
                    obj = parse_source_json(base64.b64decode(next(r['body_base64'] for r in acquired['records'] if r['kind']=='report_dates')))
                    values = rows(obj, True)
                    if len(values) != 1 or not isinstance(values[0].get('REPORT_LIST'), list):
                        raise DataError('HISTORY_NOT_FOUND', '未取得唯一港股财报期间列表')
                    metadata = sorted(values[0]['REPORT_LIST'], key=lambda r: iso_date(r['REPORT_DATE']), reverse=True)
                    metadata = [r for r in metadata if iso_date(r['REPORT_DATE']) <= self.as_of.isoformat()][:FETCH_COUNT]
                    if len({iso_date(r['REPORT_DATE']) for r in metadata}) != len(metadata):
                        raise DataError('DATA_VERSION_AMBIGUOUS', '港股报告期间列表不唯一')
                    dates = [iso_date(r['REPORT_DATE']) for r in metadata]
                    for kind, report in HK_TABLES.items():
                        for offset in range(0, len(dates), 5):
                            expected, received = None, 0
                            for page in range(1, 9):
                                obj, _ = await session.request('eastmoney_hk', kind, HK_URL, params={
                                    'reportName': report, 'columns': 'ALL', 'filter': '(SECUCODE="' + code + '.HK")(REPORT_DATE in (' + ','.join("'" + d + "'" for d in dates[offset:offset+5]) + '))',
                                    'pageNumber': str(page), 'pageSize': '500', 'sortTypes': '-1', 'sortColumns': 'REPORT_DATE', 'source': 'F10', 'client': 'PC'})
                                batch = rows(obj, True)
                                total, pages = obj['result'].get('count'), obj['result'].get('pages')
                                if type(total) is not int or type(pages) is not int or pages < 1 or pages > 8 or expected not in (None, total):
                                    raise DataError('SOURCE_FORMAT_CHANGED', '港股分页总量不一致或超过上限')
                                expected, received = total, received + len(batch)
                                if page == pages:
                                    if received != total:
                                        raise DataError('SOURCE_FORMAT_CHANGED', '港股分页结果未完整取得')
                                    break
                            else:
                                raise DataError('SOURCE_BUDGET_EXCEEDED', '港股分页上限耗尽')
                    context.update(metadata=metadata,request_count=session.request_count)
                    return normalize_hk(code, metadata, session.raw_responses, context)
                acquired = await sdk_acquire({'market':'US','code':code}, session.user_agent)
                self._merge(session, acquired)
                context['sdk'] = acquired['versions']
                cik = acquired['cik']
                submissions, facts = sec_objects(session.raw_responses, code, self.as_of.isoformat())
                context['period_policy'] = 'sec_assets_fact_ends'
                context.update(cik=cik,request_count=session.request_count)
                return normalize_us(code, cik, submissions, facts, session.raw_responses, context)
        except DataError as exc:
            prior = exc.details.get('raw_responses', [])
            exc.details.update(raw_responses=session.raw_responses + [r for r in prior if r not in session.raw_responses], request_count=session.request_count)
            raise
        except TimeoutError as exc:
            raise DataError('SOURCE_TIMEOUT', '历史操作达到120秒限时', {'raw_responses':session.raw_responses}) from exc
        except (KeyError, ValueError, TypeError, StopIteration) as exc:
            raise DataError('SOURCE_FORMAT_CHANGED', '来源结构变化，停止而不猜测字段', {'raw_responses':session.raw_responses}) from exc

    @staticmethod
    def _merge(session: HistorySession, result: dict) -> None:
        records = result['records']
        count = result.get('request_count',len(records))
        if session.request_count + count > 32 or session.raw_bytes + sum(r['bytes'] for r in records) > 12 * 1024 * 1024:
            raise DataError('SOURCE_BUDGET_EXCEEDED', 'SDK与公告查询合计超过32请求或12MiB')
        session.raw_responses.extend(records)
        session.request_count += count
        session.raw_bytes += sum(r['bytes'] for r in records)


def sec_objects(raw: list[dict], code: str | None = None, as_of: str | None = None) -> tuple[dict, dict]:
    objects = {r['kind']:parse_source_json(base64.b64decode(r['body_base64'])) for r in raw if r['kind'] in ('submissions','companyfacts','sec_directory')}
    if 'submissions' not in objects:
        directory, facts = objects['sec_directory'], objects['companyfacts']
        matches = [dict(zip(directory['fields'],row)) for row in directory['data'] if row[directory['fields'].index('ticker')] == code]
        if len(matches) != 1 or str(matches[0]['cik']).zfill(10) != str(facts.get('cik','')).zfill(10):
            raise DataError('DATA_IDENTITY_MISMATCH','SEC证券映射与公司财务事实身份不一致')
        taxonomies = facts.get('facts',{})
        anchor = taxonomies.get('us-gaap',{}).get('Assets') or taxonomies.get('ifrs-full',{}).get('Assets')
        if not isinstance(anchor,dict):
            raise DataError('HISTORY_PERIOD_UNCONFIRMED','SEC没有可确认报告期的标准总资产事实；不从任意指标猜测期间')
        by_end = {}
        for values in anchor.get('units',{}).values():
            for row in values:
                form = row.get('form','').removesuffix('/A')
                if form not in ('10-K','10-Q','20-F','40-F') or row.get('start') or row.get('end','9999') > as_of or row.get('filed','9999') > as_of:
                    continue
                end = iso_date(row['end'])
                if end not in by_end or row['filed'] > by_end[end]['filed']:
                    by_end[end] = row
        chosen = sorted(by_end,reverse=True)[:FETCH_COUNT]
        return {'cik':facts['cik'],'tickers':[code],'name':facts.get('entityName'), 'exchanges':[matches[0].get('exchange') or 'unconfirmed'],
                'filings':{'recent':{'form':[by_end[e]['form'].removesuffix('/A') for e in chosen], 'reportDate':chosen, 'filingDate':[by_end[e]['filed'] for e in chosen]}}}, facts
    submissions = objects['submissions']
    for record in raw:
        if record['kind'] == 'submissions_history':
            old = parse_source_json(base64.b64decode(record['body_base64']))
            for key, values in submissions['filings']['recent'].items():
                if isinstance(values, list):
                    values.extend(old.get(key, []))
    return submissions, objects['companyfacts']


def replay(envelope: dict) -> dict:
    """Re-extract normalized values from immutable raw bytes, without network."""
    from .history_model import validate_envelope
    validate_envelope(envelope)
    c = envelope['normalization_context']
    raw = envelope['raw_responses']
    if c['market'] == 'CN':
        expected = normalize_cn(c['company'], c['ends'], raw, c)
    elif c['market'] == 'HK':
        expected = normalize_hk(c['code'], c['metadata'], raw, c, mapping=envelope['dataset']['mapping_version'])
    else:
        submissions, facts = sec_objects(raw,c['code'],c['as_of'])
        expected = normalize_us(c['code'], c['cik'], submissions, facts, raw, c)
    if expected['dataset'] != envelope['dataset'] or expected['quality'] != envelope['quality']:
        raise DataError('HISTORY_REPLAY_MISMATCH', '标准数据不能从所存原始响应重放得到')
    return expected
