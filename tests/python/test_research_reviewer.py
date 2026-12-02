"""Grounded 2.6 review contracts and exact original 2.5 regressions."""
import asyncio
import copy
import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'python'))
from test_research_tools import research_input
from finrun_tools.history_metrics import digest
from finrun_agent.model import canonical
from finrun_agent.research_v26.tools import ResearchToolSession
from finrun_agent.research_v26.catalog import catalog_for
from finrun_agent.research_v26.validation import compile_plan
from finrun_agent.research_v26.compiler import compile_findings, validate_review
from finrun_agent.research_v26.contracts import ReviewerRepairContext
from finrun_agent.research_v26.feedback import ContractError
from finrun_agent.research_v26.prompts import build_node_request, node_schema
from finrun_agent.research_v26.reviewer import review_contract_for, verify_revision_changed, semantic_findings_hash
from finrun_agent.research_v26.__main__ import MockModel


def fixture(goal='cross_period_order', refs=None, source=None, minimal=False):
    source = source or research_input()
    session = ResearchToolSession.from_snapshot(source, snapshot_id='h-controlled', input_hash=digest(source))
    refs = refs or sorted(r for r in session.context.subjects if r.endswith(':current_ratio'))[-4:]
    selection = {'schema_version': 'research-plan-selection.2.6', 'binding': session.context.binding.model_dump(mode='json'),
        'questions': [{'question_id': 'q', 'topic': 'data_coverage', 'goal_code': goal, 'required_metric_refs': refs}],
        'tool_choices': [], 'stop_conditions': ['required_evidence_collected', 'remaining_budget_insufficient']}
    plan = compile_plan(selection, session)
    req = build_node_request('analyst', model='controlled', context=session.context, tool_session=session, plan=plan, tool_results=[])
    choice = json.loads(asyncio.run(MockModel('controlled').complete(req))['message']['content'])
    if minimal:
        # Four sorted periods: adjacent comparisons suffice for fact coverage;
        # the endpoint relationship remains a valid, independently selectable focus.
        choice['themes'][0]['statements'].pop()
    findings = compile_findings(choice, session, plan)
    req = build_node_request('reviewer', model='controlled', context=session.context, tool_session=session,
                             plan=plan, findings=findings, tool_results=[])
    review = json.loads(asyncio.run(MockModel('controlled').complete(req))['message']['content'])
    return session, plan, choice, findings, review


def addition_review(session, plan, findings, review):
    value = copy.deepcopy(review)
    contract = review_contract_for(findings, catalog_for(plan, session))
    oid = contract['targets']['q']['allowed_addition_option_ids'][0]
    option = contract['addition_options'][oid]
    decision = next(d for d in value['decisions'] if d['target_id'] == 'q')
    decision.update(decision='repair', coverage='fail', reason_code='selection_bias', objections=[{
        'kind': 'selection_bias', 'check': 'coverage', 'fact_ids': option['fact_ids'], 'statement_ids': [],
        'action': 'add_option', 'option_id': oid}])
    value['status'] = 'revise'
    return value, oid


