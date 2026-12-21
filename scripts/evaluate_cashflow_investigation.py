"""Replay fixed cash-flow investigation effects against synthetic, pre-labelled cases."""
from __future__ import annotations

from hashlib import sha256
from html import escape
import json
from pathlib import Path
import sys

import jsonschema

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'python'))

from finrun_agent.investigation import InvestigationError, _safe
from finrun_agent.investigation_v1 import EFFECT_SCHEMA, INPUT_SCHEMA, PROMPT_VERSION, WORKFLOW_VERSION
from finrun_agent.investigation_v1.cashflow import QUESTION_ID, QUESTION_TEXT, source_candidates
from finrun_agent.investigation_v1.effects import execute
from finrun_agent.model import canonical
from finrun_agent.research_validation import document_hash
from finrun_data.filing_evidence_v1 import document_from_pages
from finrun_data.sec_evidence_v4 import parse_document


FIXTURE = ROOT / 'contracts/fixtures/investigation-cashflow-cases.json'
REPORT_SCHEMA = ROOT / 'contracts/schemas/investigation-cashflow-report.schema.json'


def check(condition, description):
    if not condition:
        raise ValueError(description)


def make_document(case, period, source):
    if case['format'] == 'sec-html':
        paragraphs = ''.join(f'<p>{escape(row["text"])}</p>' for row in case['passages'])
        raw = f'<html><body><h1>Item 7 Management Discussion</h1>{paragraphs}</body></html>'.encode()
        document = parse_document(raw, sha256(raw).hexdigest())
        return document, {
            'document_sha256': document['document_sha256'], 'company': case['company'],
            'report_period': period, 'parser_version': document['parser_version'],
            'source': source, 'sections': document['sections'],
        }

    pages = []
    for passage in case['passages']:
        segment = {'text': passage['text']}
        if 'confidence' in passage:
            segment['confidence'] = passage['confidence']
        pages.append({'page': passage['page'], 'segments': [segment],
                      'extraction': 'ocr' if 'confidence' in passage else 'native'})
    document_id = sha256(canonical(case['passages'])).hexdigest()
    coverage = {'page_start': pages[0]['page'], 'page_end': pages[-1]['page']}
    return document_from_pages(pages, document_id, case['company'], period, source, coverage)


def make_input(case, fixture):
    report_period = fixture['report_period']
    comparison_period = fixture['comparison_period']
    identity = {'market': case['market'], 'code': case['code'], 'company': case['company'],
                'exchange': 'TEST', 'source_company_id': 'synthetic-' + case['market'].lower()}
    source = {'provenance': 'sample', 'official_url': f'https://example.invalid/{case["id"]}'}
    document, manifest = make_document(case, fixture[case.get('document_period', 'report_period')], source)
    manifest.update({key: identity[key] for key in ('market', 'code', 'source_company_id')})

    def metric(field, amount, period):
        return {'evidence_id': f'{period}:{field}', 'field': field, 'period_end': period,
                'value_decimal': amount, 'state': 'available', 'reason': None,
                'source_ref': 'synthetic', 'source_field': field, 'source_label': '合成财务底座',
                'currency': {'CN': 'CNY', 'HK': 'HKD', 'US': 'USD'}[case['market']],
                'unit': 'native_currency_unit', 'period_start': period[:4] + '-01-01',
                'basis': 'ytd', 'scope': 'consolidated'}

    snapshot = {
        'company': {'name': identity['company'],
                    **{key: identity[key] for key in ('market', 'code', 'exchange', 'source_company_id')}},
        'periods': [
            {'period_end': period, 'metrics': {
                'operating_cash_flow': metric('operating_cash_flow', cashflow, period),
                'net_profit': metric('net_profit', profit, period),
            }} for period, cashflow, profit in ((report_period, '-5', '10'), (comparison_period, '4', '7'))
        ],
    }
    return _safe({
        'schema_version': INPUT_SCHEMA, 'snapshot': snapshot, 'documents': [document], 'manifests': [manifest],
        'identity': identity, 'provenance': {'source_mode': fixture['source_mode']},
        'report_anchor': {
            'parent_run_id': 'h_' + 'a' * 32,
            'parent_report_hash': document_hash({'case': case['id'], 'kind': 'report'}),
            'parent_snapshot_hash': document_hash(snapshot),
            'question_id': QUESTION_ID, 'report_period': report_period,
        },
    })


