"""Companion identity/fiscal evidence; never rewrites a historical amount."""
from __future__ import annotations

import asyncio
import base64
import copy
import datetime as dt
import json
from pathlib import Path
import re
import time

from .errors import DataError
from .history_cache import HistoryService, default_service, TTL_SECONDS
from .sec_profile import profile_body
from .history_model import CN_INDUSTRY_POLICY, CN_INDUSTRY_POLICY_V2, CN_INDUSTRY_POLICY_V3, digest, json_bytes, validate_envelope
from .history_provider import replay
from .sdk_acquire import acquire
from .sources import _CompanyTypeParser, parse_source_json, utc_now

POLICY = 'history-identity-fiscal.1'
CN_METADATA_POLICIES = {CN_INDUSTRY_POLICY_V2: 'history-identity-fiscal.2',
                        CN_INDUSTRY_POLICY_V3: 'history-identity-fiscal.3',
                        CN_INDUSTRY_POLICY: 'history-identity-fiscal.4'}
REFERENCE_ROOT = Path(__file__).resolve().parents[2] / 'contracts/reference'


def classify_us(sic: object) -> str:
    if not isinstance(sic, str) or not re.fullmatch('[0-9]{3,4}', sic):
        return 'unconfirmed'
    catalog = json.loads((REFERENCE_ROOT / 'sec-sic-codes.json').read_bytes())
    code = int(sic)
    if code not in catalog['codes']:
        return 'unconfirmed'
    if 6000 <= code <= 6499:
        return 'financial'
    if code < 6000 or 6500 <= code <= 6599 or 7000 <= code <= 8999:
        return 'nonfinancial'
    return 'unconfirmed'


def classify_hk(label: object) -> str:
    catalog = json.loads((REFERENCE_ROOT / 'hk-industry-categories.json').read_bytes())
    for state in ('financial', 'nonfinancial'):
        if isinstance(label, str) and label in catalog[state]:
            return state
    return 'unconfirmed'


