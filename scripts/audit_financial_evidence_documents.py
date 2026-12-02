"""Independently verify downloaded metadata against SEC HTML DEI and raw hashes."""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path
import re

import jsonschema
from lxml import html

ROOT = Path(__file__).resolve().parents[1]


def explicit_html_date(value: str) -> str:
    """Normalize displayed English month/day/year, never infer a fiscal date."""
    months = {name: i for i, name in enumerate(('January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'), 1)}
    match = re.fullmatch(r'([A-Za-z]+)\s+(\d{1,2})\s*,\s*(\d{4})', value.strip())
    if not match or match[1] not in months:
        return dt.date.fromisoformat(value).isoformat()
    return dt.date(int(match[3]), months[match[1]], int(match[2])).isoformat()


def audit(folder: Path, expansion: bool = False) -> dict:
    schema = json.loads((ROOT / 'contracts/schemas/evidence-research-document-manifest.draft.schema.json').read_text(encoding='utf-8'))
    rows = []
    tickers = ('NVDA', 'AMZN', 'COST') if expansion else ('AAPL', 'MSFT')
    for ticker in tickers:
        for manifest_path in sorted((folder / ticker).glob('000*.json')):
            manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
            jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker()).validate(manifest)
            raw = (manifest_path.parent / manifest['raw_file']).read_bytes()
            index_raw = (manifest_path.parent / ('submissions-' + manifest['index_sha256'] + '.json')).read_bytes()
            index = json.loads(index_raw)
            recent = index['filings']['recent']
            positions = [i for i, accession in enumerate(recent['accessionNumber']) if accession == manifest['accession']]
            if len(positions) != 1:
                raise ValueError('ambiguous accession in raw submissions')
            i = positions[0]
            tree = html.fromstring(raw)
            fields = {}
            for element in tree.xpath('//*[@name]'):
                name = element.get('name', '')
                if name.lower().startswith('dei:'):
                    fields.setdefault(name.split(':', 1)[1], set()).add(' '.join(element.itertext()).strip())
            fields = {k: sorted(v) for k, v in fields.items()}
            normalized_periods = [explicit_html_date(v) for v in fields.get('DocumentPeriodEndDate', [])]
            cik_values = fields.get('EntityCentralIndexKey', [])
            checks = {
                'raw_hash': hashlib.sha256(raw).hexdigest() == manifest['raw_sha256'],
                'raw_bytes': len(raw) == manifest['bytes'],
                'index_hash': hashlib.sha256(index_raw).hexdigest() == manifest['index_sha256'],
                'index_company': str(index['cik']).zfill(10) == manifest['cik'],
                'index_period': recent['reportDate'][i] == manifest['report_period'],
                'index_form': recent['form'][i] == manifest['form'],
                'index_filed_at': recent['filingDate'][i] == manifest['filed_at'],
                'index_primary_document': manifest['official_url'].rsplit('/', 1)[1] == recent['primaryDocument'][i],
                'html_cik': bool(cik_values) and all(v.zfill(10) == manifest['cik'] for v in cik_values),
                'html_period': normalized_periods == [manifest['report_period']],
                'html_form': fields.get('DocumentType') == ['10-K'],
            }
            rows.append({'ticker': ticker, 'manifest': str(manifest_path.relative_to(ROOT)), 'accession': manifest['accession'], 'period': manifest['report_period'], 'bytes': len(raw), 'dei': fields, 'normalized_html_periods': normalized_periods, 'checks': checks, 'pass': all(checks.values())})
    return {'kind': 'offline_independent_document_identity_audit', 'documents': rows, 'passed': len(rows) == 2 * len(tickers) and all(r['pass'] for r in rows), 'model_calls': 0, 'network_requests': 0, 'structured_facts_alignment': 'not_verified', 'human_quality_review': 'pending'}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--input', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--expansion', action='store_true')
    args = parser.parse_args()
    result = audit(args.input.resolve(), args.expansion)
    with args.output.open('x', encoding='utf-8') as file:
        json.dump(result, file, ensure_ascii=False, indent=2)
    print(json.dumps({'passed': result['passed'], 'documents': len(result['documents']), 'output': str(args.output)}))
    return 0 if result['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
