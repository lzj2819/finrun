"""Report-bound cash-flow output, scoped readings, and legacy-compatible contracts."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import unittest

from test_investigation_v1 import Port, fixture, run_once

from finrun_agent.investigation import InvestigationError, _safe
from finrun_agent.investigation_v1 import cashflow
from finrun_agent.investigation_v1.__main__ import MockModel
from finrun_agent.investigation_v1.effects import accept_node, candidate, projection, retrieval
from finrun_agent.investigation_v1.prompts import build_request
from finrun_agent.model import AgentError, MAX_MODEL_REQUEST_BYTES, canonical
from finrun_agent.research_validation import document_hash
from finrun_data.filing_evidence_v1 import document_from_pages
from finrun_data.sec_evidence_v4 import parse_document

ROOT = Path(__file__).resolve().parents[2]
PERIOD = '2026-06-30'
SENTENCE = ('Management explained consolidated operating cash flow declined for the six months ended June '
            'because deposits rose, compared with the prior year.')
HK_SENTENCE = '公司上半年累計合併報表披露，供應商付款增加令本期經營現金流同比下降。'


def anchored_fixture(market='US'):
    value = fixture()
    identity = value['identity']
    identity['market'] = market
    identity['code'] = {'CN': '600001.SH', 'HK': '00042', 'US': 'SYNTH'}[market]
    value['snapshot']['company'].update(market=market, code=identity['code'])
    manifest = value['manifests'][0]
    source = manifest['source']
    if market == 'US':
        raw = f'<html><body><h1>Item 7 Discussion</h1><p>{SENTENCE}</p></body></html>'.encode()
        document = parse_document(raw, hashlib.sha256(raw).hexdigest())
    else:
        sentence = HK_SENTENCE if market == 'HK' else SENTENCE + ' 公司披露经营活动现金流量下降。'
        document, manifest = document_from_pages(
            [{'page': 7, 'text': sentence, 'extraction': 'native'}],
            'a' * 64, identity['company'], PERIOD, source, {})
    manifest.update(market=market, code=identity['code'], source_company_id=identity['source_company_id'],
                    document_sha256=document['document_sha256'])
    value['documents'], value['manifests'] = [document], [manifest]
    value['report_anchor'] = {'parent_run_id': 'h_' + '1' * 32, 'parent_report_hash': '2' * 64,
                              'parent_snapshot_hash': '3' * 64, 'question_id': cashflow.QUESTION_ID,
                              'report_period': PERIOD}
    value['snapshot']['periods'][0]['metrics'] = {
        name: {'evidence_id': 'test:' + name, 'period_start': '2026-01-01', 'period_end': PERIOD,
               'value_decimal': value_decimal, 'currency': 'CNY', 'unit': 'native_currency_unit',
               'state': 'available', 'reason': None}
        for name, value_decimal in [('net_profit', '16.25'), ('operating_cash_flow', '-14.5')]
    }
    return _safe(value)


def plan_for(value):
    checked = projection(value)
    manifest = checked['manifests'][0]
    return {'schema_version': 'investigation-plan.1', 'input_hash': checked['input_hash'],
            'evidence_hash': checked['evidence_hash'], 'questions': [
                {'question_id': cashflow.QUESTION_ID, 'text': cashflow.QUESTION_TEXT,
                 'metric_refs': checked['metric_refs'], 'document_sha256': manifest['document_sha256'],
                 'section': manifest['sections'][0]['locator'], 'query': 'operating cash flow',
                 'stop_condition': 'answer_only_from_read_evidence'}]}


def analyst_accept(value, plan, current, refs, aspect='cashflow_change', claim_type='company_explanation', **override):
    options = cashflow.source_candidates(current['evidence'], cashflow.cashflow_comparison(value))
    proof = next((item for item in options.values() if item['ref'] in refs and item['aspect'] == aspect), None)
    selection = {key: proof[key] for key in ('span_id', 'basis', 'scope', 'direction', 'bridge')} if proof else None
    output = {'schema_version': 'investigation-analysis.3', 'input_hash': document_hash(value),
              'action': 'final', 'claims': [{'question_id': cashflow.QUESTION_ID,
                  'claim_type': claim_type, 'statement': proof['quote'] if proof else '公司披露了经营活动现金流的变化。',
                  'evidence_refs': refs, 'limitations': [], 'hypothesis': None,
                  'answered_aspect': aspect, 'source_selection': selection} | override], 'search': None}
    response = {'model': 'controlled', 'finish_reason': 'stop', 'usage': None,
                'message': {'role': 'assistant', 'content': canonical(output).decode()}}
    data = {'node': 'analyst', 'response': response, 'plan': plan, 'retrieval': current, 'provenance': {}}
    return accept_node(value, data)['document']['claims']


def publish(value, plan, reads, claims):
    return candidate(value, {
        'plan': plan, 'claims': claims, 'retrieval': reads,
        'decisions': [{'claim_id': claim['claim_id'], 'decision': 'accept'} for claim in claims],
        'metadata': {'workflow_version': 'finrun-investigation-agent.1.0', 'prompt_version': 'investigation-nodes.1.0',
                     'model_mode': 'live', 'input_hash': document_hash(value), 'model_calls': 3,
                     'model_steps': [{'step': node, 'request_hash': '1' * 64, 'response_hash': '2' * 64}
                                     for node in ('planner', 'analyst', 'reviewer')],
                     'node_refs': {}, 'retrieval_refs': {}},
    })


class CashflowRevisionModel(MockModel):
    def __init__(self, *, revise_all=False, change=False):
        super().__init__('controlled')
        self.revise_all = revise_all
        self.change = change
        self.reviews = 0

    async def complete(self, request):
        response = await super().complete(request)
        data = json.loads(request['messages'][1]['content'].split('INPUT_DATA\n', 1)[1].split('\nOUTPUT_SCHEMA\n', 1)[0])
        if data['node'] not in ('analyst', 'reviewer'):
            return response
        output = json.loads(response['message']['content'])
        if data['node'] == 'analyst' and data.get('bound_question'):
            output['claims'].append(output['claims'][0] | {
                'answered_aspect': 'profit_divergence',
                'statement': ('公司披露现金流与利润存在同期差异。'
                              if self.change and data.get('correction_state') == 'revision'
                              else '公司披露变化可以解释整体现金流与利润差异。'),
            })
        elif data['node'] == 'reviewer':
            self.reviews += 1
            decisions = output['decisions']
            if self.reviews == 1:
                targets = decisions if self.revise_all or not data.get('bound_question') else decisions[1:]
                for row in targets:
                    row.update(decision='revise', reason_code='unsupported_or_incomplete')
            else:
                decisions[1].update(decision='reject', reason_code='unsupported_or_incomplete')
        response['message']['content'] = canonical(output).decode()
        return response


class CashflowWorkflowTests(unittest.IsolatedAsyncioTestCase):
    async def test_mock_run_publishes_period_money_and_source_quotes_across_profiles(self):
        for market in ('CN', 'HK', 'US'):
            with self.subTest(market=market):
                port = Port(anchored_fixture(market))
                state = await run_once(port)
                self.assertEqual(state['phase'], 'done')
                report = port.report
                self.assertEqual(report['schema_version'], 'investigation-report.2')
                self.assertEqual(report['reading']['schema_version'], 'investigation-reading.2.0')
                self.assertEqual(report['report_anchor'], port.value['report_anchor'])
                self.assertEqual(report['questions'][0]['status'], 'partially_answered')
                self.assertEqual(report['questions'][0]['coverage'], {'cashflow_change': True, 'profit_divergence': False})
                self.assertEqual(report['cashflow_facts']['net_profit']['value_decimal'], '16.25')
                ref = report['claims'][0]['evidence_refs'][0]
                self.assertEqual(set(report['evidence_index']), {ref})
                card = report['evidence_index'][ref]
                self.assertEqual(card['report_period'], PERIOD)
                self.assertIn(HK_SENTENCE if market == 'HK' else SENTENCE, card['source_text'])
                self.assertEqual(card['page_number'], None if market == 'US' else 7)
                self.assertEqual(card['official_url'], 'https://example.invalid/filing')
                self.assertEqual(card['locator'], ref.split(':', 1)[1])
                self.assertEqual(report['source_scope'][0]['document_title'], card['document_title'])
                self.assertEqual(report['source_scope'][0]['report_period'], PERIOD)
                self.assertTrue(report['source_scope'][0]['sections'])
                unsigned = {key: item for key, item in report.items() if key != 'content_hash'}
                self.assertEqual(document_hash(unsigned), report['content_hash'])

    async def test_unchanged_revision_preserves_reviewed_claims_without_another_send(self):
        for revise_all in (False, True):
            with self.subTest(revise_all=revise_all):
                port = Port(anchored_fixture())
                state = await run_once(port, CashflowRevisionModel(revise_all=revise_all))
                self.assertEqual(state['phase'], 'done')
                self.assertTrue(state['revision_budget_exhausted'])
                self.assertIsNone(state['pending_model_step'])
                self.assertEqual(state['revision_feedback'], [])
                self.assertEqual(port.model_order, ['i_planner_1', 'i_analyst_1', 'i_reviewer_1', 'i_analyst_2'])
                self.assertEqual(state['model_refs'], [port.models[step]['ref'] for step in port.model_order])
                nodes = port.report['node_refs']
                self.assertEqual(port.nodes[nodes['analyst']]['provenance']['model_step'], 'i_analyst_2')
                self.assertEqual(port.nodes[nodes['reviewer']]['provenance']['model_step'], 'i_reviewer_1')
                first_analyst = next(node for node in port.nodes.values() if node['provenance']['model_step'] == 'i_analyst_1')
                self.assertEqual(canonical(first_analyst['document']['claims']),
                                 canonical(port.nodes[nodes['analyst']]['document']['claims']))
                self.assertEqual(state['decisions'], port.nodes[nodes['reviewer']]['document']['decisions'])
                self.assertEqual(port.report['model_calls'], 4)
                self.assertEqual(len(port.report['review_fallbacks']), 2 if revise_all else 1)
                expected = 'unresolved' if revise_all else 'partially_answered'
                self.assertEqual(port.report['questions'][0]['status'], expected)
                self.assertEqual([row['answered_aspect'] for row in port.report['claims']],
                                 [] if revise_all else ['cashflow_change'])

    async def test_changed_revision_gets_the_second_review(self):
        port = Port(anchored_fixture())
        state = await run_once(port, CashflowRevisionModel(change=True))
        self.assertEqual(state['phase'], 'done')
        self.assertFalse(state['revision_budget_exhausted'])
        self.assertEqual(port.model_order, ['i_planner_1', 'i_analyst_1', 'i_reviewer_1', 'i_analyst_2', 'i_reviewer_2'])
        self.assertEqual(port.report['review_fallbacks'], [])
        self.assertEqual(port.report['questions'][0]['status'], 'partially_answered')

    async def test_standalone_unchanged_revision_retains_its_existing_error(self):
        port = Port()
        with self.assertRaisesRegex(AgentError, 'REVISION_NO_CHANGE'):
            await run_once(port, CashflowRevisionModel())
        self.assertEqual(port.model_order, ['i_planner_1', 'i_analyst_1', 'i_reviewer_1', 'i_analyst_2'])
        self.assertIsNone(port.report)


class CashflowEffectsTests(unittest.TestCase):
    def test_model_request_gate_rejects_payloads_above_worker_capacity(self):
        value = anchored_fixture()
        plan = plan_for(value)
        reads = retrieval(value, plan)
        state = {'phase': 'analyst', 'snapshot_hash': plan['input_hash'], 'documents': {'planner': plan},
                 'input_projection': projection(value), 'retrieval': reads}
        request = build_request(state, 'deepseek-flash')
        self.assertLessEqual(len(canonical(request)), MAX_MODEL_REQUEST_BYTES)
        reads['evidence'][0]['source_text'] = 'x' * MAX_MODEL_REQUEST_BYTES
        with self.assertRaisesRegex(AgentError, 'INVESTIGATION_REQUEST_LIMIT'):
            build_request(state, 'deepseek-flash')

    def test_frozen_plan_rejects_altered_question_metric_selector_and_section(self):
        value = anchored_fixture()
        for field, bad in [('question_id', 'another_question'), ('text', '其他问题？'),
                           ('metric_refs', [PERIOD + ':net_profit']), ('section', 'Item 404')]:
            with self.subTest(field=field):
                plan = plan_for(value)
                plan['questions'][0][field] = bad
                with self.assertRaisesRegex(InvestigationError, 'INVESTIGATION_REPORT_(QUESTION|SECTION)_MISMATCH'):
                    retrieval(value, plan)

    def test_claim_must_come_from_its_scoped_reads_even_for_same_period(self):
        value = anchored_fixture()
        plan = plan_for(value)
        current = retrieval(value, plan)
        original = current['evidence'][0]
        unrelated = original | {'ref': 'b' * 64 + ':/unrelated', 'document_sha256': 'b' * 64}
        forged = deepcopy(current)
        forged['evidence'].append(unrelated)
        forged['read_refs'].append(unrelated['ref'])
        forged['question_read_refs'][cashflow.QUESTION_ID].append(unrelated['ref'])
        with self.assertRaisesRegex(InvestigationError, 'INVESTIGATION_REPORT_CLAIM_SCOPE'):
            analyst_accept(value, plan, forged, [unrelated['ref']])

        forged = deepcopy(current)
        forged['question_read_refs'][cashflow.QUESTION_ID] = []
        with self.assertRaisesRegex(InvestigationError, 'INVESTIGATION_REPORT_CLAIM_SCOPE'):
            analyst_accept(value, plan, forged, [original['ref']])

        forged = deepcopy(current)
        forged['evidence'][0]['report_period'] = '2025-06-30'
        with self.assertRaisesRegex(InvestigationError, 'INVESTIGATION_REPORT_CLAIM_SCOPE'):
            analyst_accept(value, plan, forged, [original['ref']])

    def test_followup_can_read_another_section_and_preserves_initial_refs(self):
        value = anchored_fixture()
        raw = (f'<html><body><h1>Item 7 Discussion</h1><p>{SENTENCE}</p>'
               '<h1>Item 8 Financial Statements</h1><p>Inventory purchases affected the reconciliation.</p></body></html>').encode()
        document = parse_document(raw, hashlib.sha256(raw).hexdigest())
        value['documents'] = [document]
        value['manifests'][0].update(document_sha256=document['document_sha256'],
                                     sections=[{'locator': f'Item {item}', 'heading': f'Item {item}'} for item in (7, 8)])
        plan = plan_for(value)
        first = retrieval(value, plan)
        search = {'schema_version': 'investigation-analysis.3', 'input_hash': document_hash(value),
                  'action': 'search_more', 'claims': [],
                  'search': {'question_id': cashflow.QUESTION_ID, 'query': 'inventory purchases', 'section': 'Item 8'}}
        second = retrieval(value, plan, search, first)
        self.assertEqual(second['initial_read_refs'], first['read_refs'])
        added = set(second['question_read_refs'][cashflow.QUESTION_ID]) - set(first['read_refs'])
        self.assertTrue(any(row['ref'] in added and 'Inventory purchases' in row['source_text']
                            for row in second['evidence']))
        search['search'].update(query=plan['questions'][0]['query'], section=plan['questions'][0]['section'])
        with self.assertRaisesRegex(InvestigationError, 'INVESTIGATION_REPORT_FOLLOWUP_SCOPE'):
            retrieval(value, plan, search, first)

    def test_supported_observation_does_not_mark_cause_answered_or_rewrite_numbers(self):
        value = anchored_fixture()
        plan = plan_for(value)
        reads = retrieval(value, plan)
        ref = next(row['ref'] for row in reads['evidence'] if SENTENCE in row['source_text'])
        claims = analyst_accept(value, plan, reads, [ref], claim_type='observation')
        result = publish(value, plan, reads, claims)
        report = result['report']
        self.assertEqual(report['questions'][0]['status'], 'unresolved')
        self.assertEqual(report['status'], 'unresolved')
        self.assertIn('母报告财务事实', result['markdown'])
        self.assertIn('-14.5 CNY', result['markdown'])
        self.assertIn(SENTENCE, result['markdown'])
        try:
            import jsonschema
        except ImportError:
            self.skipTest('jsonschema not installed')
        schema = json.loads((ROOT / 'contracts/schemas/investigation-cashflow-report.schema.json').read_text(encoding='utf-8'))
        jsonschema.validate(report, schema, format_checker=jsonschema.Draft202012Validator.FORMAT_CHECKER)

    def test_publication_requires_narrative_for_the_claimed_cashflow_aspect(self):
        value = anchored_fixture('CN')
        document, manifest = document_from_pages(
            [{'page': page, 'text': text, 'extraction': 'native'} for page, text in (
                (4, '年初至报告期末合并报表显示，合并净利润为正，经营活动现金流同比改善主要来自回款管控。'),
                (16, '合并现金流量表 经营活动产生的现金流量净额 -5000 -6000。'),
                (22, '母公司现金流量表 经营活动产生的现金流量净额 -100 -200。'),
            )], 'b' * 64, value['identity']['company'], PERIOD, value['manifests'][0]['source'], {})
        manifest.update({key: value['identity'][key] for key in ('market', 'code', 'source_company_id')})
        value['documents'], value['manifests'] = [document], [manifest]
        value = _safe(value)
        cases = [
            (22, '母公司现金流量表', 'cashflow_change', 'parent_only_cashflow_scope'),
            (16, '合并现金流量表', 'cashflow_change', 'cashflow_explanation_requires_narrative'),
            (4, '回款管控 变动原因', 'profit_divergence', 'cashflow_explanation_requires_narrative'),
            (4, '回款管控 变动原因', 'cashflow_change', None),
        ]
        for page, query, aspect, reason in cases:
            with self.subTest(page=page, aspect=aspect):
                plan = plan_for(value)
                plan['questions'][0]['query'] = query
                reads = retrieval(value, plan)
                ref = next(row['ref'] for row in reads['evidence'] if row['page_number'] == page)
                claims = analyst_accept(value, plan, reads, [ref], aspect=aspect)
                report = publish(value, plan, reads, claims)['report']
                if reason is None:
                    self.assertEqual(report['questions'][0]['status'], 'partially_answered')
                    self.assertEqual(report['evidence_index'][ref]['page_number'], 4)
                else:
                    self.assertEqual(report['questions'][0]['status'], 'unresolved')
                    self.assertEqual(report['evidence_index'], {})
                    self.assertEqual(report['program_rejections'], [{'claim_id': claims[0]['claim_id'], 'reason': reason}])

    def test_reviewer_acceptance_cannot_publish_an_altered_span_or_assertion(self):
        value = anchored_fixture()
        plan = plan_for(value)
        reads = retrieval(value, plan)
        options = cashflow.source_candidates(reads['evidence'])
        proof = next(iter(options.values()))
        ref = proof['ref']
        valid = analyst_accept(value, plan, reads, [ref])[0]
        good = publish(value, plan, reads, [valid])['report']['claims'][0]
        self.assertEqual(good['source_binding'], proof)
        self.assertEqual(good['statement'], '公司披露原文：' + proof['quote'])
        for override in (
            {'statement': proof['quote'].replace('declined', 'increased')},
            {'statement': proof['quote'].replace('deposits rose', 'inventory rose')},
            {'statement': proof['quote'].replace('six months', 'three months')},
            {'source_selection': valid['source_selection'] | {'direction': 'increased'}},
            {'source_selection': valid['source_selection'] | {'basis': 'same_period'}},
        ):
            with self.subTest(override=override):
                draft = analyst_accept(value, plan, reads, [ref], **override)[0]
                report = publish(value, plan, reads, [draft])['report']
                self.assertEqual(report['questions'][0]['status'], 'unresolved')
                self.assertEqual(report['claims'], [])
                self.assertEqual(report['program_rejections'][0]['reason'], 'cashflow_source_binding_invalid')

    def test_pdf_cashflow_quote_can_omit_only_the_recognized_row_label(self):
        value = anchored_fixture('CN')
        label = '经营活动产生的现金流 量净额 不适用 '
        narrative = ('公司披露，年初至报告期末合并报表的经营活动现金流同比改善主要来自回款管 控，'
                     '公司并未通过出售资产增加现金。')
        original = label + narrative
        document, manifest = document_from_pages(
            [{'page': 4, 'text': original, 'extraction': 'native'}],
            'b' * 64, value['identity']['company'], PERIOD, value['manifests'][0]['source'], {})
        manifest.update({key: value['identity'][key] for key in ('market', 'code', 'source_company_id')})
        value['documents'], value['manifests'] = [document], [manifest]
        value = _safe(value)
        plan = plan_for(value)
        plan['questions'][0]['query'] = '经营活动现金流 变动原因'
        reads = retrieval(value, plan)
        proof, = cashflow.source_candidates(reads['evidence']).values()
        clean = narrative.replace('管 控', '管控')
        for statement in (clean, original.replace('现金流 量', '现金流量').replace('管 控', '管\n控')):
            with self.subTest(statement=statement):
                drafts = analyst_accept(value, plan, reads, [proof['ref']], statement=statement)
                claim, = publish(value, plan, reads, drafts)['report']['claims']
                self.assertEqual(claim['source_binding'], proof)
                self.assertEqual(claim['statement'], '公司披露原文：' + original)
        for statement in (
            clean.replace('并未', ''),
            clean.replace('回款管控', '处置存货'),
            clean.replace('改善', '恶化'),
            clean.replace('，', ','),
            clean.split('，')[1] + '。',
            '其他表格列名 ' + clean,
        ):
            with self.subTest(statement=statement):
                drafts = analyst_accept(value, plan, reads, [proof['ref']], statement=statement)
                report = publish(value, plan, reads, drafts)['report']
                self.assertEqual(report['questions'][0]['status'], 'unresolved')
                self.assertEqual(report['claims'], [])
                self.assertEqual(report['program_rejections'][0]['reason'], 'cashflow_source_binding_invalid')

    def test_verified_parent_comparison_constrains_the_source_direction(self):
        value = anchored_fixture()
        row = value['snapshot']['periods'][0]['metrics']['operating_cash_flow']
        row.update(basis='year_to_date', scope='consolidated')
        current = {key: row[key] for key in ('evidence_id', 'value_decimal', 'period_start', 'period_end',
                                           'currency', 'unit', 'basis', 'scope')}
        previous = current | {'evidence_id': 'prior-cashflow', 'value_decimal': '-21.5',
                            'period_start': '2025-01-01', 'period_end': '2025-06-30'}
        value['snapshot']['cashflow_comparison'] = {'current': current, 'previous': previous}
        plan = plan_for(value)
        reads = retrieval(value, plan)
        comparison = cashflow.cashflow_comparison(value)
        self.assertEqual((comparison['direction'], comparison['delta_decimal']), ('increased', '7'))
        self.assertTrue(cashflow.source_candidates(reads['evidence']))
        self.assertFalse(cashflow.source_candidates(reads['evidence'], comparison))

        previous['period_end'] = '2025-09-30'
        with self.assertRaisesRegex(InvestigationError, 'INVESTIGATION_CASHFLOW_COMPARISON_INVALID'):
            projection(value)

    def test_other_period_and_attributable_profit_are_not_source_candidates(self):
        value = anchored_fixture()
        read = retrieval(value, plan_for(value))['evidence'][0]
        for sentence in (
            SENTENCE.replace('June', 'September'),
            SENTENCE.replace('June', 'June 2025'),
            '2025年初至2025年6月30日合并报表列示，经营活动现金流同比下降主要来自客户回款延后。',
            '年初至报告期末合并报表披露，回款延迟导致归母净利润和经营活动现金流出现背离。',
            '年初至报告期末合并报表披露，归属于母公司股东的净利润与经营活动现金流存在差异，差异主要由回款延迟造成。',
        ):
            with self.subTest(sentence=sentence):
                self.assertFalse(cashflow.source_candidates([read | {'source_text': sentence}]))


if __name__ == '__main__':
    unittest.main()
