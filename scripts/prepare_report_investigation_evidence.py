"""Prepare a local FinRun evidence pack from an operator-verified official filing."""
from __future__ import annotations

import argparse
import asyncio
from datetime import date
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'python'))

from finrun_agent.investigation import InvestigationError, _safe
from finrun_agent.investigation_v1 import INPUT_SCHEMA
from finrun_agent.investigation_v1.cashflow import public_url
from finrun_agent.investigation_v1.effects import projection
from finrun_agent.model import canonical
from finrun_agent.research_v28 import PROMPT_VERSION, WORKFLOW_VERSION
from finrun_data.cninfo_filing import (MAX_ANALYSIS_BYTES, MAX_PREPARED_PAGES, FilingPreparationError,
                                     frozen_filing, parse_long_pdf, prepare_pdf, publish_once)
from finrun_data.filing_evidence_v1 import parse_pdf
from finrun_data.history_model import symbol
from finrun_data.sec_documents import MAX_DOCUMENT
from finrun_data.sec_evidence_v4 import parse_document
from finrun_tools.history import strict_json

MAX_PACK_BYTES = 15 << 20
HASH = re.compile(r'^[a-f0-9]{64}$')
AMOUNT = re.compile(r'^-?(?:0|[1-9][0-9]*)(?:[.][0-9]+)?$')
FIELDS = {'net_profit', 'operating_cash_flow'}
COMPARABILITY = ('currency', 'unit', 'scope', 'basis')
PUBLIC_HOST = re.compile(r'^(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?[.])+[a-z][a-z0-9-]*$', re.I)


def iso_date(value):
    if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
        raise ValueError('请输入 YYYY-MM-DD 格式的财报期。')
    return value


def read_file(path, maximum):
    if not path.is_file() or not 0 < path.stat().st_size <= maximum:
        raise ValueError(f'{path.name} 必须是 1 至 {maximum} 字节的本地常规文件。')
    with path.open('rb') as file:
        raw = file.read(maximum + 1)
    if not 0 < len(raw) <= maximum:
        raise ValueError(f'{path.name} 的文件大小超出限制。')
    return raw


def parent_context(report, filing_period):
    reading, metadata, company = (report[name] for name in ('reading', 'metadata', 'company'))
    source_mode = report['source_mode']
    snapshot_hash = report['input_hash']
    if (report.get('schema_version') != 'history-report.2.8' or report.get('formal_report') is not True
            or report.get('status') != 'published' or not report.get('published_at')
            or reading.get('schema_version') != 'research-reading.5.0'
            or metadata.get('workflow_version') != WORKFLOW_VERSION or metadata.get('prompt_version') not in ('research-nodes.3.2', PROMPT_VERSION)
            or source_mode not in ('online', 'sample')
            or not isinstance(snapshot_hash, str) or not HASH.fullmatch(snapshot_hash)
            or reading.get('snapshot_hash') != snapshot_hash):
        raise ValueError('请提供符合当前版本的正式 reading5 报告 JSON。')
    identity = {key: company[key] for key in ('market', 'code', 'exchange', 'source_company_id')}
    identity['company'] = company['name']
    market, code = identity['market'], identity['code']
    if (symbol(market, code) != code or not identity['company'] or not identity['source_company_id']
            or market == 'CN' and (not re.fullmatch(r'[0-9]{6}', code) or identity['exchange'] not in ('SH', 'SZ'))):
        raise ValueError('报告未包含标准证券代码和完整公司身份。')
    rules = [item for item in report['rules'] if item.get('rule_id') == 'R-03']
    if len(rules) != 1 or rules[0].get('state') != 'triggered':
        raise ValueError('正式报告没有已触发的 R-03。')
    rule = rules[0]
    period = iso_date(rule['period_end'])
    if period != reading.get('latest_period_end') or period != iso_date(filing_period):
        raise ValueError('公告报告期须与正式研究的 R-03 触发期一致。')
    return identity, source_mode, snapshot_hash, period, rule_facts(report['field_evidence'], rule, period)