def year_end(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    match = re.fullmatch(r'(?:(\d{2})[-/](\d{2})|(\d{2})(\d{2})|(\d{1,2})月(\d{1,2})日)', value.strip())
    if match is None:
        return None
    parts = [part for part in match.groups() if part is not None]
    try:
        day = dt.date(2000, int(parts[0]), int(parts[1]))
    except ValueError:
        return None
    return day.strftime('%m-%d')


def metadata_policy(company):
    version = company.get('industry_policy')
    if company['market'] != 'CN' or not version:
        return POLICY
    if version not in CN_METADATA_POLICIES:
        raise DataError('HISTORY_ANALYSIS_INTEGRITY_FAILED', '沪深行业资格规则版本不受支持')
    return CN_METADATA_POLICIES[version]


def classify_cn(template: str, industry: object, version: str = CN_INDUSTRY_POLICY) -> str:
    catalog = json.loads((REFERENCE_ROOT / 'cn-industry-policy-v2.json').read_bytes())
    if not isinstance(industry, str) or len(industry) > 256:
        industry = ''
    financial = any(word in industry for word in catalog['financial_keywords'])
    leaf = industry.split('-')[-1].strip()
    if financial and template in ('1', '2', '3', '4'):
        return 'financial'
    if template == '4':
        if leaf in catalog['nonfinancial']:
            return 'nonfinancial'
        if version in (CN_INDUSTRY_POLICY_V3, CN_INDUSTRY_POLICY):
            extension = json.loads((REFERENCE_ROOT / 'cn-industry-policy-v3.json').read_bytes())
            if leaf in extension['nonfinancial_additions']:
                return 'nonfinancial'
        if version == CN_INDUSTRY_POLICY:
            paths = json.loads((REFERENCE_ROOT / 'cn-industry-policy-v4.json').read_bytes())
            if industry in paths['nonfinancial_paths']:
                return 'nonfinancial'
    return 'unconfirmed'


def derive_metadata(envelope: dict, records: list[dict], observed_at: str) -> dict:
    company = envelope['dataset']['company']
    market, code = company['market'], company['code']
    policy = metadata_policy(company)
    eligibility = {'state': 'unconfirmed', 'classification': None, 'source_ref': None, 'source_field': None}
    fiscal = {'year_end': None, 'source_ref': None, 'source_field': None, 'policy': 'current_profile_not_historical_proof'}
    if market == 'CN':
        candidates = [r for r in envelope['raw_responses'] if r['kind'] == 'company_type']
        if len(candidates) != 1:
            raise DataError('HISTORY_IDENTITY_UNCONFIRMED', '缺少唯一沪深报表身份来源')
        record = candidates[0]
        parser = _CompanyTypeParser()
        parser.feed(base64.b64decode(record['body_base64']).decode('utf-8'))
        template = parser.values[0] if len(parser.values) == 1 else None
        if template != company['sector_template'] or parser.security_codes != [code + '.' + company['exchange']]:
            raise DataError('DATA_IDENTITY_MISMATCH', '沪深报表模板与冻结身份冲突')
        state = 'nonfinancial' if template == '4' else 'financial' if template in ('1', '2', '3') else 'unconfirmed'
        if policy != POLICY:
            profiles = [r for r in envelope['raw_responses'] if r['kind'] == 'company_info']
            if len(profiles) != 1:
                raise DataError('HISTORY_IDENTITY_UNCONFIRMED', '缺少唯一沪深行业资料')
            obj = parse_source_json(base64.b64decode(profiles[0]['body_base64']))
            rows = obj.get('jbzl')
            if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
                raise DataError('HISTORY_IDENTITY_UNCONFIRMED', '沪深行业资料结构不唯一')
            row = rows[0]
            industry = row.get('EM2016')
            if (row.get('SECURITY_CODE') != code or row.get('SECUCODE') != code + '.' + company['exchange']
                    or (industry is not None and not isinstance(industry, str))
                    or (industry or '').split('-')[-1].strip() != company.get('industry')):
                raise DataError('DATA_IDENTITY_MISMATCH', '沪深行业资料身份或分类冲突')
            state = classify_cn(template, industry, company['industry_policy'])
        eligibility.update(state=state, classification=template, source_ref=record['sha256'], source_field='companyType')
        fiscal.update(year_end='12-31', source_ref=record['sha256'], source_field='companyType', policy='verified_cn_calendar_report_contract')
    elif market == 'HK':
        if len(records) != 1 or records[0]['kind'] != 'hk_profile':
            raise DataError('HISTORY_IDENTITY_UNCONFIRMED', '缺少唯一港股公司资料')
        record = records[0]
        obj = parse_source_json(base64.b64decode(record['body_base64']))
        rows = obj.get('result', {}).get('data', [])
        if len(rows) != 1 or rows[0].get('SECUCODE') != code + '.HK' or rows[0].get('SECURITY_CODE') != code:
            raise DataError('DATA_IDENTITY_MISMATCH', '港股公司资料证券身份冲突')
        row = rows[0]
        label = row.get('BELONG_INDUSTRY')
        eligibility.update(state=classify_hk(label), classification=label, source_ref=record['sha256'], source_field='BELONG_INDUSTRY')
        fiscal.update(year_end=year_end(row.get('YEAR_SETTLE_DAY')), source_ref=record['sha256'], source_field='YEAR_SETTLE_DAY')
    else:
        if len(records) != 1 or records[0]['kind'] != 'sec_profile':
            raise DataError('HISTORY_IDENTITY_UNCONFIRMED', '缺少唯一SEC身份资料')
        record = records[0]
        row = parse_source_json(profile_body(record))
        if str(row.get('cik', '')).zfill(10) != company['source_company_id'] or code not in row.get('tickers', []):
            raise DataError('DATA_IDENTITY_MISMATCH', 'SEC身份资料CIK/交易代码冲突')
        sic = row.get('sic')
        eligibility.update(state=classify_us(sic), classification=sic, source_ref=record['sha256'], source_field='sic')
        fiscal.update(year_end=year_end(row.get('fiscalYearEnd')), source_ref=record['sha256'], source_field='fiscalYearEnd')
    return {'schema_version': 'history-metadata.1.0', 'policy_version': policy,
            'history_input_hash': envelope['input_hash'], 'observed_at': observed_at,
            'company': {k: company[k] for k in ('market', 'code', 'exchange', 'source_company_id')},
            'eligibility': eligibility, 'fiscal_profile': fiscal}


def validate_analysis(value: dict) -> dict:
    try:
        if set(value) - {'schema_version', 'history', 'metadata', 'metadata_hash', 'analysis_input_hash', 'raw_responses', 'request_count', 'cache'}:
            raise ValueError('unexpected analysis envelope keys')
        if value['schema_version'] != 'history-analysis-envelope.1.0':
            raise ValueError('unsupported analysis envelope')
        validate_envelope(value['history'])
        replay(value['history'])
        records = value['raw_responses']
        if not isinstance(records, list) or len(records) + len(value['history']['raw_responses']) > 32:
            raise ValueError('too many source responses')
        total = sum(r['bytes'] for r in value['history']['raw_responses'])
        for record in records:
            if record.get('kind') != 'sec_profile' and ('body_encoding' in record or 'decoded_sha256' in record):
                raise ValueError('unexpected metadata compression')
            raw = base64.b64decode(record['body_base64'], validate=True)
            total += len(raw)
            if len(raw) != record['bytes'] or __import__('hashlib').sha256(raw).hexdigest() != record['sha256']:
                raise ValueError('metadata raw response mismatch')
        if total > 12 * 1024 * 1024 or not 0 <= value['request_count'] <= 32:
            raise ValueError('source budget exceeded')
        metadata = value['metadata']
        expected = derive_metadata(value['history'], records, metadata['observed_at'])
        if metadata != expected or dt.datetime.fromisoformat(metadata['observed_at']).tzinfo is None or digest(metadata) != value['metadata_hash']:
            raise ValueError('metadata replay mismatch')
        identity = {'history_input_hash': value['history']['input_hash'], 'metadata_hash': value['metadata_hash'], 'policy_version': metadata['policy_version']}
        if value['analysis_input_hash'] != digest(identity) or len(json_bytes(value)) > 24 * 1024 * 1024:
            raise ValueError('analysis hash or size mismatch')
        return value
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        if isinstance(exc, DataError):
            raise
        raise DataError('HISTORY_ANALYSIS_INTEGRITY_FAILED', '分析身份/财年证据不能从原始响应核对') from exc


async def analysis_bundle(payload: dict, service: HistoryService | None = None) -> dict:
    service = service or default_service()
    args = service.validate_input(payload)
    started = time.monotonic()
    envelope = await service.run(payload)
    policy = metadata_policy(envelope['dataset']['company'])
    directory = service.directory / 'analysis' / policy / envelope['input_hash']
    if not args['refresh'] and directory.exists():
        for path in sorted(directory.glob('*.json'), reverse=True):
            if path.is_symlink() or path.stat().st_size > 24 * 1024 * 1024:
                raise DataError('CACHE_INTEGRITY_FAILED', '分析证据缓存类型/大小不合法')
            cached = validate_analysis(json.loads(path.read_bytes()))
            age = (service.clock() - dt.datetime.fromisoformat(cached['metadata']['observed_at'])).total_seconds()
            if args['version'] or 0 <= age < TTL_SECONDS:
                cached = copy.deepcopy(cached)
                cached['cache'] = {'state': 'explicit_version' if args['version'] else 'hit', 'requests_this_call': 0}
                return cached
    records, count = [], 0
    company = envelope['dataset']['company']
    if company['market'] != 'CN':
        remaining_seconds = max(1, int(120 - (time.monotonic() - started)))
        query = {'market': company['market'], 'code': company['code'], 'purpose': 'identity',
                 'max_requests': 32 - envelope['request_count'], 'max_raw_bytes': 12 * 1024 * 1024 - sum(r['bytes'] for r in envelope['raw_responses']),
                 'max_seconds': remaining_seconds}
        if company['market'] == 'US':
            from .history_provider import sec_user_agent
            query['cik'] = company['source_company_id']
            agent = sec_user_agent()
        else:
            agent = None
        acquired = await acquire(query, agent)
        records = [{**r, 'id': 'metadata.' + r['id']} for r in acquired['records']]
        count = acquired['request_count']
    metadata = derive_metadata(envelope, records, service.clock().isoformat())
    metadata_hash = digest(metadata)
    value = {'schema_version': 'history-analysis-envelope.1.0', 'history': envelope, 'metadata': metadata,
             'metadata_hash': metadata_hash, 'analysis_input_hash': digest({'history_input_hash': envelope['input_hash'], 'metadata_hash': metadata_hash, 'policy_version': metadata['policy_version']}),
             'raw_responses': records, 'request_count': envelope['request_count'] + count,
             'cache': {'state': 'network', 'requests_this_call': envelope['cache']['requests_this_call'] + count}}
    validate_analysis(value)
    stamp = service.clock().strftime('%Y%m%dT%H%M%S%fZ')
    service._save(directory, stamp + '-' + metadata_hash + '.json', value)
    return value
