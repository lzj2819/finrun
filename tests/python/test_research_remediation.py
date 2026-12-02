"""2.1 regressions for actual A1 failure classes; no model/source requests."""
import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'python'))
from test_research_tools import research_input
from finrun_tools.history_metrics import digest
from finrun_tools.research import execute_request
from finrun_agent.research_validation import document_hash, ResearchContractError
from finrun_agent.research_v21.contracts import shared_schema
from finrun_agent.research_v21.tools import ResearchToolSession
from finrun_agent.research_v21.validation import (compile_plan, validate_plan, validate_findings,
    validate_review, deterministic_layout)
from finrun_agent.research_v21.semantics import semantic_catalog, binding_for, render_definition


def fixture(refs=None, data=None):
    data = research_input() if data is None else data
    session = ResearchToolSession.from_snapshot(data, snapshot_id='h-controlled', input_hash=digest(data))
    refs = refs or ['2026-06-30:cashflow_profit_coverage']
    selection = {'schema_version': 'research-plan-selection.2.1',
        'binding': session.context.binding.model_dump(mode='json'),
        'questions': [{'question_id': 'cash', 'topic': 'cashflow_quality',
            'text': '核对现金流与利润关系。', 'required_metric_refs': refs}],
        'tool_choices': [{'intent_id': 'cash_tool', 'question_ids': ['cash'],
            'tool': 'analyze_cashflow_quality', 'reason': '核对既有现金流指标。'}],
        'stop_conditions': ['required_evidence_collected', 'remaining_budget_insufficient']}
    plan = compile_plan(selection, session)
    catalog = semantic_catalog(session._data, refs)
    findings = {'schema_version': 'research-findings.2.1', 'binding': selection['binding'],
        'plan_hash': document_hash(plan), 'facts': [
            {'claim_id': 'fact_cash', 'metric_refs': refs,
             'evidence_refs': sorted({e for r in refs for e in session.context.subjects[r].evidence_refs})}],
        'interpretations': [{'interpretation_id': 'interpret_cash', 'kind': 'accounting_relation',
            'usage': 'definition', 'supports_claim_ids': ['fact_cash'], 'text': None,
            'metric_bindings': [binding_for(r, catalog) for r in sorted(refs)],
            'limitations': ['现有数据不包含经营原因。']}], 'verification_questions': []}
    review = {'schema_version': 'research-review.2.1', 'binding': selection['binding'],
        'findings_hash': document_hash(findings), 'status': 'pass', 'issues': [],
        'accepted_claim_ids': ['fact_cash'], 'accepted_interpretation_ids': ['interpret_cash'],
        'accepted_question_ids': [], 'interpretation_checks': [{
            'interpretation_id': 'interpret_cash', 'metric_bindings': findings['interpretations'][0]['metric_bindings'],
            'formula_period': 'pass', 'comparability': 'not_applicable', 'evidence_support': 'pass',
            'limitations': 'pass', 'no_hypothesis': 'pass', 'rationale': '已按所引用的字段和期间核对。'}]}
    return session, selection, plan, findings, review


