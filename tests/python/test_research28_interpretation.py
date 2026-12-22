"""Interpreter 3.2: model selects program-owned relations, never numeric prose.

Legacy .1 documents remain replayable historical artifacts. New .2 documents
bind relation_id -> statement_ids + observation from a deterministic catalog.
"""
from __future__ import annotations

import asyncio
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'python'))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))

from finrun_agent.model import AgentError
from finrun_agent.research_v28.interpreter import (INTERPRET_SOURCE_VERSION, compile_interpretations,
                                                   interpretation_contract_for, validate_interpretation)
from finrun_agent.research_v28.feedback import ContractError
from finrun_agent.research_v28.reviewer import review_request_hash

ROOT = Path(__file__).resolve().parents[2]
TENCENT_MIXED_BASIS = ('2026-06-30 经营活动净现金流TTM为3058.48亿元，合并净利润TTM为2414.01亿元，'
                       '两者差额366.92亿元为正；2026-01-01至2026-06-30累计口径下经营净现金流同样高于'
                       '合并净利润，差额同为366.92亿元，现金流利润覆盖率为1.313倍。')


def fixture_case():
    data = json.loads((ROOT / 'contracts/fixtures/research-2.8-live-regressions.json').read_text(encoding='utf-8'))
    from finrun_agent.research_v28.tools import ResearchToolSession
    from finrun_agent.research_v28.effects import validated_documents
    from finrun_agent.research_v28.catalog import catalog_for
    from finrun_agent.research_v28.compiler import compile_findings
    case = data['cases']['CN']
    session = ResearchToolSession.from_snapshot(
        case['frozen'], snapshot_id=case['binding']['snapshot_id'], input_hash=case['binding']['input_hash'])
    plan = validated_documents(session, {'planner': case['documents']['planner']})['planner']
    rebind = catalog_for(plan, session)['catalog_hash']
    selection = {**case['documents']['analyst']['selection'], 'catalog_hash': rebind}
    findings = compile_findings(selection, session, plan)
    return session, plan, findings


def interpreter_case():
    session, plan, findings = fixture_case()
    from finrun_agent.research_v28.prompts import build_node_request
    request = build_node_request('interpreter', model='deepseek-flash', context=session.context,
                                 tool_session=session, plan=plan, findings=findings.model_dump(mode='json'))
    contract = interpretation_contract_for(findings)
    node_refs = {'planner': 'a' * 64, 'analyst': 'b' * 64, 'reviewer': 'c' * 64}
    context = {'schema_version': INTERPRET_SOURCE_VERSION,
               'binding': session.context.binding.model_dump(mode='json'),
               'model_step': 'r_interpreter_1', 'request': request,
               'node_refs': node_refs, 'tool_refs': {}}
    dispatch = {'context': context, 'context_ref': '0' * 64, 'operation_id': 'o1',
                'attempt_id': 'a1', 'model_ref': '0' * 64, 'model_step': 'r_interpreter_1',
                'input_hash': review_request_hash(session.context.binding, request, node_refs, {})}
    return session, plan, findings, contract, dispatch


def item_value(contract, relation_id=None, hypothesis=None):
    return {'schema_version': 'research-interpret-selection.2',
            'items': [{'relation_id': relation_id or contract['relation_order'][0],
                       'hypothesis': hypothesis}]}


