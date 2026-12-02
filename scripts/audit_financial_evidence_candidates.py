"""Independent replay of candidate cards against frozen source bytes.

Does not import the candidate builder/validator. This checks provenance and
numerical replay, never grants human review or semantic-quality status.
"""
from __future__ import annotations

import argparse
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json
from pathlib import Path

from lxml import html

ROOT = Path(__file__).resolve().parents[1]


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def audit(candidate_path: Path) -> dict:
    corpus = json.loads((ROOT / 'docs/evaluation/financial-evidence-20261028/document-corpus.v1.json').read_text(encoding='utf-8'))
    bundle = json.loads(candidate_path.read_text(encoding='utf-8'))
    expected_ciks = {'0000320193', '0000789019'}
    expected_ids = {cik + '-Q' + str(number).zfill(2) for cik in expected_ciks for number in range(1, 11)}
    assert {q['question_id'] for q in bundle['items']} == expected_ids and len(bundle['items']) == 20
    documents = {d['accession']: d for d in corpus['items']}
    dom = {}
    alignments = {}
    records = []
    for card in bundle['items']:
        assert card['annotation_origin'] == 'agent_candidate' and card['human_review'] == 'pending'
        assert card['candidate_answer_zh'] and card['limitations'] and card['prohibited_inferences']
        periods = sorted(d['report_period'] for d in corpus['items'] if d['cik'] == card['cik'])
        assert sorted(card['periods']) == periods
        evidence_ids = {e['evidence_id'] for e in card['evidence']}
        assert len(evidence_ids) == len(card['evidence'])
        assert set(card['support_refs']).issubset(evidence_ids) and set(card['limiting_refs']).issubset(evidence_ids)
        assert card['required_evidence_sets'] and all(set(s).issubset(evidence_ids) for s in card['required_evidence_sets'])
        context_nodes_checked = 0
        for evidence in card['evidence']:
            source = documents[evidence['accession']]
            assert source['cik'] == card['cik'] and source['split'] == 'development'
            assert evidence['raw_sha256'] == source['raw_sha256'] and evidence['manifest_sha256'] == source['manifest_sha256']
            assert evidence['official_url'] == source['official_url']
            if source['accession'] not in dom:
                raw = (ROOT / source['raw_path']).read_bytes()
                assert sha(raw) == source['raw_sha256']
                assert sha((ROOT / source['manifest_path']).read_bytes()) == source['manifest_sha256']
                tree = html.fromstring(raw, parser=html.HTMLParser(encoding='utf-8', no_network=True))
                # Resolve by actual tree paths, independently of the builder's
                # special XPath namespace rewriting.
                dom[source['accession']] = {tree.getroottree().getpath(e): e for e in tree.iter() if isinstance(e.tag, str)}
            lookup = dom[source['accession']]
            node = lookup[evidence['dom_xpath']]
            text = ''.join(node.itertext())
            assert text == evidence['source_text_exact']
            assert sha(text.encode('utf-8')) == evidence['source_text_sha256']
            identity = sha((source['accession'] + '|' + evidence['dom_xpath'] + '|' + evidence['source_text_sha256']).encode('utf-8'))
            assert evidence['evidence_id'] == 'ev-' + identity
            context = evidence.get('table_context')
            if context:
                table = lookup[context['dom_xpath']]
                assert table.tag.lower() == 'table' and (table is node or table in node.iterancestors())
                for header in context.get('header_rows', []):
                    assert ''.join(lookup[header['dom_xpath']].itertext()) == header['source_text_exact']
                    context_nodes_checked += 1
                if context.get('unit_locator'):
                    assert ''.join(lookup[context['unit_locator']].itertext()) == context['unit_source_text_exact']
                    assert 'in millions' in context['unit_source_text_exact'].casefold()
                    context_nodes_checked += 1
            inline = evidence.get('inline_context')
            if inline:
                assert inline['context_ref'] == node.get('contextref') and inline['unit_ref'] == node.get('unitref')
                for key in ('context', 'unit'):
                    assert ''.join(lookup[inline[key + '_dom_xpath']].itertext()) == inline[key + '_source_text_exact']
                    context_nodes_checked += 1
                assert inline['period_end'] in evidence['periods']
        numeric_checks = 0
        number = int(card['question_id'].rsplit('Q', 1)[1])
        if number <= 3:
            ticker = card['ticker'].lower()
            if ticker not in alignments:
                path = ROOT / ('artifacts/validation/financial-evidence-parser-20261028-r5/' + ticker + '-alignment-v3.json')
                alignments[ticker] = json.loads(path.read_text(encoding='utf-8'))
            aligned = alignments[ticker]
            field = {1: 'revenue', 2: 'parent_net_profit', 3: 'operating_cash_flow'}[number]
            assert card['calculation'] == aligned['metrics'][field]
            rows = [r for r in aligned['filings'][-1]['results'] if r['field'] == field and r.get('period_end') in periods and r['status'] == 'aligned']
            for row in rows:
                displayed = str((Decimal(row['value_decimal']) / Decimal(100000000)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))
                assert displayed in card['candidate_answer_zh']
                assert row['period_start'] in card['candidate_answer_zh'] and row['period_end'] in card['candidate_answer_zh']
                numeric_checks += 1
        records.append({'question_id': card['question_id'], 'evidence_occurrences': len(card['evidence']), 'context_nodes_checked': context_nodes_checked, 'numeric_values_replayed': numeric_checks, 'passed': True})
    return {'kind': 'offline_independent_candidate_source_replay', 'candidate_path': str(candidate_path), 'candidate_sha256': sha(candidate_path.read_bytes()), 'questions': len(records), 'evidence_occurrences': sum(r['evidence_occurrences'] for r in records), 'items': records, 'passed': True, 'human_review': 'pending', 'semantic_accuracy_scored': False, 'model_calls': 0, 'network_requests': 0}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('candidates', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    result = audit(args.candidates)
    with args.output.open('x', encoding='utf-8') as file:
        json.dump(result, file, ensure_ascii=False, indent=2)
    print(json.dumps({k: result[k] for k in ('passed', 'questions', 'evidence_occurrences', 'human_review')}))


if __name__ == '__main__':
    main()
