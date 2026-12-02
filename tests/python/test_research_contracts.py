"""A1a pure contracts over controlled v1 evidence; no model or source calls."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'python'))

from test_history_reports import inputs
from finrun_agent.models.research import shared_schema
from finrun_agent.research_validation import (
    ResearchContext, ResearchContractError, document_hash, validate_node_output,
    validate_plan, validate_findings, validate_review, validate_layout,
)


def controlled():
    _, _, _, _, evidence = inputs()
    ctx = ResearchContext.from_evidence(evidence, snapshot_id=evidence['snapshot_id'], input_hash=evidence['input_hash'])
    metric = '2026-06-30:cashflow_profit_coverage'
    binding = ctx.binding.model_dump(mode='json')
    plan = {'schema_version': 'research-plan.2.0', 'binding': binding,
            'questions': [{'question_id': 'cashflow', 'topic': 'cashflow_quality',
                           'text': '现金流与利润的已有指标关系如何？', 'required_metric_refs': [metric]}],
            'tool_intents': [{'intent_id': 'cashflow-tool', 'question_ids': ['cashflow'],
                              'tool': 'analyze_cashflow_quality', 'period_ids': ['2026-06-30'],
                              'metric_refs': [metric], 'reason': '核对现有现金流利润关系。'}],
            'stop_conditions': ['required_evidence_collected', 'evidence_unavailable', 'remaining_budget_insufficient'],
            'budget': {'planner': 1, 'analyst': 1, 'reviewer': 1, 'writer': 1,
                       'repair_reserve': 2, 'max_sends': 6, 'max_active_seconds': 600}}
    findings = {'schema_version': 'research-findings.2.0', 'binding': binding, 'plan_hash': document_hash(plan),
                'facts': [{'claim_id': 'fact-cashflow', 'metric_refs': [metric], 'evidence_refs': list(ctx.subjects[metric].evidence_refs)}],
                'interpretations': [{'interpretation_id': 'interpret-cashflow', 'kind': 'accounting_relation',
                                     'supports_claim_ids': ['fact-cashflow'], 'text': '经营现金流与合并净利润的符号不同。',
                                     'limitations': ['现有数据不包含经营原因。']}],
                'verification_questions': [{'question_id': 'verify-cashflow', 'related_metric_refs': [metric],
                                            'text': '需要补充哪些现金流明细来核实差异？',
                                            'missing_evidence': ['operating_context_not_in_current_data']}]}
    review = {'schema_version': 'research-review.2.0', 'binding': binding, 'findings_hash': document_hash(findings),
              'status': 'pass', 'issues': [], 'accepted_claim_ids': ['fact-cashflow'],
              'accepted_interpretation_ids': ['interpret-cashflow'], 'accepted_question_ids': ['verify-cashflow']}
    layout = {'schema_version': 'research-report-layout.2.0', 'binding': binding, 'findings_hash': document_hash(findings),
              'review_hash': document_hash(review), 'status': 'draft_candidate',
              'sections': [{'section_id': 'cashflow_quality', 'claim_ids': ['fact-cashflow'],
                            'interpretation_ids': ['interpret-cashflow'], 'verification_question_ids': ['verify-cashflow']}]}
    # Independent copies model separately stored artifacts, not shared Python dicts.
    return ctx, *copy.deepcopy((plan, findings, review, layout))


def issue(target='interpret-cashflow', code='unsupported_interpretation'):
    return {'issue_id': 'issue-prose', 'target_id': target, 'code': code, 'action': 'repair', 'detail': '解释缺少充分证据。'}


class ResearchContractTests(unittest.TestCase):
    def setUp(self):
        self.ctx, self.plan, self.findings, self.review, self.layout = controlled()

    def assert_code(self, code, function, *args, **kwargs):
        with self.assertRaises(ResearchContractError) as caught:
            function(*args, **kwargs)
        self.assertEqual(caught.exception.code, code)

    def test_valid_chain_accepts_four_nodes_and_canonical_json(self):
        for node, value in [('planner', self.plan), ('analyst', self.findings), ('reviewer', self.review), ('writer', self.layout)]:
            checked = validate_node_output(node, json.dumps(value), self.ctx, plan=self.plan, findings=self.findings, review=self.review)
            self.assertEqual(checked.model_dump(mode='json'), value)

    def test_context_copies_subjects_and_rejects_wrong_binding(self):
        _, _, _, _, evidence = inputs()
        ctx = ResearchContext.from_evidence(evidence, snapshot_id=evidence['snapshot_id'], input_hash=evidence['input_hash'])
        key = next(iter(ctx.subjects))
        before = ctx.subjects[key].evidence_refs
        evidence['subjects'][key]['evidence_ids'].append('injected')
        self.assertEqual(ctx.subjects[key].evidence_refs, before)
        with self.assertRaises(TypeError):
            ctx.subjects[key] = ctx.subjects[key]
        self.assert_code('RESEARCH_CONTEXT_BINDING', ResearchContext.from_evidence, evidence, snapshot_id='other-run', input_hash=evidence['input_hash'])

    def test_context_rejects_malformed_or_inconsistent_numeric_state(self):
        for field, value in [('value_decimal', 'NaN'), ('value_decimal', True), ('state', 'unknown'), ('period_end', '2026-02-30')]:
            _, _, _, _, evidence = inputs()
            evidence['subjects'][next(iter(evidence['subjects']))][field] = value
            with self.subTest(field=field), self.assertRaises(ResearchContractError):
                ResearchContext.from_evidence(evidence, snapshot_id=evidence['snapshot_id'], input_hash=evidence['input_hash'])

    def test_each_node_rejects_cross_run_or_snapshot_binding(self):
        for node, source in [('planner', self.plan), ('analyst', self.findings), ('reviewer', self.review), ('writer', self.layout)]:
            for key, value in [('snapshot_id', 'other-owner-run'), ('input_hash', 'f' * 64)]:
                candidate = copy.deepcopy(source)
                candidate['binding'][key] = value
                with self.subTest(node=node, key=key):
                    self.assert_code('RESEARCH_BINDING_MISMATCH', validate_node_output, node, candidate, self.ctx, plan=self.plan, findings=self.findings, review=self.review)

    def test_schema_rejects_hypotheses_amounts_and_self_publication(self):
        for node, source, field, value in [('planner', self.plan, 'owner', 'other'), ('analyst', self.findings, 'hypotheses', []),
                                           ('reviewer', self.review, 'model_calls', 0), ('writer', self.layout, 'formal_report', True)]:
            candidate = copy.deepcopy(source)
            candidate[field] = value
            self.assert_code('RESEARCH_NODE_SCHEMA', validate_node_output, node, candidate, self.ctx, plan=self.plan, findings=self.findings, review=self.review)
        self.findings['facts'][0]['value_decimal'] = '999'
        self.assert_code('RESEARCH_NODE_SCHEMA', validate_findings, self.findings, self.ctx, self.plan)

    def test_budget_types_and_limits_do_not_coerce_or_expand(self):
        for key, value in [('planner', True), ('planner', '1'), ('max_sends', 7), ('max_sends', 6.0), ('repair_reserve', 3), ('max_active_seconds', 601)]:
            candidate = copy.deepcopy(self.plan)
            candidate['budget'][key] = value
            with self.subTest(key=key, value=value):
                self.assert_code('RESEARCH_NODE_SCHEMA', validate_plan, candidate, self.ctx)

    def test_empty_tool_plan_is_allowed_but_budget_stop_is_required(self):
        self.plan['tool_intents'] = []
        validate_plan(self.plan, self.ctx)
        self.plan['stop_conditions'].remove('remaining_budget_insufficient')
        self.assert_code('RESEARCH_STOP_CONDITION', validate_plan, self.plan, self.ctx)

    def test_plan_ids_metrics_periods_questions_and_tools_are_checked(self):
        cases = [
            ('RESEARCH_DUPLICATE_ID', lambda p: p['questions'].append(copy.deepcopy(p['questions'][0]))),
            ('RESEARCH_METRIC_UNKNOWN', lambda p: p['questions'][0].update(required_metric_refs=['invented'])),
            ('RESEARCH_QUESTION_UNKNOWN', lambda p: p['tool_intents'][0].update(question_ids=['invented'])),
            ('RESEARCH_TOOL_PERIOD_MISMATCH', lambda p: p['tool_intents'][0].update(period_ids=['2025-06-30'])),
            ('RESEARCH_TOOL_TOPIC_MISMATCH', lambda p: p['tool_intents'][0].update(tool='analyze_debt_liquidity')),
            ('RESEARCH_NODE_SCHEMA', lambda p: p['tool_intents'][0].update(tool='shell')),
            ('RESEARCH_DUPLICATE_REFERENCE', lambda p: p['questions'][0]['required_metric_refs'].append(p['questions'][0]['required_metric_refs'][0])),
        ]
        for code, mutate in cases:
            candidate = copy.deepcopy(self.plan)
            mutate(candidate)
            with self.subTest(code=code):
                self.assert_code(code, validate_plan, candidate, self.ctx)

    def test_repeated_tool_signature_and_unplanned_tool_metrics_rejected(self):
        duplicate = copy.deepcopy(self.plan['tool_intents'][0])
        duplicate['intent_id'] = 'second-tool'
        self.plan['tool_intents'].append(duplicate)
        self.assert_code('RESEARCH_DUPLICATE_TOOL_INTENT', validate_plan, self.plan, self.ctx)
        self.plan['tool_intents'].pop()
        self.plan['tool_intents'][0]['metric_refs'] = ['2026-06-30:debt_ratio']
        self.assert_code('RESEARCH_TOOL_UNPLANNED_METRIC', validate_plan, self.plan, self.ctx)

    def test_metric_evidence_pairing_is_exact_not_just_known_reference(self):
        self.findings['facts'][0]['evidence_refs'] = list(self.ctx.subjects['2026-06-30:debt_ratio'].evidence_refs)
        self.assert_code('RESEARCH_EVIDENCE_MISMATCH', validate_findings, self.findings, self.ctx, self.plan)

    def test_findings_cannot_expand_plan_or_duplicate_facts_or_ids(self):
        candidate = copy.deepcopy(self.findings)
        candidate['facts'][0]['metric_refs'] = ['2026-06-30:debt_ratio']
        self.assert_code('RESEARCH_FACT_UNPLANNED', validate_findings, candidate, self.ctx, self.plan)
        candidate = copy.deepcopy(self.findings)
        candidate['facts'].append({**candidate['facts'][0], 'claim_id': 'duplicate-fact'})
        self.assert_code('RESEARCH_DUPLICATE_FACT', validate_findings, candidate, self.ctx, self.plan)
        candidate = copy.deepcopy(self.findings)
        candidate['interpretations'][0]['interpretation_id'] = 'fact-cashflow'
        self.assert_code('RESEARCH_DUPLICATE_ID', validate_findings, candidate, self.ctx, self.plan)

    def test_unknown_support_and_reserved_ids_are_rejected(self):
        self.findings['interpretations'][0]['supports_claim_ids'] = ['invented']
        self.assert_code('RESEARCH_SUPPORT_UNKNOWN', validate_findings, self.findings, self.ctx, self.plan)
        self.findings['facts'][0]['claim_id'] = 'findings'
        self.assert_code('RESEARCH_RESERVED_ID', validate_findings, self.findings, self.ctx, self.plan)

    def test_unknown_metrics_only_support_data_limitation(self):
        from finrun_agent.history_reports import build_evidence
        from finrun_tools.history_metrics import calculate, digest
        data, _, _, metadata, _ = inputs()
        data['periods'][0]['fields']['net_profit'].update(value_decimal=None, missing_reason='absent')
        evidence = build_evidence(data, calculate(data), snapshot_id=metadata['run_id'], input_hash=digest(data))
        self.ctx = ResearchContext.from_evidence(evidence, snapshot_id=evidence['snapshot_id'], input_hash=evidence['input_hash'])
        self.plan['binding'] = self.ctx.binding.model_dump(mode='json')
        self.findings['binding'] = self.ctx.binding.model_dump(mode='json')
        ref = next(key for key, subject in self.ctx.subjects.items() if subject.state == 'unknown')
        self.plan['questions'][0]['required_metric_refs'] = [ref]
        self.plan['tool_intents'] = []
        self.findings['plan_hash'] = document_hash(self.plan)
        self.findings['facts'][0].update(metric_refs=[ref], evidence_refs=list(self.ctx.subjects[ref].evidence_refs))
        self.findings['verification_questions'][0]['related_metric_refs'] = [ref]
        self.assert_code('RESEARCH_INTERPRETATION_UNKNOWN_DATA', validate_findings, self.findings, self.ctx, self.plan)
        self.findings['interpretations'][0]['kind'] = 'data_limitation'
        validate_findings(self.findings, self.ctx, self.plan)

    def test_numeric_literals_in_prose_are_rejected_without_altering_references(self):
        for text in ['经营现金流为999元', '经营现金流为９９９元', '比率为0.5', '期间为2026年']:
            candidate = copy.deepcopy(self.findings)
            candidate['interpretations'][0]['text'] = text
            with self.subTest(text=text):
                self.assert_code('RESEARCH_PROSE_LITERAL_NUMBER', validate_findings, candidate, self.ctx, self.plan)

    def test_upstream_plan_hash_prevents_silent_plan_substitution(self):
        self.plan['questions'][0]['text'] = '修改了研究问题的描述。'
        self.assert_code('RESEARCH_PLAN_HASH_MISMATCH', validate_findings, self.findings, self.ctx, self.plan)

    def test_findings_hash_prevents_reusing_review_after_prose_change(self):
        self.findings['interpretations'][0]['text'] = '更改后的解释即使引用不变也要重新审查。'
        self.assert_code('RESEARCH_FINDINGS_HASH_MISMATCH', validate_review, self.review, self.ctx, self.plan, self.findings)

    def test_review_hash_prevents_reusing_layout_after_review_change(self):
        self.layout['review_hash'] = 'a' * 64
        self.assert_code('RESEARCH_REVIEW_HASH_MISMATCH', validate_layout, self.layout, self.ctx, self.plan, self.findings, self.review)

    def test_review_cannot_accept_unknown_or_unhandled_objects(self):
        self.review['accepted_interpretation_ids'] = ['invented']
        self.assert_code('RESEARCH_REVIEW_UNKNOWN_TARGET', validate_review, self.review, self.ctx, self.plan, self.findings)
        self.review['accepted_interpretation_ids'] = []
        self.assert_code('RESEARCH_REVIEW_INCOMPLETE', validate_review, self.review, self.ctx, self.plan, self.findings)

    def test_review_cannot_accept_and_reject_same_target(self):
        self.review['status'] = 'revise'
        self.review['issues'] = [issue()]
        self.assert_code('RESEARCH_REVIEW_CONTRADICTORY', validate_review, self.review, self.ctx, self.plan, self.findings)

    def test_accepted_interpretation_requires_accepted_support(self):
        self.review['accepted_claim_ids'] = []
        self.review['status'] = 'revise'
        self.review['issues'] = [issue('fact-cashflow')]
        self.assert_code('RESEARCH_REVIEW_UNACCEPTED_SUPPORT', validate_review, self.review, self.ctx, self.plan, self.findings)

    def test_review_status_requires_consistent_issues(self):
        self.review['issues'] = [issue('findings', 'insufficient_coverage')]
        self.assert_code('RESEARCH_REVIEW_NOT_PASSABLE', validate_review, self.review, self.ctx, self.plan, self.findings)
        self.review['status'] = 'revise'
        self.review['issues'] = []
        self.assert_code('RESEARCH_REVIEW_ISSUES_REQUIRED', validate_review, self.review, self.ctx, self.plan, self.findings)

    def test_valid_revision_has_no_layout_permission(self):
        self.review['status'] = 'revise'
        self.review['accepted_interpretation_ids'] = []
        self.review['issues'] = [issue()]
        validate_review(self.review, self.ctx, self.plan, self.findings)
        self.layout['review_hash'] = document_hash(self.review)
        self.assert_code('RESEARCH_REVIEW_NOT_PASSED', validate_layout, self.layout, self.ctx, self.plan, self.findings, self.review)

    def test_writer_rejects_unapproved_ids_omissions_and_duplicate_sections(self):
        candidate = copy.deepcopy(self.layout)
        candidate['sections'][0]['claim_ids'] = ['invented']
        self.assert_code('RESEARCH_LAYOUT_UNAPPROVED_REFERENCE', validate_layout, candidate, self.ctx, self.plan, self.findings, self.review)
        candidate = copy.deepcopy(self.layout)
        candidate['sections'][0]['verification_question_ids'] = []
        self.assert_code('RESEARCH_LAYOUT_INCOMPLETE', validate_layout, candidate, self.ctx, self.plan, self.findings, self.review)
        candidate = copy.deepcopy(self.layout)
        candidate['sections'] *= 2
        self.assert_code('RESEARCH_DUPLICATE_ID', validate_layout, candidate, self.ctx, self.plan, self.findings, self.review)

    def test_invalid_json_duplicate_keys_wrong_versions_and_missing_predecessors(self):
        for raw in ['{"binding":{},"binding":{}}', '{"x":NaN}', '[]', '{"x":1e999}']:
            self.assert_code('RESEARCH_NODE_SCHEMA', validate_plan, raw, self.ctx)
        candidate = copy.deepcopy(self.plan)
        candidate['schema_version'] = 'research-plan.2.0-draft'
        self.assert_code('RESEARCH_NODE_SCHEMA', validate_plan, candidate, self.ctx)
        self.assert_code('RESEARCH_PLAN_REQUIRED', validate_node_output, 'analyst', self.findings, self.ctx)
        self.assert_code('RESEARCH_NODE_UNKNOWN', validate_node_output, 'shell', {}, self.ctx)

    def test_valid_references_are_not_semantic_proof(self):
        # Important limitation: the pure checker does not audit natural-language
        # causality or implicit hypotheses. Reviewer/human checks must catch this.
        self.findings['interpretations'][0]['text'] = '客户回款恶化造成现金流下降。'
        validate_findings(self.findings, self.ctx, self.plan)

    def test_published_schema_matches_models_and_fixtures(self):
        from jsonschema import Draft202012Validator
        schema = shared_schema()
        self.assertEqual(schema, json.loads((ROOT / 'contracts/schemas/research-node.schema.json').read_text(encoding='utf-8')))
        Draft202012Validator.check_schema(schema)
        validator = Draft202012Validator(schema)
        for name in ('plan', 'findings', 'review', 'layout'):
            value = json.loads((ROOT / 'contracts/fixtures' / ('research-' + name + '-synthetic.json')).read_text(encoding='utf-8'))
            validator.validate(value)


if __name__ == '__main__':
    unittest.main()