class ReviewerContractTests(unittest.TestCase):
    def test_original_25_replies_and_admission_outcomes_are_preserved_exactly(self):
        from finrun_agent.research_v25.tools import ResearchToolSession as OldSession
        from finrun_agent.research_v25.contracts import CompiledPlan
        from finrun_agent.research_v25.compiler import compile_findings as old_findings, validate_review as old_review
        fixture = json.loads((ROOT / 'contracts/fixtures/research-2.6-reviewer-regressions.json').read_text('utf-8'))
        originals = json.loads((ROOT / 'contracts/fixtures/research-2.6-reviewer-artifacts.json').read_text('utf-8'))
        if (ROOT / fixture['source_manifest']).exists():
            self.assertEqual(hashlib.sha256((ROOT / fixture['source_manifest']).read_bytes()).hexdigest(), fixture['source_manifest_sha256'])
        self.assertEqual(fixture['budget']['runs'], 3)
        replays = 0
        for case in fixture['cases'].values():
            session = OldSession.from_snapshot(case['frozen'], snapshot_id=case['run_id'], input_hash=digest(case['frozen']))
            plan, findings = None, None
            replies = {r['step']: r for r in case['model_responses']}
            compiled_hashes = []
            for admission in case['admissions']:
                step, expected = admission['step'], admission['value']
                raw = replies[step.replace('r_accept_', 'r_', 1)]
                encoded = originals[raw['artifact_ref']].encode('utf-8')
                self.assertEqual(hashlib.sha256(encoded).hexdigest(), raw['artifact_ref'])
                self.assertEqual(json.loads(encoded), raw['value'])
                if 'planner' in step:
                    plan = CompiledPlan.model_validate(expected['document'])
                    continue
                doc = json.loads(raw['value']['message']['content'])
                try:
                    checked = old_findings(doc, session, plan) if 'analyst' in step else old_review(doc, session, plan, findings)
                    self.assertTrue(expected['accepted'])
                    self.assertEqual(checked.model_dump(mode='json'), expected['document'])
                    if 'analyst' in step:
                        findings = checked
                        compiled_hashes.append(digest(checked.model_dump(mode='json')))
                except ContractError:
                    self.fail('Version-specific old ContractError must be caught independently')
                except Exception as exc:
                    self.assertFalse(expected['accepted'])
                    self.assertEqual(exc.code, expected['error_code'])
                    self.assertEqual(exc.validation_report, expected['validation_report'])
                replays += 1
            if case['run_id'] != fixture['cases']['US']['run_id']:
                self.assertEqual(compiled_hashes[0], compiled_hashes[1])
        self.assertEqual(replays, 13)

    def test_noncomparison_question_with_comparison_limits_has_explicit_applicability(self):
        session, plan, _, findings, review = fixture('sign_summary')
        contract = review_contract_for(findings, catalog_for(plan, session))
        self.assertEqual(contract['targets']['q']['allowed_checks']['comparability'], ['not_applicable'])
        bad = copy.deepcopy(review)
        row = next(d for d in bad['decisions'] if d['target_id'] == 'q')
        row['comparability'] = 'fail'
        with self.assertRaises(ContractError) as caught:
            validate_review(bad, session, plan, findings)
        error = next(i for i in caught.exception.validation_report['issues'] if i['path'].endswith('/comparability'))
        self.assertEqual(error['allowed'], ['not_applicable'])
        self.assertIn('/allowed_checks/comparability', error['related_path'])

    def test_unknown_is_documented_limitation_not_missing_analysis(self):
        source = research_input()
        for p in source['periods']:
            p['fields']['revenue'].update(value_decimal=None, missing_reason='source_null')
        session, plan, _, findings, review = fixture('data_availability', ['2026-06-30:revenue_ttm', '2026-06-30:current_ratio'], source)
        proof = review_contract_for(findings, catalog_for(plan, session))['targets']['q']['coverage_proof']
        self.assertTrue(proof['blocked_fact_ids'])
        self.assertFalse(proof['missing_fact_ids'])
        self.assertEqual(findings.question_results[0]['status'], 'partially_answered')
        self.assertEqual(validate_review(review, session, plan, findings).status, 'pass')
        bad = copy.deepcopy(review)
        row = next(d for d in bad['decisions'] if d['target_id'] == 'q')
        row.update(decision='repair', coverage='fail', reason_code='coverage_missing', objections=[])
        bad['status'] = 'revise'
        with self.assertRaisesRegex(ContractError, 'RESEARCH_REVIEW_GROUNDING'):
            validate_review(bad, session, plan, findings)

    def test_valid_selection_bias_has_exact_question_option_and_executable_change(self):
        session, plan, choice, findings, review = fixture(minimal=True)
        revision, oid = addition_review(session, plan, findings, review)
        checked = validate_review(revision, session, plan, findings)
        changed = copy.deepcopy(choice)
        changed['themes'][0]['statements'].append({'statement_id': 'added', 'option_id': oid})
        current = compile_findings(changed, session, plan)
        verify_revision_changed(findings, current, checked)

    def test_unselected_option_is_not_evidence_of_missing_required_coverage(self):
        session, plan, _, findings, review = fixture(minimal=True)
        revision, _ = addition_review(session, plan, findings, review)
        row = next(d for d in revision['decisions'] if d['target_id'] == 'q')
        row['reason_code'] = row['objections'][0]['kind'] = 'coverage_missing'
        with self.assertRaisesRegex(ContractError, 'RESEARCH_REVIEW_GROUNDING'):
            validate_review(revision, session, plan, findings)

    def test_selected_or_wrong_scope_or_forged_option_and_witness_are_rejected(self):
        session, plan, _, findings, review = fixture(minimal=True)
        revision, _ = addition_review(session, plan, findings, review)
        for field in ('option_id', 'fact_ids', 'statement_ids', 'check', 'action'):
            bad = copy.deepcopy(revision)
            objection = next(d for d in bad['decisions'] if d['target_id'] == 'q')['objections'][0]
            objection[field] = {'option_id': findings.statements[0]['option_id'], 'fact_ids': ['FOREIGN_FACT'],
                                'statement_ids': ['FOREIGN_STATEMENT'], 'check': 'rendering', 'action': 'stop'}[field]
            with self.subTest(field=field), self.assertRaises(ContractError):
                validate_review(bad, session, plan, findings)

    def test_located_unrepairable_evidence_concern_can_stop_without_becoming_financial_fact(self):
        session, plan, _, findings, review = fixture()
        row = review['decisions'][0]
        atom = findings.statements[0]
        row.update(decision='stop', evidence_support='fail', reason_code='unsupported_statement', objections=[{
            'kind': 'unsupported_statement', 'check': 'evidence_support', 'fact_ids': atom['fact_ids'],
            'statement_ids': [atom['statement_id']], 'action': 'stop', 'option_id': None}])
        review['status'] = 'stop'
        self.assertEqual(validate_review(review, session, plan, findings).status, 'stop')

    def test_every_failed_check_needs_grounded_witness_and_accept_cannot_hide_objection(self):
        session, plan, _, findings, review = fixture(minimal=True)
        revision, _ = addition_review(session, plan, findings, review)
        row = next(d for d in revision['decisions'] if d['target_id'] == 'q')
        row['rendering'] = 'fail'
        with self.assertRaises(ContractError): validate_review(revision, session, plan, findings)
        row.update(rendering='pass', decision='accept', coverage='pass', reason_code='verified')
        revision['status'] = 'pass'
        with self.assertRaises(ContractError): validate_review(revision, session, plan, findings)

    def test_same_semantics_cannot_evade_stop_by_renaming_reordering_or_moving_themes(self):
        session, plan, choice, findings, review = fixture(minimal=True)
        revision, _ = addition_review(session, plan, findings, review)
        checked = validate_review(revision, session, plan, findings)
        changed = copy.deepcopy(choice)
        changed['themes'][0]['statements'].reverse()
        changed['themes'][0]['theme_id'] = 'data_coverage'
        for i, atom in enumerate(changed['themes'][0]['statements']): atom['statement_id'] = 'renamed_' + str(i)
        current = compile_findings(changed, session, plan)
        self.assertEqual(semantic_findings_hash(findings), semantic_findings_hash(current))
        with self.assertRaisesRegex(ContractError, 'RESEARCH_REVISION_UNCHANGED'):
            verify_revision_changed(findings, current, checked)

    def test_review_binding_and_contract_hash_fail_before_draft_projection(self):
        session, plan, _, findings, review = fixture()
        for field in ('binding', 'findings_hash', 'review_contract_hash'):
            bad = copy.deepcopy(review)
            if field == 'binding': bad[field]['input_hash'] = '1' * 64
            else: bad[field] = '1' * 64
            with self.subTest(field=field), self.assertRaises(ContractError) as caught:
                validate_review(bad, session, plan, findings)
            self.assertIsNone(caught.exception.repair_context)

    def test_missing_and_duplicate_targets_cannot_publish_and_unknown_ids_do_not_echo(self):
        session, plan, _, findings, review = fixture()
        for mutate in ('missing', 'duplicate', 'unknown'):
            bad = copy.deepcopy(review)
            if mutate == 'missing': bad['decisions'].pop()
            elif mutate == 'duplicate': bad['decisions'][-1] = copy.deepcopy(bad['decisions'][0])
            else: bad['decisions'][0]['target_id'] = 'SECRET_CANARY'
            with self.subTest(mutate=mutate), self.assertRaises(ContractError) as caught:
                validate_review(bad, session, plan, findings)
            view = caught.exception.repair_context
            ReviewerRepairContext.model_validate(view)
            self.assertNotIn(b'SECRET_CANARY', canonical(view))
            self.assertNotIn(b'SECRET_CANARY', canonical(caught.exception.feedback))

    def test_first_inputs_and_effective_schema_expose_actual_contracts(self):
        import jsonschema
        session, plan, _, findings, review = fixture()
        catalog = catalog_for(plan, session)
        self.assertTrue(all(s['allowed_missing_evidence'] for s in catalog['scopes'].values()))
        contract = review_contract_for(findings, catalog)
        schema = node_schema('reviewer', session.context, contract)
        self.assertEqual(schema['$defs']['ReviewDecision']['properties']['target_id']['enum'], contract['target_order'])
        jsonschema.validate(review, schema)
        request = build_node_request('reviewer', model='controlled', context=session.context,
                                     tool_session=session, plan=plan, findings=findings, tool_results=[])
        data = json.loads(request['messages'][1]['content'].split('INPUT_DATA\n')[1].split('\nOUTPUT_SCHEMA')[0])
        self.assertEqual(data['contract']['schema_catalog_hash'], contract['catalog_hash'])
        self.assertEqual(data['review_contract'], contract)


if __name__ == '__main__':
    unittest.main()