def run_case(case, fixture, schema):
    value = make_input(case, fixture)
    input_hash = document_hash(value)

    def effect(name, data):
        return execute(name, {
            'schema_version': EFFECT_SCHEMA, 'tool_name': name, 'call_id': f'controlled.{name}',
            'input_hash': input_hash, 'analysis_input': value, 'report_input': data,
        })['result']

    try:
        projection = effect('investigation_validate_input', {})
    except InvestigationError as exc:
        if case['expected_status'] != 'input_rejected':
            raise
        check('PERIOD' in exc.code, f'{case["id"]}: expected a period mismatch, got {exc.code}')
        return {'id': case['id'], 'market': case['market'], 'status': 'input_rejected',
                'rejection': exc.code, 'scripted_responses': 0}
    check(case['expected_status'] != 'input_rejected', f'{case["id"]}: accepted a comparison-only input')

    script_steps = []
    node_refs = {}

    def accept(role, body, **data):
        step = f'i_{role}_1'
        provenance = {'node': role, 'model_step': step, 'model_ref': document_hash(body)}
        response = {'model': 'scripted', 'finish_reason': 'stop', 'usage': None,
                    'message': {'role': 'assistant', 'content': canonical(body).decode()}}
        result = effect('investigation_validate_node', {
            **data, 'node': role, 'response': response, 'provenance': provenance,
        })
        node_refs[role] = document_hash(result)
        script_steps.append({'step': step, 'request_hash': document_hash({'step': step, 'data': data}),
                             'response_hash': document_hash(response)})
        return result['document']

    manifest = projection['manifests'][0]
    plan = accept('planner', {
        'schema_version': 'investigation-plan.1', 'input_hash': input_hash,
        'evidence_hash': projection['evidence_hash'], 'questions': [{
            'question_id': QUESTION_ID, 'text': QUESTION_TEXT,
            'metric_refs': [ref for ref in projection['metric_refs'] if ref.startswith(fixture['report_period'] + ':')],
            'document_sha256': manifest['document_sha256'], 'section': manifest['sections'][0]['locator'],
            'query': case['query'], 'stop_condition': 'answer_only_from_read_evidence',
        }],
    })
    retrieval = effect('investigation_retrieve', {'plan': plan})
    evidence = retrieval['evidence']
    check(any(case['expected_counter_text'] in row['source_text'] for row in evidence),
          f'{case["id"]}: counterevidence did not reach the read set')
    excluded = manifest.get('coverage', {}).get('excluded_low_confidence_blocks', 0)
    check(excluded == case['expected_ocr_excluded'], f'{case["id"]}: OCR exclusion count changed')
    if 'excluded_text' in case:
        check(all(case['excluded_text'] not in row['source_text'] for row in evidence),
              f'{case["id"]}: low-confidence OCR reached the read set')

    options = source_candidates(evidence)
    drafts = []
    for draft in case['drafts']:
        matches = [row['ref'] for row in evidence if draft['match'] in row['source_text']]
        check(len(matches) == 1, f'{case["id"]}: expected one source for {draft["aspect"]}')
        proof = next((item for item in options.values()
                      if item['ref'] == matches[0] and item['aspect'] == draft['aspect']
                      and draft['match'] in item['quote']), None)
        if 'expected_bridge' in draft:
            check(proof is not None, f'{case["id"]}: missing source span for {draft["aspect"]}')
        selection = {key: proof[key] for key in ('span_id', 'basis', 'scope', 'direction', 'bridge')} if proof else None
        drafts.append({'question_id': QUESTION_ID, 'answered_aspect': draft['aspect'],
                       'claim_type': 'company_explanation', 'statement': proof['quote'] if proof else draft['statement'],
                       'evidence_refs': matches, 'limitations': [], 'hypothesis': None, 'source_selection': selection})
    analyst = accept('analyst', {
        'schema_version': 'investigation-analysis.3', 'input_hash': input_hash,
        'action': 'final', 'claims': drafts, 'search': None,
    }, plan=plan, retrieval=retrieval, correction_state='initial')
    decisions = accept('reviewer', {
        'schema_version': 'investigation-review.1', 'claims_hash': document_hash(analyst['claims']),
        'decisions': [
            {'claim_id': claim['claim_id'], 'decision': draft['decision'],
             'reason_code': ('evidence_supported' if draft['decision'] == 'accept'
                             else 'unsupported_or_incomplete')}
            for claim, draft in zip(analyst['claims'], case['drafts'])
        ],
    }, claims=analyst['claims'], retrieval=retrieval)['decisions']

    result = effect('investigation_validate_candidate', {
        'plan': plan, 'claims': analyst['claims'], 'decisions': decisions, 'retrieval': retrieval,
        'metadata': {
            'run_id': 'h_' + 'b' * 32, 'input_hash': input_hash, 'workflow_version': WORKFLOW_VERSION,
            'prompt_version': PROMPT_VERSION, 'model_mode': 'mock', 'model': 'scripted',
            'model_calls': len(script_steps), 'model_steps': script_steps, 'node_refs': node_refs,
            'retrieval_refs': {'i_retrieval_1': document_hash(retrieval)},
        },
        'revision_budget_exhausted': False,
    })
    report = result['report']
    jsonschema.validate(report, schema)
    check(report['report_anchor'] == value['report_anchor'], f'{case["id"]}: report anchor changed')
    check(report['questions'][0]['status'] == case['expected_status'], f'{case["id"]}: wrong answer status')
    scope, = report['source_scope']
    check(scope['report_period'] == fixture['report_period'] and scope['excluded_low_confidence_blocks'] == excluded
          and scope['sections'][0]['locator'] == manifest['sections'][0]['locator'],
          f'{case["id"]}: source coverage changed')
    check(report['cashflow_facts']['operating_cash_flow']['value_decimal'] == '-5' and
          report['cashflow_facts']['net_profit']['value_decimal'] == '10', f'{case["id"]}: parent facts changed')
    supported = {draft['aspect']: draft for draft in case['drafts'] if 'expected_bridge' in draft}
    check({claim['answered_aspect'] for claim in report['claims']} == set(supported),
          f'{case["id"]}: publishable aspects changed')
    if 'expected_program_rejection' in case:
        check([row['reason'] for row in report['program_rejections']] == [case['expected_program_rejection']],
              f'{case["id"]}: program did not reject the reviewed overreach')
    claim_refs = {ref for claim in report['claims'] for ref in claim['evidence_refs']}
    check(set(report['evidence_index']) == claim_refs <= set(retrieval['read_refs']),
          f'{case["id"]}: evidence index contains unapproved or unread content')
    for claim in report['claims']:
        expected = supported[claim['answered_aspect']]
        binding = claim['source_binding']
        check(binding['bridge'] == expected['expected_bridge'] and expected['match'] in binding['quote'],
              f'{case["id"]}: wrong attributed source span or bridge kind')
        for ref in claim['evidence_refs']:
            quote = report['evidence_index'][ref]
            check(ref == binding['ref'] and quote['source_text'][binding['start']:binding['end']] == binding['quote'] and
                  quote['report_period'] == fixture['report_period'], f'{case["id"]}: report quote drifted')
            location = ref.split(':', 1)[1]
            check(quote['locator'] == location and quote['document_title'],
                  f'{case["id"]}: report lost the source document or original location')
            if case['format'] == 'pdf-layout':
                check(type(quote['page_number']) is int, f'{case["id"]}: missing PDF page')
            else:
                check(location.startswith('/html[') and location.endswith('/p[1]') and quote['section_path'],
                      f'{case["id"]}: report lost its HTML paragraph locator')
            check(quote['source_text'] in result['markdown'], f'{case["id"]}: quote missing from Markdown')
    unsigned = {key: item for key, item in report.items() if key != 'content_hash'}
    check(document_hash(unsigned) == report['content_hash'], f'{case["id"]}: report hash mismatch')
    return {'id': case['id'], 'market': case['market'], 'status': report['questions'][0]['status'],
            'accepted_claims': len(report['claims']), 'evidence_read': len(evidence),
            'low_confidence_ocr_excluded': excluded, 'scripted_responses': len(script_steps)}


def evaluate():
    fixture = json.loads(FIXTURE.read_text(encoding='utf-8'))
    schema = json.loads(REPORT_SCHEMA.read_text(encoding='utf-8'))
    cases = [run_case(case, fixture, schema) for case in fixture['cases']]
    return {'source_mode': 'sample', 'external_model_calls': 0, 'network_requests': 0,
            'evaluation': 'scripted_fixed_effects', 'cases': cases}


if __name__ == '__main__':
    print(json.dumps(evaluate(), ensure_ascii=True, indent=2))
