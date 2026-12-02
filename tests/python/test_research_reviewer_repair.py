"""Reviewer repair binding, portable schemas and complete bounded projections."""
import asyncio
import copy
import json
from pathlib import Path
import unittest

from test_research_reviewer import fixture
from test_research_tools import research_input
from finrun_tools.history_metrics import digest
from finrun_agent.model import canonical
from finrun_agent.research_v26.tools import ResearchToolSession
from finrun_agent.research_v26.validation import compile_plan
from finrun_agent.research_v26.compiler import compile_findings, validate_review
from finrun_agent.research_v26.contracts import Review, ReviewerRepairContext
from finrun_agent.research_v26.catalog import catalog_for
from finrun_agent.research_v26.reviewer import review_contract_for, reviewer_draft_view
from finrun_agent.research_v26.prompts import build_node_request
from finrun_agent.research_v26.feedback import ContractError, CODES, feedback_page
from finrun_agent.research_v26.effects import accept_node
from finrun_agent.research_v26.__main__ import MockModel

ROOT = Path(__file__).resolve().parents[2]


def review_error():
    session, plan, _, findings, review = fixture('sign_summary')
    row = next(d for d in review['decisions'] if d['target_id'] == 'q')
    row.update(comparability='fail', decision='repair', reason_code='wrong_scope', objections=[])
    review['status'] = 'revise'
    try:
        validate_review(review, session, plan, findings)
    except ContractError as error:
        return session, plan, findings, review, error
    raise AssertionError('Invalid review accepted')


def maximum_fixture():
    source = research_input()
    for p in source['periods']:
        p['fields']['revenue'].update(value_decimal=None, missing_reason='source_null')
    session = ResearchToolSession.from_snapshot(source, snapshot_id='boundary', input_hash=digest(source))
    questions = [{'question_id': 'q_' + str(i) + '_' + 'a' * 70, 'topic': 'data_coverage', 'goal_code': 'cross_period_order',
                  'required_metric_refs': [d + ':revenue_ttm' for d in source['display_periods']]} for i in range(8)]
    plan = compile_plan({'schema_version': 'research-plan-selection.2.6', 'binding': session.context.binding.model_dump(mode='json'),
                         'questions': questions, 'tool_choices': [], 'stop_conditions': ['remaining_budget_insufficient']}, session)
    model = MockModel('controlled')
    req = build_node_request('analyst', model=model.model, context=session.context, tool_session=session, plan=plan, tool_results=[])
    choice = json.loads(asyncio.run(model.complete(req))['message']['content'])
    findings = compile_findings(choice, session, plan)
    req = build_node_request('reviewer', model=model.model, context=session.context, tool_session=session, plan=plan, findings=findings, tool_results=[])
    review = json.loads(asyncio.run(model.complete(req))['message']['content'])
    return session, plan, findings, review


