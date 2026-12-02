"""Independent source replay of experimental alignment and existing YoY results."""
from __future__ import annotations

import argparse
import base64
from decimal import Decimal, ROUND_HALF_EVEN, localcontext
import hashlib
import json
from pathlib import Path

from lxml import html

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--alignment-directory', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--alignment-suffix', default='')
    args = parser.parse_args()
    source = ROOT / 'artifacts/validation/financial-evidence-development-20261028T073040Z'
    cases = [('AAPL', 'aapl-alignment.json', 'financial-evidence-existing-sdk-20261028T074722Z'), ('MSFT', 'msft-alignment.json', 'financial-evidence-existing-sdk-20261028T074859Z')]
    results = []
    for ticker, filename, sdk_folder in cases:
        filename = filename.replace('.json', args.alignment_suffix + '.json')
        aligned = json.loads((args.alignment_directory / filename).read_text(encoding='utf-8'))
        sdk = json.loads((ROOT / 'artifacts/validation' / sdk_folder / 'result.json').read_text(encoding='utf-8'))
        record = next(r for r in sdk['data']['records'] if r['kind'] == 'companyfacts')
        raw_facts = base64.b64decode(record['body_base64'], validate=True)
        assert hashlib.sha256(raw_facts).hexdigest() == record['sha256']
        facts = json.loads(raw_facts)
        rows_checked = 0
        inline_checked = 0
        for filing in aligned['filings']:
            accession = filing['manifest_accession']
            manifest = json.loads((source / ticker / (accession + '.json')).read_text(encoding='utf-8'))
            raw = (source / ticker / manifest['raw_file']).read_bytes()
            assert hashlib.sha256(raw).hexdigest() == manifest['raw_sha256']
            tree = html.fromstring(raw, parser=html.HTMLParser(encoding='utf-8', no_network=True))
            elements = {e.get('id'): e for e in tree.iter() if e.get('id')}
            for result in filing['results']:
                if result['status'] != 'aligned':
                    continue
                row = result['source_row']
                assert row in facts['facts']['us-gaap'][result['tag']]['units']['USD']
                assert row['accn'] == accession and row['filed'] <= manifest['filed_at']
                assert result['document_sha256'] == manifest['raw_sha256']
                assert row['start'] == result['period_start'] and row['end'] == result['period_end']
                assert Decimal(row['val']) == Decimal(result['value_decimal'])
                assert result['inline_matches']
                for match in result['inline_matches']:
                    element = elements[match['id']]
                    assert element.get('name') == 'us-gaap:' + result['tag']
                    assert element.get('contextref') == match['context_ref']
                    context = elements[match['context_ref']]
                    values = {str(e.tag).lower().split(':')[-1]: ''.join(e.itertext()).strip() for e in context.iter()}
                    assert values['identifier'].zfill(10) == manifest['cik']
                    assert values['startdate'] == row['start'] and values['enddate'] == row['end']
                    assert not any(key in values for key in ('segment', 'scenario', 'explicitmember', 'typedmember'))
                    unit = elements[element.get('unitref')]
                    measures = [''.join(e.itertext()).strip() for e in unit.iter() if str(e.tag).lower().split(':')[-1] == 'measure']
                    assert measures == ['iso4217:USD']
                    number = Decimal(''.join(element.itertext()).strip().replace(',', '')) * Decimal(10) ** int(element.get('scale', '0'))
                    if element.get('sign') == '-':
                        number = -number
                    assert number == Decimal(row['val'])
                    inline_checked += 1
                rows_checked += 1
        latest = aligned['filings'][-1]['results']
        for field, metric in aligned['metrics'].items():
            values = sorted((r for r in latest if r['field'] == field and r['status'] == 'aligned'), key=lambda r: r['period_end'])
            assert len(values) == 2
            previous, current = [Decimal(r['value_decimal']) for r in values]
            with localcontext() as ctx:
                ctx.prec = 220
                expected = ((current - previous) / previous).quantize(Decimal('0.000000000001'), rounding=ROUND_HALF_EVEN)
            assert Decimal(metric['value_decimal']) == expected
            assert Decimal(metric['absolute_change']) == current - previous
            assert metric['intervals'][0]['period_start'] == values[1]['period_start']
            assert metric['intervals'][1]['period_start'] == values[0]['period_start']
        results.append({'ticker': ticker, 'aligned_rows_checked': rows_checked, 'inline_occurrences_checked': inline_checked, 'existing_yoy_results_checked': len(aligned['metrics']), 'pass': True})
    output = {'kind': 'offline_independent_numeric_source_replay', 'items': results, 'passed': all(r['pass'] for r in results), 'model_calls': 0, 'network_requests': 0, 'human_semantic_review': 'pending', 'scope': 'three existing mapped financial fields only; not all financial definitions or all restatements'}
    with args.output.open('x', encoding='utf-8') as file:
        json.dump(output, file, ensure_ascii=False, indent=2)
    print(json.dumps(output))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
