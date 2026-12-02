"""2.2 transport/scale regressions using immutable 2.1 frozen data, offline only."""
import copy
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'python'))
from finrun_agent.model import AgentError, DeepSeekModel, ModelConfig, canonical, strict_object
from finrun_agent.research_validation import document_hash
from finrun_agent.research_v22.capacity import REQUEST_BYTES, RESPONSE_BYTES, MAX_OUTPUT_TOKENS
from finrun_agent.research_v22.contracts import shared_schema
from finrun_agent.research_v22.effects import accept_node
from finrun_agent.research_v22.prompts import build_node_request, selected_projection, encode_request
from finrun_agent.research_v22.semantics import semantic_catalog, binding_for
from finrun_agent.research_v22.tools import ResearchToolSession
from finrun_agent.research_v22.validation import compile_plan, validate_findings, validate_review
from finrun_tools.research import execute_request

FIXTURES = ROOT / 'contracts/fixtures/research-2.2-capacity-regressions.json'


def cases():
    return json.loads(FIXTURES.read_text(encoding='utf-8'))['cases']


def setup_case(case, planner=0, *, normalize_prose=False):
    selection = copy.deepcopy(case['planners'][planner]['selection'])
    selection['schema_version'] = 'research-plan-selection.2.2'
    if normalize_prose:
        # Structural scale test only: do not misrepresent changed prose as a raw replay.
        for q in selection['questions']:
            q['text'] = '核对所选指标及来源覆盖。'
        for t in selection['tool_choices']:
            t['reason'] = '核对对应问题所选指标。'
    session = ResearchToolSession.from_snapshot(case['frozen_input'], **selection['binding'])
    return session, selection


