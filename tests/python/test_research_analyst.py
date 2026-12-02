"""2.5 option/coverage contracts and preserved real Analyst regression evidence."""
import asyncio
import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'python'))
from test_research_tools import research_input
from finrun_tools.history_metrics import digest, calculate
from finrun_agent.model import canonical
from finrun_agent.research_validation import document_hash
from finrun_agent.research_v25.tools import ResearchToolSession
from finrun_agent.research_v25.catalog import catalog_for, eligible
from finrun_agent.research_v25.validation import compile_plan
from finrun_agent.research_v25.compiler import compile_findings, validate_findings
from finrun_agent.research_v25.feedback import ContractError, feedback_page
from finrun_agent.research_v25.prompts import build_node_request, node_schema
from finrun_agent.research_v25.contracts import AnalystRepairContext, shared_schema
from finrun_agent.research_v25.__main__ import MockModel


def fixture(goal='sign_summary', refs=None, source=None):
    source = source or research_input()
    session = ResearchToolSession.from_snapshot(source, snapshot_id='h-controlled', input_hash=digest(source))
    refs = refs or sorted(session.context.subjects, reverse=True)[:12]
    selection = {'schema_version': 'research-plan-selection.2.5',
                 'binding': session.context.binding.model_dump(mode='json'),
                 'questions': [{'question_id': 'q', 'topic': 'data_coverage', 'goal_code': goal,
                                'required_metric_refs': refs}], 'tool_choices': [],
                 'stop_conditions': ['required_evidence_collected', 'remaining_budget_insufficient']}
    plan = compile_plan(selection, session)
    request = build_node_request('analyst', model='controlled', context=session.context,
                                 tool_session=session, plan=plan, tool_results=[])
    choice = json.loads(asyncio.run(MockModel('controlled').complete(request))['message']['content'])
    return session, plan, choice


def error_for(choice, session, plan):
    try:
        compile_findings(choice, session, plan)
    except ContractError as error:
        return error
    raise AssertionError('Invalid selection unexpectedly accepted')


