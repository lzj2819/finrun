"""Separate multi-market history contract; does not change the runtime snapshot."""
from __future__ import annotations

import base64
import copy
import datetime as dt
import hashlib
import json
import re
from decimal import Decimal

from .errors import DataError
from .normalization import FIELD_MAP, decimal_value

VERSION = 'financial-history.1.0'
MAPPING_VERSION = 'sdk-native-seventeen.1'
HK_MAPPING_VERSION = 'hk-total-revenue.2'
CN_INDUSTRY_POLICY_V2 = 'cn-industry-policy.2'
CN_INDUSTRY_POLICY_V3 = 'cn-industry-policy.3'
CN_INDUSTRY_POLICY = 'cn-industry-policy.4'

def mapping_version(market: str) -> str:
    return HK_MAPPING_VERSION if market == 'HK' else MAPPING_VERSION
DISPLAY_COUNT = 12
FETCH_COUNT = 20
FIELD_MAP = {**FIELD_MAP,
    'operating_cost': ('income_statement', 'OPERATE_COST'),
    'monetary_funds': ('balance_sheet', 'MONETARYFUNDS'),
    'short_term_borrowings': ('balance_sheet', 'SHORT_LOAN'),
    'long_term_borrowings': ('balance_sheet', 'LONG_LOAN'),
    'noncurrent_liabilities_due_one_year': ('balance_sheet', 'NONCURRENT_LIAB_1YEAR'),
    'current_assets': ('balance_sheet', 'TOTAL_CURRENT_ASSETS'),
    'current_liabilities': ('balance_sheet', 'TOTAL_CURRENT_LIAB'),
    'accounts_receivable': ('balance_sheet', 'ACCOUNTS_RECE'),
    'inventory': ('balance_sheet', 'INVENTORY'),
    'capital_expenditure': ('cash_flow', 'CONSTRUCT_LONG_ASSET'),
    'total_equity': ('balance_sheet', 'TOTAL_EQUITY')}
FIELDS = tuple(FIELD_MAP)
CURRENCIES = {'人民币': 'CNY', '港元': 'HKD', '港币': 'HKD', '美元': 'USD', '欧元': 'EUR', '英镑': 'GBP', '日元': 'JPY', '新加坡元': 'SGD'}