class CapacityTests(unittest.TestCase):
    def test_published_schema_matches_models(self):
        stored = json.loads((ROOT / 'contracts/schemas/research-node-2.2.schema.json').read_text())
        self.assertEqual(stored, shared_schema())

    def test_all_six_actual_planner_scopes_batch_without_reference_loss(self):
        for market, case in cases().items():
            for index in range(2):
                with self.subTest(market=market, planner=index):
                    session, selection = setup_case(case, index, normalize_prose=True)
                    plan = compile_plan(selection, session)
                    self.assertLessEqual(len(plan.tool_intents), 32)
                    questions = {q['question_id']: q for q in selection['questions']}
                    for choice in selection['tool_choices']:
                        expected = {r for q in choice['question_ids'] for r in questions[q]['required_metric_refs']}
                        batches = [t for t in plan.tool_intents if t.question_ids == choice['question_ids'] and t.tool == choice['tool']]
                        self.assertEqual(expected, {r for b in batches for r in b.metric_refs})
                        self.assertEqual(len(expected), sum(len(b.metric_refs) for b in batches))
                        self.assertTrue(all(len(b.metric_refs) <= 12 for b in batches))
                    self.assertEqual(plan, compile_plan(selection, session))

    def test_raw_cn_and_hk_numeric_prose_still_rejected(self):
        for market, index in [('CN', 0), ('HK', 1)]:
            session, selection = setup_case(cases()[market], index)
            with self.assertRaisesRegex(AgentError, 'RESEARCH_PROSE_LITERAL_NUMBER'):
                compile_plan(selection, session)

    def test_tool_reason_policy_remains_enforced_after_program_batching(self):
        session, selection = setup_case(cases()['HK'], normalize_prose=True)
        selection['tool_choices'][0]['reason'] = '收入增长百分之20。'
        with self.assertRaisesRegex(AgentError, 'RESEARCH_PROSE_LITERAL_NUMBER'):
            compile_plan(selection, session)

    def test_fixed_effect_schema_resolves_new_plan_and_batch_limit(self):
        from jsonschema import Draft202012Validator
        from referencing import Registry, Resource
        schemas = ROOT / 'contracts/schemas'
        registry = Registry()
        for path in schemas.glob('*.json'):
            value = json.loads(path.read_text(encoding='utf-8'))
            if '$id' in value:
                registry = registry.with_resource(value['$id'], Resource.from_contents(value))
        schema = json.loads((schemas / 'research-effect-request-2.2.schema.json').read_text(encoding='utf-8'))
        validator = Draft202012Validator(schema, registry=registry)
        session, selection = setup_case(cases()['HK'], normalize_prose=True)
        plan = compile_plan(selection, session)
        request = {'schema_version': 'research-effect.2.2', 'tool_name': 'research22_financial_context',
            'call_id': 'controlled', 'input_hash': selection['binding']['input_hash'],
            'analysis_input': cases()['HK']['frozen_input'],
            'report_input': {'binding': selection['binding'], 'plan': plan.model_dump(mode='json'), 'index': 31}}
        validator.validate(request)
        request['report_input']['index'] = 32
        self.assertTrue(list(validator.iter_errors(request)))

    def test_lossless_projection_preserves_all_contexts_and_hashes(self):
        for case in cases().values():
            session, selection = setup_case(case, normalize_prose=True)
            refs = {r for q in selection['questions'] for r in q['required_metric_refs']}
            projected = selected_projection(session, refs)
            restored = {r: {k: v for k, v in cell.items() if k != 'source_context_refs'} |
                {'source_contexts': {d: projected['dependency_catalog'][d] for d in cell['source_context_refs']}}
                for r, cell in projected['semantic_catalog'].items()}
            self.assertEqual(restored, semantic_catalog(session._data, refs))
            self.assertEqual(set(projected['metric_catalog']), refs)

    def test_all_markets_large_analysis_review_and_revision_fit_without_truncation(self):
        for market, case in cases().items():
            with self.subTest(market=market):
                session, selection = setup_case(case, normalize_prose=True)
                plan = compile_plan(selection, session)
                results = [execute_request(r['tool_name'], r) for r in session.prepare_requests(plan)]
                refs = sorted({r for q in plan.questions for r in q.required_metric_refs})
                facts = [{'claim_id': 'fact_' + str(i), 'metric_refs': refs[i:i+8],
                    'evidence_refs': sorted({e for r in refs[i:i+8] for e in session.context.subjects[r].evidence_refs})}
                    for i in range(0, len(refs), 8)]
                findings = {'schema_version': 'research-findings.2.2', 'binding': selection['binding'],
                    'plan_hash': document_hash(plan), 'facts': facts, 'interpretations': [], 'verification_questions': []}
                findings = validate_findings(findings, session, plan)
                review = {'schema_version': 'research-review.2.2', 'binding': selection['binding'],
                    'findings_hash': document_hash(findings), 'status': 'revise',
                    'issues': [{'issue_id': 'coverage_issue', 'target_id': 'findings', 'code': 'insufficient_coverage',
                                'action': 'repair', 'detail': '请核对所选范围。'}],
                    'accepted_claim_ids': [f.claim_id for f in findings.facts], 'accepted_interpretation_ids': [],
                    'accepted_question_ids': [], 'interpretation_checks': []}
                validate_review(review, session, plan, findings)
                for node, extra in [('analyst', {}), ('reviewer', {'findings': findings}),
                    ('analyst', {'findings': findings, 'review': review, 'repair_error': AgentError('RESEARCH_REVIEW_REVISION')})]:
                    request = build_node_request(node, model='deepseek-flash', context=session.context,
                        tool_session=session, plan=plan, tool_results=results, **extra)
                    self.assertLess(len(canonical(request)), REQUEST_BYTES)
                    self.assertEqual(request['max_tokens'], MAX_OUTPUT_TOKENS)

    def test_oversized_request_fails_explicitly_without_silent_slicing(self):
        with self.assertRaisesRegex(AgentError, 'RESEARCH_REQUEST_LIMIT'):
            encode_request('analyst', 'deepseek-flash', {'complete_data': 'x' * REQUEST_BYTES})

    def test_maximum_question_scope_and_full_length_findings_fit_revision(self):
        for case in cases().values():
            session, selection = setup_case(case, normalize_prose=True)
            refs = sorted(session.context.subjects, reverse=True)[:96]
            selection['questions'] = [{'question_id': 'scope_' + str(i), 'topic': 'data_coverage',
                'text': '核' * 400, 'required_metric_refs': refs[i:i+12]} for i in range(0, 96, 12)]
            selection['tool_choices'] = [{'intent_id': 'context', 'question_ids': [q['question_id'] for q in selection['questions']],
                'tool': 'financial_context', 'reason': '核' * 400}]
            plan = compile_plan(selection, session)
            results = [execute_request(r['tool_name'], r) for r in session.prepare_requests(plan)]
            facts = [{'claim_id': 'fact_' + str(i), 'metric_refs': refs[i:i+8],
                'evidence_refs': sorted({e for r in refs[i:i+8] for e in session.context.subjects[r].evidence_refs})}
                for i in range(0, 96, 8)]
            catalog = semantic_catalog(session._data, refs)
            findings = {'schema_version': 'research-findings.2.2', 'binding': selection['binding'],
                'plan_hash': document_hash(plan), 'facts': facts,
                'interpretations': [{'interpretation_id': 'limit_' + str(i), 'kind': 'data_limitation',
                    'usage': 'data_limitation', 'supports_claim_ids': [f['claim_id']],
                    'metric_bindings': [binding_for(r, catalog) for r in f['metric_refs']], 'text': '核' * 800,
                    'limitations': ['核' * 400 for _ in range(8)]} for i, f in enumerate(facts[:8])],
                'verification_questions': [{'question_id': 'verify_' + str(i), 'related_metric_refs': f['metric_refs'],
                    'text': '核' * 400, 'missing_evidence': ['operating_context_not_in_current_data']}
                    for i, f in enumerate(facts[:8])]}
            findings = validate_findings(findings, session, plan)
            review = {'schema_version': 'research-review.2.2', 'binding': selection['binding'],
                'findings_hash': document_hash(findings), 'status': 'revise',
                'issues': [{'issue_id': 'coverage_issue', 'target_id': 'findings', 'code': 'insufficient_coverage',
                            'action': 'repair', 'detail': '核' * 400}],
                'accepted_claim_ids': [f.claim_id for f in findings.facts],
                'accepted_interpretation_ids': [i.interpretation_id for i in findings.interpretations],
                'accepted_question_ids': [q.question_id for q in findings.verification_questions],
                'interpretation_checks': [{'interpretation_id': i.interpretation_id,
                    'metric_bindings': [b.model_dump(mode='json') for b in i.metric_bindings],
                    'formula_period': 'pass', 'comparability': 'not_applicable', 'evidence_support': 'pass',
                    'limitations': 'pass', 'no_hypothesis': 'pass', 'rationale': '核' * 400}
                    for i in findings.interpretations]}
            request = build_node_request('analyst', model='deepseek-flash', context=session.context,
                tool_session=session, plan=plan, findings=findings, review=review, tool_results=results,
                repair_error=AgentError('RESEARCH_REVIEW_REVISION'))
            self.assertLess(len(canonical(request)), REQUEST_BYTES)
            self.assertEqual(len(plan.tool_intents), 8)

    def test_large_json_parser_is_explicitly_versioned_and_rejects_duplicates(self):
        raw = json.dumps({'text': 'x' * (150 * 1024)})
        with self.assertRaises(AgentError):
            strict_object(raw)
        self.assertEqual(len(strict_object(raw, max_bytes=RESPONSE_BYTES)['text']), 150 * 1024)
        with self.assertRaises(AgentError):
            strict_object('{"a":1,"a":2}', max_bytes=RESPONSE_BYTES)

    def test_truncated_output_returns_specific_non_retryable_reason(self):
        session, selection = setup_case(cases()['HK'])
        result = accept_node(session, {'node': 'planner', 'documents': {}, 'tool_results': [],
            'response': {'model': 'controlled', 'message': {'role': 'assistant', 'content': '{'},
                         'finish_reason': 'length', 'usage': None}, 'provenance': {}})
        self.assertFalse(result['accepted'])
        self.assertEqual(result['error_code'], 'RESEARCH_MODEL_TRUNCATED')