class RemediationTests(unittest.TestCase):
    def assert_code(self, expected, action, *args):
        with self.assertRaises(ResearchContractError) as caught:
            action(*args)
        self.assertEqual(caught.exception.code, expected)

    def test_real_cn_counterexample_cannot_reach_review_even_if_reviewer_passes(self):
        session, _, plan, findings, review = fixture()
        failure = json.loads((ROOT / 'contracts/fixtures/research-2.1-live-regressions.json').read_text(encoding='utf-8'))
        findings['interpretations'][0]['text'] = failure['CN-SEM-01']['text']
        review['findings_hash'] = document_hash(findings)
        self.assert_code('RESEARCH_FORMULA_PROSE_FORBIDDEN', validate_findings, findings, session, plan)
        self.assert_code('RESEARCH_FORMULA_PROSE_FORBIDDEN', deterministic_layout, session, plan, findings, review)

    def test_program_formula_uses_original_ytd_dependencies_not_ttm(self):
        session, _, plan, findings, _ = fixture(['2026-06-30:cashflow_profit_coverage', '2026-06-30:cashflow_profit_gap'])
        checked = validate_findings(findings, session, plan)
        catalog = semantic_catalog(session._data, [b.metric_ref for b in checked.interpretations[0].metric_bindings])
        text = render_definition(checked.interpretations[0], catalog)
        self.assertIn('所选原始期间', text)
        self.assertIn('year_to_date', text)
        self.assertNotIn('TTM', text)
        for cell in catalog.values():
            self.assertEqual({i['period_end'] for i in cell['intervals']}, {'2026-06-30'})
            self.assertEqual(len(cell['dependencies']), 2)

    def test_binding_covers_formula_interval_scope_currency_and_missing_reason(self):
        session, _, plan, findings, _ = fixture()
        catalog = semantic_catalog(session._data, ['2026-06-30:cashflow_profit_coverage'])
        cell = next(iter(catalog.values()))
        for key, replacement in [('formula_id', 'changed'), ('currency', 'USD'), ('reason', 'changed'),
                                 ('intervals', []), ('source_contexts', {})]:
            changed = {k: v for k, v in cell.items() if k != 'semantic_hash'}
            changed[key] = replacement
            self.assertNotEqual(digest(changed), cell['semantic_hash'], key)
        findings['interpretations'][0]['metric_bindings'][0]['semantic_hash'] = 'f' * 64
        self.assert_code('RESEARCH_SEMANTIC_BINDING_MISMATCH', validate_findings, findings, session, plan)

    def test_planner_compiles_period_and_refs_and_cannot_override_them(self):
        session, selection, plan, _, _ = fixture()
        self.assertEqual(plan.tool_intents[0].period_ids, ['2026-06-30'])
        self.assertEqual(plan.tool_intents[0].metric_refs, selection['questions'][0]['required_metric_refs'])
        self.assertEqual(plan.budget.writer, 0)
        requests = session.prepare_requests(plan)
        session.validate_results(plan, [execute_request(r['tool_name'], r) for r in requests])
        for key, value in [('period_ids', ['2025-06-30']), ('metric_refs', ['2026-06-30:debt_ratio'])]:
            bad = copy.deepcopy(selection)
            bad['tool_choices'][0][key] = value
            self.assert_code('RESEARCH_NODE_SCHEMA', compile_plan, bad, session)
        bad = plan.model_dump(mode='json')
        bad['tool_intents'][0]['period_ids'] = ['2025-06-30']
        self.assert_code('RESEARCH_COMPILED_PLAN_MISMATCH', validate_plan, bad, session)

    def test_unknown_question_and_tool_scope_do_not_expand_plan(self):
        session, selection, _, _, _ = fixture()
        selection['tool_choices'][0]['question_ids'] = ['other_question']
        self.assert_code('RESEARCH_QUESTION_UNKNOWN', compile_plan, selection, session)
        selection['tool_choices'][0]['question_ids'] = ['cash']
        selection['questions'][0]['required_metric_refs'] = ['2026-06-30:debt_ratio']
        self.assert_code('RESEARCH_TOOL_METRIC_SCOPE', compile_plan, selection, session)

    def test_compiled_budget_rejects_boolean_string_float_and_expansion(self):
        session, _, plan, _, _ = fixture()
        for key, value in [('planner', True), ('writer', False), ('max_sends', '6'),
                           ('max_sends', 6.0), ('max_sends', 7), ('max_active_seconds', 601)]:
            candidate = plan.model_dump(mode='json')
            candidate['budget'][key] = value
            with self.subTest(key=key, value=value):
                self.assert_code('RESEARCH_NODE_SCHEMA', validate_plan, candidate, session)

    def test_hk_single_period_fact_is_allowed_but_mixed_stage_trend_is_blocked(self):
        session, _, plan, findings, review = fixture()
        findings['interpretations'][0].update(kind='comparison', usage='single_period', text='该期覆盖指标为正。')
        validate_findings(findings, session, plan)
        review['findings_hash'] = document_hash(findings)
        validate_review(review, session, plan, findings)
        session, _, plan, findings, _ = fixture(['2026-06-30:cashflow_profit_coverage', '2025-12-31:cashflow_profit_coverage'])
        findings['interpretations'][0].update(kind='comparison', usage='cross_period', text='覆盖指标上升。')
        self.assert_code('RESEARCH_COMPARISON_INCOMPARABLE', validate_findings, findings, session, plan)

    def test_formula_claim_cannot_hide_in_comparison_or_limitations(self):
        session, _, plan, findings, _ = fixture()
        findings['interpretations'][0].update(kind='comparison', usage='single_period', text='覆盖指标由TTM派生。')
        self.assert_code('RESEARCH_FORMULA_PROSE_FORBIDDEN', validate_findings, findings, session, plan)
        findings['interpretations'][0].update(kind='accounting_relation', usage='definition', text=None,
                                             limitations=['公式使用累计值。'])
        self.assert_code('RESEARCH_FORMULA_PROSE_FORBIDDEN', validate_findings, findings, session, plan)

    def test_review_requires_every_interpretation_check_and_exact_evidence(self):
        session, _, plan, findings, review = fixture()
        validate_review(review, session, plan, findings)
        bad = copy.deepcopy(review)
        bad['interpretation_checks'] = []
        self.assert_code('RESEARCH_REVIEW_CHECKS_INCOMPLETE', validate_review, bad, session, plan, findings)
        for key, value, code in [('formula_period', 'fail', 'RESEARCH_REVIEW_CHECK_CONTRADICTION'),
                                 ('comparability', 'pass', 'RESEARCH_REVIEW_COMPARABILITY_SCOPE')]:
            bad = copy.deepcopy(review)
            bad['interpretation_checks'][0][key] = value
            self.assert_code(code, validate_review, bad, session, plan, findings)

    def test_layout_has_no_model_input_and_keeps_every_approved_object(self):
        session, _, plan, findings, review = fixture()
        layout = deterministic_layout(session, plan, findings, review)
        self.assertEqual(layout.sections[0].interpretation_ids, ['interpret_cash'])
        self.assertEqual(layout.findings_hash, document_hash(findings))
        review.update(status='stop', issues=[{'issue_id': 'issue', 'target_id': 'findings',
            'code': 'insufficient_coverage', 'action': 'repair', 'detail': '资料覆盖不足。'}])
        self.assert_code('RESEARCH_REVIEW_NOT_PASSED', deterministic_layout, session, plan, findings, review)

    def test_21_schema_does_not_change_20_contract(self):
        from finrun_agent.models.research import shared_schema as old_schema
        original = json.loads((ROOT / 'contracts/schemas/research-node.schema.json').read_text(encoding='utf-8'))
        self.assertEqual(old_schema(), original)
        current = json.loads((ROOT / 'contracts/schemas/research-node-2.1.schema.json').read_text(encoding='utf-8'))
        self.assertEqual(shared_schema(), current)


if __name__ == '__main__':
    unittest.main()