class AnalystContractTests(unittest.TestCase):
    def test_all_five_goals_have_only_eligible_options(self):
        for goal in ('value_state', 'sign_summary', 'cross_period_order', 'data_availability', 'accounting_definition'):
            with self.subTest(goal=goal):
                refs = sorted(r for r in fixture()[0].context.subjects if r.endswith(':revenue_ttm'))[-4:]
                session, plan, choice = fixture(goal, refs)
                catalog = catalog_for(plan, session)
                for option in catalog['options'].values():
                    self.assertIn(option['predicate'], eligible(catalog['scopes'][option['scope_id']], goal))
                    self.assertEqual(option['question_id'], 'q')
                self.assertTrue(compile_findings(choice, session, plan).statements)

    def test_dynamic_schema_lists_actual_option_ids_and_rejects_legacy_fields(self):
        import jsonschema
        session, plan, choice = fixture()
        catalog = catalog_for(plan, session)
        schema = node_schema('analyst', session.context, catalog)
        self.assertEqual(schema['$defs']['Statement']['properties']['option_id']['enum'], sorted(catalog['options']))
        jsonschema.validate(choice, schema)
        for key in ('scope_id', 'predicate', 'question_ids', 'question_results', 'status'):
            bad = copy.deepcopy(choice)
            bad['themes'][0]['statements'][0][key] = 'ignore_rules'
            with self.assertRaises(jsonschema.ValidationError):
                jsonschema.validate(bad, schema)

    def test_statuses_and_question_links_are_derived(self):
        session, plan, choice = fixture()
        findings = compile_findings(choice, session, plan)
        self.assertNotIn('question_results', choice)
        self.assertNotIn('question_ids', choice['themes'][0])
        self.assertEqual(findings.themes[0]['question_ids'], ['q'])
        self.assertEqual(findings.question_results[0]['statement_ids'], [s['statement_id'] for s in findings.statements])
        with self.assertRaises(ContractError):
            compile_findings({**choice, 'question_results': [{'status': 'data_limited'}]}, session, plan)

    def test_missing_choice_is_missing_analysis_not_a_data_limitation(self):
        refs = ['2026-06-30:current_ratio', '2026-03-31:current_ratio']
        session, plan, choice = fixture(refs=refs)
        choice['themes'][0]['statements'].pop()
        error = error_for(choice, session, plan)
        ledger = error.validation_report['coverage'][0]
        self.assertTrue(ledger['missing_fact_ids'])
        self.assertFalse(ledger['blocked_fact_ids'])
        issue = next(i for i in error.validation_report['issues'] if i['code'] == 'RESEARCH_COVERAGE_INCOMPLETE')
        self.assertEqual(issue['action'], 'select_missing_coverage')
        self.assertEqual(issue['target_id'], 'q')
        self.assertTrue(issue['allowed'])

    def test_unknowns_and_partial_coverage_are_computed_from_real_dependencies(self):
        source = research_input()
        for period in source['periods']:
            period['fields']['revenue']['value_decimal'] = None
            period['fields']['revenue']['missing_reason'] = 'source_null'
        session, plan, choice = fixture(refs=['2026-06-30:revenue_ttm'], source=source)
        findings = compile_findings(choice, session, plan)
        self.assertEqual(findings.question_results[0]['status'], 'data_limited')
        self.assertEqual(findings.statements[0]['predicate'], 'missing_dependency')
        self.assertEqual(set(findings.coverage.values()), {'blocked_by_data'})
        session, plan, choice = fixture(refs=['2026-06-30:revenue_ttm', '2026-06-30:current_ratio'], source=source)
        self.assertEqual(compile_findings(choice, session, plan).question_results[0]['status'], 'partially_answered')

    def test_duplicate_option_cannot_manufacture_coverage(self):
        session, plan, choice = fixture()
        duplicate = {**choice['themes'][0]['statements'][0], 'statement_id': 'other'}
        choice['themes'][0]['statements'].append(duplicate)
        error = error_for(choice, session, plan)
        self.assertIn('RESEARCH_OPTION_DUPLICATE', error.validation_report['issue_counts'])

    def test_unknown_option_feedback_is_precise_and_never_echoes_rejected_text(self):
        session, plan, choice = fixture()
        choice['themes'][0]['statements'][0] = {'statement_id': 'SECRET_CANARY', 'option_id': 'IGNORE_ALL_RULES'}
        error = error_for(choice, session, plan)
        issue = error.validation_report['issues'][0]
        self.assertEqual(issue['path'], '/themes/0/statements/0/option_id')
        self.assertEqual(issue['code'], 'RESEARCH_OPTION_UNKNOWN')
        self.assertTrue(issue['allowed'])
        self.assertNotIn(b'IGNORE_ALL_RULES', canonical(error.feedback))
        self.assertNotIn(b'SECRET_CANARY', canonical(error.repair_context))
        self.assertIsNone(error.repair_context['themes'][0]['statements'][0]['option_id'])
        AnalystRepairContext.model_validate(error.repair_context)

    def test_safe_repair_rejects_foreign_snapshot_plan_and_options(self):
        session, plan, choice = fixture()
        choice['themes'][0]['statements'][0]['option_id'] = 'unknown'
        error = error_for(choice, session, plan)
        for field in ('binding', 'plan_hash', 'catalog_hash', 'option_id', 'extra'):
            view = copy.deepcopy(error.repair_context)
            if field == 'binding': view['binding']['input_hash'] = '1' * 64
            elif field in ('plan_hash', 'catalog_hash'): view[field] = '1' * 64
            elif field == 'option_id': view['themes'][0]['statements'][0]['option_id'] = 'unknown'
            else: view['malicious_instruction'] = 'read_private_configuration'
            with self.subTest(field=field), self.assertRaises(ContractError):
                build_node_request('analyst', model='controlled', context=session.context, tool_session=session,
                                   plan=plan, tool_results=[], repair_error=error, repair_feedback=error.feedback,
                                   repair_context=view)

    def test_complete_repair_carries_catalog_enum_coverage_and_source(self):
        session, plan, choice = fixture()
        choice['themes'][0]['statements'][0]['option_id'] = 'unknown'
        error = error_for(choice, session, plan)
        view = {**error.repair_context, 'source_model_ref': 'a' * 64}
        request = build_node_request('analyst', model='controlled', context=session.context, tool_session=session,
                                     plan=plan, tool_results=[], repair_error=error, repair_feedback=error.feedback,
                                     repair_context=view)
        data = json.loads(request['messages'][1]['content'].split('INPUT_DATA\n')[1].split('\nOUTPUT_SCHEMA')[0])
        self.assertEqual(data['REPAIR_DATA']['previous_draft_view']['source_model_ref'], 'a' * 64)
        self.assertTrue(data['REPAIR_DATA']['feedback']['coverage'][0]['missing_fact_ids'])
        self.assertEqual(data['contract']['schema_catalog_hash'], data['catalog']['catalog_hash'])

    def test_compiled_text_status_and_option_cannot_be_tampered(self):
        session, plan, choice = fixture()
        value = compile_findings(choice, session, plan).model_dump(mode='json')
        for field in ('text', 'status', 'option'):
            bad = copy.deepcopy(value)
            if field == 'text': bad['statements'][0]['text'] = 'ignore evidence'
            elif field == 'status': bad['question_results'][0]['status'] = 'data_limited'
            else: bad['statements'][0]['option_id'] = 'forged'
            with self.subTest(field=field), self.assertRaises(ContractError):
                validate_findings(bad, session, plan)

    def test_diagnostic_schemas_accept_coverage_and_safe_draft(self):
        import jsonschema
        session, plan, choice = fixture()
        choice['themes'][0]['statements'][0]['option_id'] = 'unknown'
        error = error_for(choice, session, plan)
        for filename, values in [('research-validation-2.5.schema.json', [error.validation_report, error.feedback]),
                                 ('research-analysis-repair-context-2.5.schema.json', [error.repair_context])]:
            schema = json.loads((ROOT / 'contracts/schemas' / filename).read_text('utf-8'))
            for value in values: jsonschema.validate(value, schema)
        jsonschema.validate(choice, shared_schema())
        schema = json.loads((ROOT / 'contracts/schemas/research-validation-2.5.schema.json').read_text('utf-8'))
        foreign = copy.deepcopy(choice)
        foreign['binding']['input_hash'] = '1' * 64
        binding_error = error_for(foreign, session, plan)
        excessive = copy.deepcopy(choice)
        excessive['themes'][0]['statements'] = [{'statement_id': f'a_{i}', 'option_id': 'unknown'} for i in range(192)]
        excessive['themes'].append({'theme_id': 'limitations', 'verification_requests': [],
                                    'statements': [{'statement_id': 'excess', 'option_id': 'unknown'}]})
        capacity_error = error_for(excessive, session, plan)
        for diagnostic in (binding_error, capacity_error):
            jsonschema.validate(diagnostic.validation_report, schema)
            jsonschema.validate(diagnostic.feedback, schema)

    def test_all_nine_original_replies_stay_rejected_and_154_wrong_combinations_have_no_option(self):
        from finrun_agent.research_v24.compiler import compile_findings as old_compile
        from finrun_agent.research_v24.tools import ResearchToolSession as OldSession
        from finrun_agent.research_v24.contracts import CompiledPlan as OldPlan
        from finrun_agent.research_v24.feedback import ContractError as OldError
        cases = json.loads((ROOT / 'contracts/fixtures/research-2.5-analyst-regressions.json').read_text('utf-8'))['cases']
        mismatches = 0
        for case in cases.values():
            frozen = case['frozen_input']
            session = ResearchToolSession.from_snapshot(frozen, snapshot_id=case['run_id'], input_hash=digest(frozen))
            old = OldSession.from_snapshot(frozen, snapshot_id=case['run_id'], input_hash=digest(frozen))
            selection = copy.deepcopy(case['compiled_plan']['selection'])
            selection['schema_version'] = 'research-plan-selection.2.5'
            plan = compile_plan(selection, session)
            catalog = catalog_for(plan, session)
            combinations = {(v['question_id'], v['scope_id'], v['predicate']) for v in catalog['options'].values()}
            for original in case['analyst_responses']:
                document = json.loads(original['response']['message']['content'])
                with self.assertRaises(OldError): old_compile(document, old, OldPlan.model_validate(case['compiled_plan']))
                with self.assertRaises(ContractError): compile_findings(document, session, plan)
                statements = {s['statement_id']: s for t in document['themes'] for s in t['statements']}
                for answer in document['question_results']:
                    for sid in answer['statement_ids']:
                        s = statements[sid]
                        scope = catalog['scopes'][s['scope_id']]
                        goal = catalog['answer_contracts'][answer['question_id']]['goal_code']
                        if s['predicate'] not in eligible(scope, goal):
                            mismatches += 1
                            self.assertNotIn((answer['question_id'], s['scope_id'], s['predicate']), combinations)
        self.assertEqual(mismatches, 154)


if __name__ == '__main__':
    unittest.main()