def json_bytes(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')


def digest(value: object) -> str:
    return hashlib.sha256(json_bytes(value)).hexdigest()


def symbol(market: str, code: str) -> str:
    if not isinstance(code, str) or market not in ('CN', 'HK', 'US'):
        raise DataError('INVALID_HISTORY_INPUT', 'market必须是CN/HK/US，code必须是字符串')
    code = code.strip().upper()
    if market == 'CN':
        from .selection import normalize_code
        normalized, hint = normalize_code(code)
        return normalized + ('.' + hint if hint else '')
    if market == 'HK':
        code = code.removesuffix('.HK')
        if not re.fullmatch(r'[0-9]{1,5}', code):
            raise DataError('INVALID_HISTORY_INPUT', '港股代码须为1至5位数字，可带.HK后缀')
        return code.zfill(5)
    code = code.removesuffix('.US')
    if not re.fullmatch(r'[A-Z][A-Z0-9.-]{0,14}', code):
        raise DataError('INVALID_HISTORY_INPUT', '美股须输入交易代码，不能输入任意URL')
    return code


def iso_date(value: object) -> str:
    if not isinstance(value, str) or not re.match(r'^\d{4}-\d{2}-\d{2}(?:$|[ T])', value):
        raise DataError('SOURCE_FORMAT_CHANGED', '来源报告日期格式无法确认')
    text = value[:10]
    dt.date.fromisoformat(text)
    return text


def fact(value: object = None, *, reason: str | None = 'source_field_absent', ref: str | None = None,
         label: str | None = None, currency: str | None = None, start: str | None = None,
         end: str, basis: str, source_field: str | None = None) -> dict:
    amount, missing = decimal_value(value)
    return {'value_decimal': amount, 'missing_reason': (reason or missing) if amount is None else None,
            'source_ref': ref, 'source_field': source_field, 'source_label': label, 'currency': currency,
            'amount_unit': 'native_currency_unit', 'period_basis': basis, 'period_start': start, 'period_end': end}


def empty_fields(end: str) -> dict:
    return {name: fact(end=end, basis='instant' if table == 'balance_sheet' else 'duration')
            for name, (table, _) in FIELD_MAP.items()}


def finish(company: dict, periods: list[dict], raw_responses: list[dict], observed_at: str,
           context: dict, request_count: int, *, mapping: str | None = None) -> dict:
    periods = sorted(periods, key=lambda row: row['period_end'], reverse=True)[:FETCH_COUNT]
    if not periods:
        raise DataError('HISTORY_NOT_FOUND', '来源未返回可确认的历史报告期')
    dataset = {'schema_version': VERSION, 'mapping_version': mapping or mapping_version(company['market']), 'source_mode': 'online',
               'company': company, 'observed_at': observed_at, 'version_policy': 'observed_source_view',
               'acquisition': context.get('sdk', {}),
               'display_periods': [p['period_end'] for p in periods[:DISPLAY_COUNT]], 'periods': periods}
    if context.get('period_policy'):
        dataset['period_selection'] = context['period_policy']
    result = {'schema_version': 'history-envelope.1.0', 'dataset': dataset, 'input_hash': digest(dataset),
              'effective_hash': effective_hash(dataset), 'signal_hash': signal_hash(dataset), 'raw_responses': raw_responses,
              'normalization_context': context, 'request_count': context.get('request_count', request_count),
              'quality': 'partial' if any(f['value_decimal'] is None for p in periods[:DISPLAY_COUNT] for f in p['fields'].values()) else 'complete'}
    validate_envelope(result)
    return result


def effective_hash(dataset: dict) -> str:
    value = copy.deepcopy(dataset)
    value.pop('observed_at', None)
    for period in value['periods']:
        for field in period['fields'].values():
            field.pop('source_ref', None)
    return digest(value)


SIGNAL_FACT_KEYS = ('value_decimal', 'missing_reason', 'currency', 'amount_unit',
                    'period_basis', 'period_start', 'period_end')


def signal_hash(dataset: dict) -> str:
    """Business-signal fingerprint: only changes that alter financial meaning
    (values, availability, currency/unit, period alignment, mapping) change it.
    Implementation details (SDK version, source field/label spellings, company
    display name) are excluded so they cannot mint new monitor versions."""
    periods = [{'period_end': p['period_end'], 'report_type': p.get('report_type', ''),
                'fields': {name: {k: f[k] for k in SIGNAL_FACT_KEYS if k in f}
                           for name, f in p['fields'].items()}}
               for p in dataset['periods']]
    return digest({'schema_version': 'history-signal.1.0',
                   'mapping_version': dataset['mapping_version'], 'periods': periods})


def validate_envelope(value: dict) -> dict:
    try:
        if value['schema_version'] != 'history-envelope.1.0':
            raise ValueError()
        data = value['dataset']
        allowed = (MAPPING_VERSION, HK_MAPPING_VERSION) if data['company']['market']=='HK' else (MAPPING_VERSION,)
        if data['schema_version'] != VERSION or data['mapping_version'] not in allowed or data['source_mode'] != 'online':
            raise ValueError()
        if digest(data) != value['input_hash'] or effective_hash(data) != value['effective_hash']:
            raise ValueError()
        if 'signal_hash' in value and value['signal_hash'] != signal_hash(data):
            raise ValueError()
        if data['version_policy'] != 'observed_source_view' or dt.datetime.fromisoformat(data['observed_at']).tzinfo is None:
            raise ValueError()
        company = data['company']
        symbol(company['market'], company['code'])
        if not isinstance(company['name'], str) or not company['name'] or len(company['name']) > 256:
            raise ValueError()
        records = value['raw_responses']
        if not isinstance(records, list) or not 1 <= len(records) <= 32:
            raise ValueError()
        references, total = set(), 0
        for r in records:
            if 'body_encoding' in r or 'decoded_sha256' in r:
                raise ValueError('unexpected encoding on financial data')
            raw = base64.b64decode(r['body_base64'], validate=True)
            total += len(raw)
            if r['sha256'] != hashlib.sha256(raw).hexdigest() or r['bytes'] != len(raw) or len(raw) > 12 * 1024 * 1024 or total > 12 * 1024 * 1024:
                raise ValueError()
            references.add(r['sha256'])
        rows = data['periods']
        if not isinstance(rows, list) or not 1 <= len(rows) <= FETCH_COUNT:
            raise ValueError()
        ends = [iso_date(p['period_end']) for p in rows]
        if ends != sorted(set(ends), reverse=True) or data['display_periods'] != ends[:DISPLAY_COUNT]:
            raise ValueError()
        for p in rows:
            if set(p['fields']) != set(FIELDS):
                raise ValueError()
            for name, f in p['fields'].items():
                if set(f) != {'value_decimal', 'missing_reason', 'source_ref', 'source_field', 'source_label', 'currency', 'amount_unit', 'period_basis', 'period_start', 'period_end'}:
                    raise ValueError()
                if f['period_end'] != p['period_end'] or f['amount_unit'] != 'native_currency_unit':
                    raise ValueError()
                expected_basis = 'instant' if FIELD_MAP[name][0] == 'balance_sheet' else 'duration'
                if f['period_basis'] != expected_basis:
                    raise ValueError()
                if f['period_start'] is not None and (iso_date(f['period_start']) != f['period_start'] or f['period_start'] > f['period_end'] or expected_basis == 'instant'):
                    raise ValueError()
                if f['value_decimal'] is None:
                    if not isinstance(f['missing_reason'], str) or not f['missing_reason']:
                        raise ValueError()
                elif (not isinstance(f['value_decimal'], str) or decimal_value(f['value_decimal'])[0] != f['value_decimal']
                      or f['missing_reason'] is not None or not isinstance(f['currency'], str)
                      or re.fullmatch(r'[A-Z]{3}', f['currency']) is None or f['source_ref'] not in references
                      or not f['source_field'] or expected_basis == 'duration' and f['period_start'] is None):
                    raise ValueError()
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise DataError('HISTORY_INTEGRITY_FAILED', '历史数据结构、精度、期间或原始响应绑定校验失败') from exc
    return value
