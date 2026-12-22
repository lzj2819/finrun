"""Offline audit of version 2 CNInfo extracts against frozen input and PDF pages.

Usage: python -B scripts/check_disclosure_replay.py --queue-dir PATH --cache-dir PATH
Needs the filing worker dependencies plus pypdf. No requests or file writes.
"""
from __future__ import annotations

import argparse
import asyncio
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys

from pypdf import PdfReader

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'python'))
from finrun_data.cninfo_filing import HASH, MAX_ANALYSIS_BYTES, filing_json, frozen_filing, read_file
from finrun_data.disclosure_notes import TOPICS, inspect_filing
from finrun_data.sec_documents import MAX_DOCUMENT


def require(condition, name):
    if not condition:
        raise ValueError(name)


def compact(text):
    return ''.join(text.split())


async def verify_receipt(receipt, cache):
    key = receipt.name.split('.')[0]
    require(HASH.fullmatch(key) and receipt.name == key + '.disclosures-v2.json', 'invalid name')
    record = json.loads(read_file(receipt, 65536))
    checksum = record.pop('checksum')
    require(sha256(filing_json(record).rstrip()).hexdigest() == checksum, 'receipt checksum')
    require(record['analysis'] == key and HASH.fullmatch(record['pdf']), 'input identifiers')
    request = receipt.with_name(key + '.notes-v2.request')
    if not request.exists():
        request = receipt.with_name(key + '.notes.request')
    if not request.exists():
        # The independent investigation queue may also prepare an overlay.
        for candidate in receipt.parent.glob('*-*.request.json'):
            descriptor = json.loads(read_file(candidate, 4096))
            if descriptor.get('analysis_sha256') == key:
                request = candidate.with_name(candidate.name.removesuffix('.request.json') + '.analysis.json')
                break
    raw = read_file(request, MAX_ANALYSIS_BYTES)
    envelope = json.loads(raw)
    history = envelope['history']
    dataset = history['dataset']
    company = dataset['company']
    identity = {name: company[name] for name in ('market', 'code', 'exchange', 'source_company_id')}
    identity['company'] = company['name']
    require(envelope['metadata']['eligibility']['state'] == 'nonfinancial', 'eligibility')
    period = record['period']
    filing = await frozen_filing(raw, key, identity, period, history['input_hash'])
    fields = {row['period_end']:row['fields'] for row in dataset['periods']}
    prior = str(int(period[:4]) - 1) + period[4:]
    pdf = cache / (record['pdf'] + '.pdf')
    rebuilt = inspect_filing(pdf, record['pdf'], filing, fields[period], fields.get(prior, {}))
    require(dict(rebuilt, analysis=key) == record, 'offline re-extraction mismatch')

    # Use a different parser for the physical page index and continuous spans.
    data = read_file(pdf, MAX_DOCUMENT)
    require(sha256(data).hexdigest() == record['pdf'], 'pdf digest')
    reader = PdfReader(BytesIO(data))
    require(len(reader.pages) == record['total'], 'physical page count')
    pages = {}

    def check_page(number, span):
        require(number in record['read_pages'] and 0 < number <= len(reader.pages), 'unread page')
        if number not in pages:
            pages[number] = compact(reader.pages[number - 1].extract_text())
        require(compact(span) and pages[number].count(compact(span)) == 1, 'unverified or ambiguous span')

    entries = []
    for row in record['items']:
        check_page(row['page'], row['quote'])
        if row['topic'] != 'bridge':
            check_page(row['amount_page'], row['amount_quote'])
        entries.append(dict(topic=row['topic'], page=row['page'], amount_page=row.get('amount_page')))
    topics = [row['topic'] for row in record['items'] + record['gaps']]
    require(sorted(topics) == ['bridge', 'cash', 'profit', 'revenue'], 'incomplete coverage')
    for gap in record['gaps']:
        if gap.get('reason') == 'not_applicable':
            check_page(gap['page'], '主要会计数据、财务指标发生变动的情况、原因□适用√不适用')
        if gap.get('reason') == 'quarter_only':
            check_page(gap['page'], TOPICS[gap['topic']] + '_本报告期')
    return dict(code=record['code'], company=record['company'], period=period, pdf=record['pdf'],
                url=filing.official_url, total=record['total'], selected=len(record['pages']),
                readable=len(record['read_pages']), items=entries, gaps=record['gaps'])


async def audit(queue, cache):
    receipts = sorted(queue.glob('*.disclosures-v2.json'))
    require(receipts, 'no v2 receipts')
    reports = [await verify_receipt(p, cache) for p in receipts]
    return dict(reports=reports, count=len(reports), unique_pdfs=len({r['pdf'] for r in reports}),
                with_quotes=sum(bool(r['items']) for r in reports),
                quotes=sum(len(r['items']) for r in reports),
                amount_rows=sum(bool(i['amount_page']) for r in reports for i in r['items']))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--queue-dir', type=Path, required=True)
    parser.add_argument('--cache-dir', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(asyncio.run(audit(args.queue_dir, args.cache_dir)), ensure_ascii=False, indent=2))