class InterpretationContractTests(unittest.TestCase):
    def test_contract_lists_program_owned_relations(self):
        _, _, _, contract, _ = interpreter_case()
        self.assertEqual(contract['schema_version'], 'research-interpret-contract.2')
        self.assertTrue(contract['relation_order'])
        self.assertEqual(contract['relation_order'], [r['relation_id'] for r in contract['relations']])
        for relation in contract['relations']:
            self.assertGreaterEqual(len(relation['statement_ids']), 2)
            self.assertTrue(relation['observation'])
            self.assertNotEqual(relation['observation'], TENCENT_MIXED_BASIS)

    def test_valid_item_compiles_and_revalidates_without_model(self):
        session, plan, findings, contract, dispatch = interpreter_case()
        compiled = compile_interpretations(item_value(contract), session, plan, findings, dispatch)
        self.assertEqual(compiled.schema_version, 'research-interpret.2')
        relation = contract['relations'][0]
        self.assertEqual(compiled.items[0].relation_id, relation['relation_id'])
        self.assertEqual(compiled.items[0].statement_ids, relation['statement_ids'])
        self.assertEqual(compiled.items[0].observation, relation['observation'])
        again = validate_interpretation(compiled.model_dump(mode='json'), session, plan, findings)
        self.assertEqual(again, compiled)

    def test_unknown_relation_is_rejected(self):
        session, plan, findings, contract, dispatch = interpreter_case()
        with self.assertRaises(ContractError) as caught:
            compile_interpretations(item_value(contract, relation_id='r_not_listed'), session, plan, findings, dispatch)
        self.assertEqual(caught.exception.code, 'RESEARCH_INTERPRET_REJECTED')

    def test_freeform_tencent_mixed_basis_observation_is_not_expressible(self):
        session, plan, findings, contract, dispatch = interpreter_case()
        value = item_value(contract)
        value['items'][0].update(statement_ids=contract['statement_order'][:2], observation=TENCENT_MIXED_BASIS)
        with self.assertRaises(ContractError) as caught:
            compile_interpretations(value, session, plan, findings, dispatch)
        self.assertEqual(caught.exception.code, 'RESEARCH_NODE_SCHEMA')

    def test_duplicate_relations_are_rejected(self):
        session, plan, findings, contract, dispatch = interpreter_case()
        value = item_value(contract)
        value['items'].append(deepcopy(value['items'][0]))
        with self.assertRaises(ContractError) as caught:
            compile_interpretations(value, session, plan, findings, dispatch)
        self.assertEqual(caught.exception.code, 'RESEARCH_INTERPRET_REJECTED')

    def test_causality_is_allowed_only_as_numeric_free_hypothesis(self):
        session, plan, findings, contract, dispatch = interpreter_case()
        compiled = compile_interpretations(item_value(contract, hypothesis='现金流变化或与回款节奏有关，需结合公告核实。'),
                                           session, plan, findings, dispatch)
        self.assertIn('或与', compiled.items[0].hypothesis)
        for hypothesis in ('差额可能为366.92亿元。', '详见https://example.com/unknown'):
            with self.subTest(hypothesis=hypothesis), self.assertRaises(ContractError):
                compile_interpretations(item_value(contract, hypothesis=hypothesis), session, plan, findings, dispatch)

    def test_growth_order_uses_decimal_and_cannot_be_tampered(self):
        session, plan, findings, contract, dispatch = interpreter_case()
        relation = next(r for r in contract['relations'] if r['kind'] == 'growth_order')
        compiled = compile_interpretations(item_value(contract, relation_id=relation['relation_id']),
                                           session, plan, findings, dispatch)
        self.assertEqual(compiled.items[0].observation, relation['observation'])
        self.assertTrue(any(word in relation['observation'] for word in ('高于', '低于', '等于')))
        tampered = compiled.model_dump(mode='json')
        original = relation['observation']
        changed = original.replace('高于', '低于', 1) if '高于' in original else original.replace('低于', '高于', 1) if '低于' in original else original.replace('等于', '高于', 1)
        tampered['items'][0]['observation'] = changed
        with self.assertRaises(ContractError):
            validate_interpretation(tampered, session, plan, findings)

    def test_compiled_statement_binding_and_hypothesis_cannot_be_tampered(self):
        session, plan, findings, contract, dispatch = interpreter_case()
        compiled = compile_interpretations(item_value(contract, hypothesis='需结合公告核实。'),
                                           session, plan, findings, dispatch)
        for field, value in (('statement_ids', ['s_fake_a', 's_fake_b']), ('hypothesis', '篡改后的假设。')):
            with self.subTest(field=field):
                tampered = compiled.model_dump(mode='json')
                tampered['items'][0][field] = value
                with self.assertRaises(ContractError):
                    validate_interpretation(tampered, session, plan, findings)

    def test_prompt_schema_enumerates_relation_ids_only(self):
        session, _, _, contract, _ = interpreter_case()
        from finrun_agent.research_v28.prompts import node_schema
        schema = node_schema('interpreter', context=session.context, catalog=contract)
        properties = schema['$defs']['InterpretationChoice']['properties']
        self.assertEqual(properties['relation_id']['enum'], contract['relation_order'])
        self.assertNotIn('observation', properties)
        self.assertNotIn('statement_ids', properties)

    def test_legacy_v1_document_remains_replayable(self):
        session, plan, findings, contract, dispatch = interpreter_case()
        compiled = compile_interpretations(item_value(contract), session, plan, findings, dispatch)
        legacy = compiled.model_dump(mode='json')
        legacy['schema_version'] = 'research-interpret.1'
        legacy['items'] = [{'statement_ids': contract['statement_order'][:2],
                            'observation': '两条历史获准结论的联合解读。', 'hypothesis': None,
                            'item_id': 'i_legacy'}]
        checked = validate_interpretation(legacy, session, plan, findings)
        self.assertEqual(checked.schema_version, 'research-interpret.1')

    def test_interpreter_second_attempt_must_use_bound_repair_context(self):
        from finrun_agent.research_v28.prompts import build_node_request
        session, plan, findings, contract, source = interpreter_case()
        ctx = source['context']

        def bind(step):
            ctx['model_step'] = source['model_step'] = step
            source['input_hash'] = review_request_hash(session.context.binding, ctx['request'],
                                                       ctx['node_refs'], ctx['tool_refs'])

        bind('r_interpreter_2')
        with self.assertRaisesRegex(AgentError, 'RESEARCH_MODEL_CONTEXT_MISMATCH'):
            compile_interpretations(item_value(contract), session, plan, findings, source)
        ctx['request'] = build_node_request('interpreter', model='deepseek-flash', context=session.context,
                                            tool_session=session, plan=plan, findings=findings.model_dump(mode='json'),
                                            repair_error=ContractError('RESEARCH_INTERPRET_REJECTED'))
        bind('r_interpreter_2')
        doc = compile_interpretations(item_value(contract), session, plan, findings, source)
        self.assertEqual(doc.source.model_step, 'r_interpreter_2')
        for step in ('r_interpreter_1', 'r_interpreter_3'):
            bind(step)
            with self.assertRaisesRegex(AgentError, 'RESEARCH_MODEL_CONTEXT_MISMATCH'):
                compile_interpretations(item_value(contract), session, plan, findings, source)

    def test_financial_checks_only_use_compatible_statements(self):
        from finrun_agent.research_v28.interpreter import _financial_checks
        amounts = {'operating_cash_flow_ttm': '300000000', 'net_profit_ttm': '200000000',
                   'parent_net_profit_ttm': '240000000', 'monetary_funds': '910000000',
                   'short_term_borrowings': '450000000', 'noncurrent_liabilities_due_one_year': '500000000'}
        facts = {k: dict(metric_ref='2025-12-31:' + k, period_end='2025-12-31', state='available',
                         currency='CNY', unit='native_currency_unit', value_decimal=v, reason=None,
                         formula_id='history-metrics.1.0:' + k) for k, v in amounts.items()}
        statements = {k: dict(statement_id='s_' + k, fact_ids=[k]) for k in amounts}

        def checks():
            return {r['kind']: r['observation'] for r in _financial_checks(statements, facts)}

        self.assertIn('前者减后者为1.00亿元', checks()['rolling_cash_gap'])
        self.assertIn('前者减后者为-0.40亿元', checks()['profit_attribution'])
        self.assertIn('为-0.40亿元', checks()['near_term_debt'])
        facts['monetary_funds']['state'] = 'unknown'
        facts['net_profit_ttm']['currency'] = 'USD'
        self.assertEqual(checks(), {})
        facts['net_profit_ttm'].update(currency='CNY', period_end='2024-12-31')
        self.assertEqual(checks(), {})

    def test_dispatch_tampering_is_infrastructure_failure(self):
        session, plan, findings, contract, dispatch = interpreter_case()
        tampered = deepcopy(dispatch)
        tampered['context']['schema_version'] = 'research-review-source.3.0'
        with self.assertRaises(AgentError) as caught:
            compile_interpretations(item_value(contract), session, plan, findings, tampered)
        self.assertEqual(str(caught.exception), 'RESEARCH_MODEL_CONTEXT_MISMATCH')


class InterpretationReportTests(unittest.TestCase):
    def test_mock_report_renders_program_owned_interpretation(self):
        from build_research28_fixtures import build
        session, plan, selected, findings, tools, review, result, requests = asyncio.run(
            build('CN', reading_version='research-reading.3.0'))
        report = result['report']
        reading = report['reading']
        self.assertEqual(reading['policy_version'], 'reading-policy.3.2')
        self.assertEqual(report['research']['interpreter']['schema_version'], 'research-interpret.2')
        section = next(s for s in reading['reader']['sections'] if s['topic'] == 'interpretation')
        self.assertIn('非结论', section['title'])
        contract = interpretation_contract_for(findings)
        relations = {r['relation_id']: r for r in contract['relations']}
        for claim in section['claims']:
            self.assertTrue(claim['evidence_anchors'])
            self.assertGreaterEqual(len(claim['source_statement_ids']), 2)
            self.assertIn('假设（待核实）：', claim['text'])
        for item in report['research']['interpreter']['items']:
            self.assertEqual(item['observation'], relations[item['relation_id']]['observation'])
        self.assertIn('解读（模型生成，非结论）', result['markdown'])


if __name__ == '__main__':
    unittest.main()