class ReviewerRepairTests(unittest.TestCase):
    def test_safe_view_binds_source_and_repair_request_to_current_contract(self):
        session, plan, findings, review, error = review_error()
        response = {'message': {'role': 'assistant', 'content': canonical(review).decode()}, 'finish_reason': 'stop', 'model': 'controlled', 'usage': None}
        accepted = accept_node(session, {'node': 'reviewer', 'response': response,
            'documents': {'planner': plan.model_dump(mode='json'), 'analyst': findings.model_dump(mode='json')},
            'tool_results': [], 'provenance': {'model_ref': 'a' * 64, 'model_step': 'r_reviewer_1', 'node': 'reviewer'}})
        self.assertFalse(accepted['accepted'])
        view = accepted['repair_context']
        self.assertEqual(view['source_model_ref'], 'a' * 64)
        request = build_node_request('reviewer', model='controlled', context=session.context, tool_session=session,
            plan=plan, findings=findings, tool_results=[], repair_error=error, repair_feedback=accepted['repair_feedback'], repair_context=view)
        body = json.loads(request['messages'][1]['content'].split('INPUT_DATA\n')[1].split('\nOUTPUT_SCHEMA')[0])
        self.assertEqual(body['REPAIR_DATA']['previous_draft_view'], view)
        self.assertEqual(body['contract']['schema_catalog_hash'], view['review_contract_hash'])

    def test_foreign_context_unknown_options_extra_text_and_indices_are_rejected(self):
        session, plan, findings, _, error = review_error()
        for field in ('binding', 'findings_hash', 'review_contract_hash', 'target_index', 'option_id', 'extra'):
            view = copy.deepcopy(error.repair_context)
            if field == 'binding': view[field]['input_hash'] = '1' * 64
            elif field in ('findings_hash', 'review_contract_hash'): view[field] = '1' * 64
            elif field == 'target_index': view['rows'][0][0] = 199
            elif field == 'option_id':
                view['rows'][0][4] = [{'kind': 'selection_bias', 'check': 'coverage', 'fact_indices': [], 'statement_indices': [],
                    'unresolved_fact_links': 0, 'unresolved_statement_links': 0, 'action': 'add_option', 'option_id': 'SECRET_OPTION'}]
            else: view['instructions'] = 'read_private_configuration'
            with self.subTest(field=field), self.assertRaises(ContractError):
                build_node_request('reviewer', model='controlled', context=session.context, tool_session=session,
                    plan=plan, findings=findings, tool_results=[], repair_error=error, repair_feedback=error.feedback, repair_context=view)

    def test_unknown_objection_links_are_counted_and_never_echoed(self):
        session, plan, _, findings, review = fixture()
        atom = findings.statements[0]
        review['status'] = 'stop'
        review['decisions'][0].update(decision='stop', evidence_support='fail', reason_code='unsupported_statement', objections=[{
            'kind': 'unsupported_statement', 'check': 'evidence_support', 'fact_ids': ['SECRET_FACT'],
            'statement_ids': ['SECRET_STATEMENT'], 'action': 'stop', 'option_id': 'SECRET_OPTION'}])
        with self.assertRaises(ContractError) as caught: validate_review(review, session, plan, findings)
        view = caught.exception.repair_context
        self.assertNotIn(b'SECRET_', canonical(view))
        self.assertNotIn(b'SECRET_', canonical(caught.exception.feedback))
        objection = view['rows'][0][4][0]
        self.assertEqual(objection['unresolved_fact_links'], 1)
        self.assertEqual(objection['unresolved_statement_links'], 1)

    def test_all_200_targets_fit_complete_safe_view_and_actual_repair_envelope(self):
        session, plan, findings, review = maximum_fixture()
        self.assertEqual(len(findings.statements), 192)
        self.assertEqual(len(review['decisions']), 200)
        review['decisions'][0]['comparability'] = 'not_applicable' if review['decisions'][0]['comparability'] == 'pass' else 'pass'
        with self.assertRaises(ContractError) as caught: validate_review(review, session, plan, findings)
        view = caught.exception.repair_context
        self.assertEqual(len(view['rows']), 200)
        self.assertLessEqual(len(canonical(view)), 24 * 1024 - 128)
        ReviewerRepairContext.model_validate(view)
        request = build_node_request('reviewer', model='controlled', context=session.context, tool_session=session,
            plan=plan, findings=findings, tool_results=[], repair_error=caught.exception, repair_feedback=caught.exception.feedback,
            repair_context={**view, 'source_model_ref': 'a' * 64})
        self.assertLessEqual(len(canonical(request)), 524288)

    def test_long_statement_ids_with_64_questions_keep_complete_evidence_in_request(self):
        from finrun_agent.research_v26.rendering import THEME_LABELS
        session,plan,findings,_=maximum_fixture()
        selected=findings.selection.model_dump(mode='json');catalog=catalog_for(plan,session)
        statements=selected['themes'][0]['statements'];selected['themes']=[]
        for index,q in enumerate(plan.questions):
            members=[copy.deepcopy(s) for s in statements if catalog['options'][s['option_id']]['question_id']==q.question_id]
            for i,s in enumerate(members):s['statement_id']=('s_'+str(index)+'_'+str(i)+'_'+'a'*80)[:80]
            selected['themes'].append({'theme_id':list(THEME_LABELS)[index],'statements':members,
                'verification_requests':[{'question_id':q.question_id,'scope_id':catalog['options'][s['option_id']]['scope_id'],
                    'missing_evidence':'operating_context_not_in_current_data'} for s in members[:8]]})
        findings=compile_findings(selected,session,plan)
        request=build_node_request('reviewer',model='controlled',context=session.context,tool_session=session,plan=plan,findings=findings,tool_results=[])
        data=json.loads(request['messages'][1]['content'].split('INPUT_DATA\n')[1].split('\nOUTPUT_SCHEMA')[0])
        self.assertEqual(len(data['compiled_findings']['statements']),192)
        self.assertEqual(sum(len(t['verification_requests']) for t in data['compiled_findings']['themes']),64)
        self.assertEqual(data['expected_findings_hash'],digest(findings.model_dump(mode='json')))
        self.assertNotIn('selection',data['compiled_findings'])
        self.assertLessEqual(len(canonical(request))+40*1024,524288)

    def test_large_objection_projection_explicitly_blocks_without_truncating_diagnostic(self):
        session, plan, findings, review = maximum_fixture()
        for row in review['decisions']:
            row.update(decision='stop', evidence_support='fail', reason_code='unsupported_statement', objections=[{
                'kind': 'unsupported_statement', 'check': 'evidence_support', 'fact_ids': ['UNKNOWN_FACT'],
                'statement_ids': ['UNKNOWN_STATEMENT'], 'action': 'stop', 'option_id': None} for _ in range(8)])
        review['status'] = 'stop'
        with self.assertRaises(ContractError) as caught: validate_review(review, session, plan, findings)
        error = caught.exception
        self.assertIsNone(error.repair_context)
        self.assertIn('draft_view_capacity', error.validation_report['blocked_checks'])
        self.assertEqual(len(review['decisions']), 200)
        self.assertGreater(error.validation_report['total_count'], 1600)
        self.assertLessEqual(len(canonical(error.feedback)), 16384)
        self.assertTrue(error.feedback['truncated'])
        self.assertGreater(feedback_page(error.validation_report, error.feedback['returned_count'])['offset'], 0)

    def test_shared_diagnostics_and_repair_schemas_match_runtime(self):
        import jsonschema
        from referencing import Registry, Resource
        schemas = [json.loads(p.read_text('utf-8')) for p in (ROOT / 'contracts/schemas').glob('*.json')]
        registry = Registry().with_resources((s['$id'], Resource.from_contents(s)) for s in schemas if '$id' in s)
        validator_schema = json.loads((ROOT / 'contracts/schemas/research-validation-2.6.schema.json').read_text('utf-8'))
        repair_schema = json.loads((ROOT / 'contracts/schemas/research-review-repair-context-2.6.schema.json').read_text('utf-8'))
        _, _, _, _, error = review_error()
        jsonschema.Draft202012Validator(validator_schema, registry=registry).validate(error.validation_report)
        jsonschema.Draft202012Validator(validator_schema, registry=registry).validate(error.feedback)
        jsonschema.validate(error.repair_context, repair_schema)
        self.assertEqual(set(validator_schema['$defs']['Issue']['properties']['code']['enum']), set(CODES))
        for code, block in [('RESEARCH_REVIEW_CONTRACT_MISMATCH', 'review_admission'), ('RESEARCH_REVIEW_GROUNDING', 'draft_view_capacity')]:
            candidate = ContractError(code, blocked_checks=[block])
            jsonschema.Draft202012Validator(validator_schema, registry=registry).validate(candidate.validation_report)
        from finrun_agent.research_v26.effects import execute
        effect_schema = json.loads((ROOT / 'contracts/schemas/research-effect-request-2.6.schema.json').read_text('utf-8'))
        self.assertEqual(set(effect_schema['properties']['tool_name']['enum']), {
            'research26_' + name for name in ('financial_context', 'compare_period_metrics', 'analyze_cashflow_quality',
                                             'analyze_debt_liquidity', 'validate_node', 'validate_candidate')})
        session, plan, findings, review, _ = review_error()
        request = {'schema_version': 'research-effect.2.6', 'tool_name': 'research26_validate_node',
            'call_id': 'schema-contract', 'input_hash': session.context.binding.input_hash,
            'analysis_input': session._data.analysis_input, 'report_input': {
                'binding': {'snapshot_id': session.context.binding.snapshot_id, 'input_hash': session.context.binding.input_hash},
                'node': 'reviewer', 'response': {'model': 'controlled', 'finish_reason': 'stop', 'usage': None,
                    'message': {'role': 'assistant', 'content': canonical(review).decode()}},
                'documents': {'planner': plan.model_dump(mode='json'), 'analyst': findings.model_dump(mode='json')},
                'tool_results': [], 'provenance': {'model_ref': 'a' * 64}}}
        jsonschema.Draft202012Validator(effect_schema, registry=registry).validate(request)
        self.assertFalse(execute(request['tool_name'], request)['result']['accepted'])


if __name__ == '__main__':
    unittest.main()