def rule_facts(evidence, rule, period):
    def invalid():
        raise ValueError('R-03 缺少两项可核对、同期同口径且满足触发条件的财务事实。')

    refs = rule.get('dependencies', [])
    if len(refs) != len(FIELDS):
        invalid()
    facts = {}
    for ref in refs:
        fact = evidence.get(ref, {})
        field, amount, source = fact.get('field'), fact.get('value_decimal'), fact.get('source_ref')
        if (field not in FIELDS or field in facts or fact.get('evidence_id') != ref
                or fact.get('period_end') != period or fact.get('state') != 'available'
                or not isinstance(source, str) or not HASH.fullmatch(source)
                or not isinstance(amount, str) or not AMOUNT.fullmatch(amount)
                or iso_date(fact.get('period_start')) > period):
            invalid()
        facts[field] = fact
    net_profit, cashflow = facts['net_profit'], facts['operating_cash_flow']
    if Decimal(net_profit['value_decimal']) <= 0 or Decimal(cashflow['value_decimal']) >= 0:
        invalid()
    if any(not net_profit.get(key) or net_profit[key] != cashflow.get(key)
           for key in (*COMPARABILITY, 'period_start')):
        invalid()
    domain = {row.get('field'): row for row in rule.get('domain', [])}
    if set(domain) != FIELDS or any(facts[field][key] != domain[field].get(key) for field in FIELDS for key in COMPARABILITY):
        invalid()
    return facts


def prepare(args):
    if not args.output_dir.is_dir():
        raise ValueError('输出目录须事先存在。')
    official = public_url({'official_url': args.official_url})
    if official is None:
        raise ValueError('请输入已核对的公开 HTTPS 公告地址。')
    host = urlsplit(official).hostname
    if not PUBLIC_HOST.fullmatch(host) or host.endswith(('.local', '.localhost', '.internal')):
        raise ValueError('请输入已核对的公开 HTTPS 公告地址。')
    report = strict_json(read_file(args.report, MAX_PACK_BYTES))
    identity, mode, snapshot_hash, period, facts = parent_context(report, args.filing_period)
    source = {'official_url': official, 'provenance': mode}
    if args.pdf:
        if args.page_start is None or args.page_end is None:
            raise ValueError('PDF 需要 --page-start 和 --page-end。')
        raw = read_file(args.pdf, MAX_DOCUMENT)
        document, manifest = parse_pdf(
            args.pdf, sha256(raw).hexdigest(), identity['company'], period,
            source, args.page_start, args.page_end, ocr=args.ocr,
        )
        manifest['sections'][0]['heading'] = '财报原文选页'
    else:
        if any(flag is not None for flag in (args.page_start, args.page_end)) or args.ocr:
            raise ValueError('页码和 OCR 只适用于 PDF。')
        if identity['market'] != 'US' or host not in ('sec.gov', 'www.sec.gov'):
            raise ValueError('SEC HTML 需要美股报告和 SEC 官方公告地址。')
        raw = read_file(args.sec_html, MAX_DOCUMENT)
        document = parse_document(raw, sha256(raw).hexdigest())
        manifest = {'document_sha256': document['document_sha256'], 'company': identity['company'],
                    'report_period': period, 'parser_version': document['parser_version'],
                    'retrieval_profile': 'sec', 'source': source,
                    'sections': [{'locator': row['locator'], 'heading': row['heading']}
                                 for row in document['sections'] if len(row['locator']) <= 120]}
        if not manifest['sections']:
            raise ValueError('SEC HTML 缺少可定位的公告章节。')
    return write_evidence_pack(args.output_dir, identity, mode, snapshot_hash, period, facts, document,
                               manifest, {'kind': 'official_filing', 'url': official}), mode


def write_evidence_pack(output_dir, identity, mode, snapshot_hash, period, facts, document, manifest,
                        source_record, *, allow_match=False):
    manifest.update({key: identity[key] for key in ('market', 'code', 'source_company_id')})
    snapshot = {'schema_version': 'history-analysis.1.0', 'company': {**identity, 'name': identity['company']},
                'periods': [{'period_end': period, 'metrics': facts}], 'display_periods': [period]}
    value = _safe({'schema_version': INPUT_SCHEMA, 'snapshot': snapshot,
                   'documents': [document], 'manifests': [manifest], 'identity': identity,
                   'provenance': {'source_mode': mode, 'source_registry': [source_record]}})
    projection(value)
    encoded = canonical(value) + b'\n'
    if len(encoded) > MAX_PACK_BYTES:
        raise ValueError('解析后的证据包超过 15 MiB，请缩小原文覆盖范围。')
    output = output_dir / f"{identity['market']}-{identity['code']}-{period}-{snapshot_hash}.json"
    if allow_match:
        publish_once(output, encoded)
    else:
        with output.open('xb') as file:
            file.write(encoded)
    return output