class SDKCapacityTests(unittest.IsolatedAsyncioTestCase):
    async def test_actual_sdk_projection_accepts_large_reply_only_for_new_profile(self):
        message = {'role': 'assistant', 'content': '测' * (150 * 1024)}
        completion = SimpleNamespace(model='controlled', usage=None, choices=[SimpleNamespace(
            finish_reason='stop', message=SimpleNamespace(model_dump=lambda **kw: message))])
        for expanded in (False, True):
            config = ModelConfig('controlled-not-user-key', request_bytes=REQUEST_BYTES if expanded else 128 * 1024,
                response_bytes=RESPONSE_BYTES if expanded else 128 * 1024, timeout_seconds=180 if expanded else 45)
            model = DeepSeekModel(config)
            try:
                self.assertEqual(model._client.max_retries, 0)
                with patch.object(model._client.chat.completions, 'create', new=AsyncMock(return_value=completion)) as create:
                    request = {'model': 'deepseek-flash', 'stream': False, 'messages': []}
                    if expanded:
                        result = await model.complete(request)
                        self.assertEqual(result['message'], message)
                    else:
                        with self.assertRaisesRegex(AgentError, 'MODEL_OUTPUT_LIMIT'):
                            await model.complete(request)
                    self.assertEqual(create.await_count, 1)
            finally:
                await model.close()


if __name__ == '__main__':
    unittest.main()