async def prepare_cninfo(report, raw_analysis, analysis_hash, output_dir, cache_dir, *,
                         client=None, local_pdf=None, expected_pdf_hash=None):
    """Shared worker and operator path for the parent report's exact CNInfo filing."""
    if not output_dir.is_dir() or not cache_dir.is_dir():
        raise FilingPreparationError('filing_storage_unavailable')
    try:
        reading = report['reading']
        identity, mode, snapshot_hash, period, facts = parent_context(report, reading['latest_period_end'])
        history_input_hash = report['history_input_hash']
        if mode != 'online' or identity['market'] != 'CN' or not HASH.fullmatch(history_input_hash):
            raise ValueError()
    except (KeyError, TypeError, AttributeError, ValueError) as exc:
        raise FilingPreparationError('filing_parent_incompatible') from exc
    filing = await frozen_filing(raw_analysis, analysis_hash, identity, period, history_input_hash)
    path, document_hash, total_pages, acquisition, source_requests = await prepare_pdf(
        filing, cache_dir, client=client, local_pdf=local_pdf, expected_pdf_hash=expected_pdf_hash)
    source = {'official_url': filing.official_url, 'provenance': mode, 'provider': 'cninfo',
              'announcement_id': filing.announcement_id, 'announcement_url': filing.source_url,
              'disclosed_at': filing.disclosed_at, 'report_period': filing.report_period,
              'document_sha256': document_hash, 'is_revision': False, 'acquisition': acquisition}
    try:
        if total_pages <= MAX_PREPARED_PAGES:
            document, manifest = parse_pdf(path, document_hash, identity['company'], period, source, 1, total_pages)
        else:
            document, manifest = parse_long_pdf(path, document_hash, identity['company'], period, source)
        manifest['sections'][0]['heading'] = '财报原文选页'
        output = write_evidence_pack(output_dir, identity, mode, snapshot_hash, period, facts, document,
                                     manifest, {'kind': 'official_filing', 'url': filing.official_url, **source},
                                     allow_match=True)
    except FilingPreparationError as exc:
        raise FilingPreparationError(exc.reason, source_attempts=source_requests) from exc
    except (OSError, ValueError, RuntimeError, InvestigationError, ImportError) as exc:
        raise FilingPreparationError('filing_evidence_incompatible', source_attempts=source_requests) from exc
    return {'output': str(output), 'source_mode': mode, 'announcement_id': filing.announcement_id,
            'document_sha256': document_hash, 'network_requests': source_requests,
            'total_pdf_pages': total_pages}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report', required=True, type=Path)
    filing = parser.add_mutually_exclusive_group(required=True)
    filing.add_argument('--pdf', type=Path)
    filing.add_argument('--sec-html', type=Path)
    filing.add_argument('--cninfo-envelope', type=Path, help='exact frozen CN history analysis envelope')
    parser.add_argument('--official-url')
    parser.add_argument('--filing-period')
    parser.add_argument('--cninfo-envelope-sha256')
    parser.add_argument('--cninfo-cache-dir', type=Path)
    parser.add_argument('--cninfo-local-pdf', type=Path)
    parser.add_argument('--cninfo-local-pdf-sha256')
    parser.add_argument('--page-start', type=int)
    parser.add_argument('--page-end', type=int)
    parser.add_argument('--ocr', action='store_true')
    parser.add_argument('--output-dir', required=True, type=Path)
    args = parser.parse_args()
    if args.cninfo_envelope:
        if (not args.cninfo_envelope_sha256 or not args.cninfo_cache_dir or args.official_url or args.filing_period
                or args.page_start is not None or args.page_end is not None or args.ocr):
            parser.error('巨潮冻结公告模式须提供分析信封 SHA-256 和缓存目录。公告地址、报告期和选页范围由程序确定。')
        try:
            result = asyncio.run(prepare_cninfo(strict_json(read_file(args.report, MAX_PACK_BYTES)),
                                                read_file(args.cninfo_envelope, MAX_ANALYSIS_BYTES),
                                                args.cninfo_envelope_sha256, args.output_dir, args.cninfo_cache_dir,
                                                local_pdf=args.cninfo_local_pdf,
                                                expected_pdf_hash=args.cninfo_local_pdf_sha256))
        except (FilingPreparationError, OSError, ValueError) as exc:
            parser.error(str(exc))
        print(json.dumps({**result, 'external_model_calls': 0}, ensure_ascii=False))
        return
    if (not args.official_url or not args.filing_period or args.cninfo_envelope_sha256 or args.cninfo_cache_dir
            or args.cninfo_local_pdf or args.cninfo_local_pdf_sha256):
        parser.error('人工准备须提供公告地址和报告期。巨潮冻结参数用于 --cninfo-envelope。')
    try:
        output, mode = prepare(args)
    except FileExistsError as exc:
        parser.error(f'证据包已存在，保留原件：{Path(exc.filename).name}')
    except (ValueError, AttributeError, KeyError, TypeError, OSError, ImportError, RuntimeError, InvestigationError) as exc:
        parser.error(str(exc))
    print(json.dumps({'output': str(output), 'source_mode': mode, 'external_model_calls': 0}, ensure_ascii=False))


if __name__ == '__main__':
    main()
