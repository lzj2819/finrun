"""Fairness reviewer (era 3.0, 附J direction 1 / ADR-0031).

The model-facing grammar is one closed question per question target; every
mechanical check is program-synthesized into the unchanged compiled review.
Under test: the slim fairness contract, both compile paths (accept /
add_option), the repairable rejection codes for ungrounded verdicts, the
dispatch tamper guards, and the revision loop closure — plus the request-size
claim that motivated the redesign (~125KB legacy → ~16KB fairness).
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'python'))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))

from agent_selection_bias_live import injectable_selection  # noqa: E402
from finrun_agent.model import AgentError, canonical
from finrun_agent.research_v28.prompts import build_node_request, prompt_text  # noqa: E402
from finrun_agent.research_v28.catalog import catalog_for  # noqa: E402
from finrun_agent.research_v28.compiler import compile_findings  # noqa: E402
from finrun_agent.research_v28.feedback import ContractError  # noqa: E402
from finrun_agent.research_v28.reviewer import (FAIRNESS_SOURCE_VERSION, compile_fairness_review,
                                                fairness_contract_for, review_request_hash)  # noqa: E402
from finrun_agent.research_v28.reviewer import verify_revision_changed  # noqa: E402
from finrun_tools.research import execute_request  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


def fairness_case(market='CN'):
    """Injected-defect case: session, plan, biased findings, dropped option,
    question id, fairness request and a valid dispatch for compilation."""
    session, plan, selection, dropped, question_id, findings = injectable_selection(market)
    requests = session.prepare_requests(plan)
    tools = [execute_request(request['tool_name'], request) for request in requests]
    session.validate_results(plan, tools)
    request = build_node_request('reviewer', model='deepseek-flash', context=session.context,
        tool_session=session, plan=plan.model_dump(mode='json'),
        findings=findings.model_dump(mode='json'), tool_results=tools)
    node_refs = {'planner': 'a' * 64, 'analyst': 'b' * 64}
    context = {'schema_version': FAIRNESS_SOURCE_VERSION,
               'binding': session.context.binding.model_dump(mode='json'),
               'model_step': 'r_reviewer_1', 'request': request,
               'node_refs': node_refs, 'tool_refs': {}}
    dispatch = {'context': context, 'context_ref': '0' * 64, 'operation_id': 'o1',
                'attempt_id': 'a1', 'model_ref': '0' * 64, 'model_step': 'r_reviewer_1',
                'input_hash': review_request_hash(session.context.binding, request, node_refs, {})}
    return session, plan, findings, dropped, question_id, request, dispatch


def verdict_value(fairness, target_question=None, add_option=None):
    return {'schema_version': 'research-review-fairness.1',
            'verdicts': [{'question_id': q['question_id'],
                          'verdict': 'add_option' if q['question_id'] == target_question else 'accept',
                          'add_option_id': add_option if q['question_id'] == target_question else None}
                         for q in fairness['questions']]}


class FairnessContractTests(unittest.TestCase):
    def test_contract_is_question_only_and_carries_option_text(self):
        session, plan, findings, dropped, question_id, request, _ = fairness_case()
        fairness = fairness_contract_for(findings, catalog_for(plan, session))
        self.assertTrue(set(fairness['question_order']))
        for item in fairness['questions']:
            self.assertNotIn('allowed_checks', item)
            for option in item['selected_options'] + item['addable_options']:
                self.assertIn('text', option)
                self.assertIn('predicate', option)
        injected = next(q for q in fairness['questions'] if q['question_id'] == question_id)
        self.assertEqual([option['option_id'] for option in injected['addable_options']],
                         [dropped['option_id']])

    def test_request_is_far_slimmer_than_the_legacy_grammar(self):
        _, _, _, _, _, request, _ = fairness_case()
        size = len(canonical(request))
        # 附G measured the legacy reviewer request at ~124-129KB across three
        # markets; the fairness request must stay an order of magnitude below.
        self.assertLess(size, 40 * 1024)
        print(f'fairness reviewer request_bytes={size} (legacy era measured 124132-128636)')

    def test_fairness_prompt_file_pins_the_single_question_role(self):
        text = prompt_text('reviewer')
        self.assertIn('公平性审查员', text)
        self.assertIn('add_option', text)
        self.assertNotIn('allowed_checks', text)


class CompileFairnessTests(unittest.TestCase):
    def test_accept_verdicts_compile_to_a_passing_legacy_shape_review(self):
        session, plan, findings, _, _, request, dispatch = fairness_case()
        fairness = fairness_contract_for(findings, catalog_for(plan, session))
        review = compile_fairness_review(verdict_value(fairness), session, plan, findings, dispatch)
        self.assertEqual(review.status, 'pass')
        # Every target (statements + questions) carries a program-synthesized
        # decision, not just the fairness questions.
        from finrun_agent.research_v28.reviewer import review_contract_for
        contract = review_contract_for(findings, catalog_for(plan, session))
        self.assertEqual(len(review.decisions), len(contract['target_order']))
        for decision in review.decisions:
            self.assertEqual(decision.decision, 'accept')
            self.assertEqual(decision.reason_code, 'verified')

    def test_add_option_compiles_to_revise_with_grounded_objection(self):
        session, plan, findings, dropped, question_id, request, dispatch = fairness_case()
        fairness = fairness_contract_for(findings, catalog_for(plan, session))
        review = compile_fairness_review(verdict_value(fairness, question_id, dropped['option_id']),
                                         session, plan, findings, dispatch)
        self.assertEqual(review.status, 'revise')
        repairs = [d for d in review.decisions if d.decision == 'repair']
        self.assertEqual([d.target_id for d in repairs], [question_id])
        objection = repairs[0].objections[0]
        self.assertEqual(objection.kind, 'selection_bias')
        self.assertEqual(objection.option_id, dropped['option_id'])
        self.assertEqual(repairs[0].coverage, 'fail')

    def test_add_option_closes_the_revision_loop(self):
        session, plan, findings, dropped, question_id, _, dispatch = fairness_case()
        fairness = fairness_contract_for(findings, catalog_for(plan, session))
        review = compile_fairness_review(verdict_value(fairness, question_id, dropped['option_id']),
                                         session, plan, findings, dispatch)
        # The analyst revision that adds the dropped pair back must satisfy
        # the revision contract of the compiled review.
        selection = json.loads(json.dumps(findings.selection.model_dump(mode='json')))
        selection['themes'][0]['statements'].append({'statement_id': 's_revision_1',
                                                     'option_id': dropped['option_id']})
        revised = compile_findings(selection, session, plan)
        verify_revision_changed(findings, revised, review)

    def test_unknown_question_is_a_repairable_rejection(self):
        session, plan, findings, _, _, request, dispatch = fairness_case()
        fairness = fairness_contract_for(findings, catalog_for(plan, session))
        value = verdict_value(fairness)
        value['verdicts'][0] = {'question_id': 'q_nonexistent', 'verdict': 'accept', 'add_option_id': None}
        with self.assertRaises(ContractError) as caught:
            compile_fairness_review(value, session, plan, findings, dispatch)
        self.assertEqual(str(caught.exception), 'RESEARCH_QUESTION_UNKNOWN')

    def test_non_addable_option_is_grounded_out(self):
        session, plan, findings, dropped, question_id, request, dispatch = fairness_case()
        fairness = fairness_contract_for(findings, catalog_for(plan, session))
        # An option that is legal for the question but was NOT dropped is not
        # addable (it is already selected); adding it must be rejected.
        selected_option = next(o['option_id'] for q in fairness['questions']
                               if q['question_id'] == question_id for o in q['selected_options'])
        with self.assertRaises(ContractError) as caught:
            compile_fairness_review(verdict_value(fairness, question_id, selected_option),
                                    session, plan, findings, dispatch)
        self.assertEqual(str(caught.exception), 'RESEARCH_REVIEW_GROUNDING')

    def test_missing_and_duplicate_question_verdicts_reject(self):
        session, plan, findings, _, _, request, dispatch = fairness_case()
        fairness = fairness_contract_for(findings, catalog_for(plan, session))
        missing = verdict_value(fairness)
        missing['verdicts'] = missing['verdicts'][:-1]
        with self.assertRaises(ContractError) as caught:
            compile_fairness_review(missing, session, plan, findings, dispatch)
        self.assertEqual(str(caught.exception), 'RESEARCH_REVIEW_INCOMPLETE')
        duplicate = verdict_value(fairness)
        duplicate['verdicts'].append(dict(duplicate['verdicts'][0]))
        with self.assertRaises(ContractError) as caught:
            compile_fairness_review(duplicate, session, plan, findings, dispatch)
        self.assertEqual(str(caught.exception), 'RESEARCH_DUPLICATE_ID')

    def test_accept_with_option_or_add_without_option_fail_schema(self):
        session, plan, findings, _, _, request, dispatch = fairness_case()
        fairness = fairness_contract_for(findings, catalog_for(plan, session))
        bad = verdict_value(fairness)
        bad['verdicts'][0]['add_option_id'] = 'opt_anything'
        with self.assertRaises(ContractError):
            compile_fairness_review(bad, session, plan, findings, dispatch)

    def test_dispatch_tampering_is_an_infrastructure_failure(self):
        session, plan, findings, dropped, question_id, request, dispatch = fairness_case()
        fairness = fairness_contract_for(findings, catalog_for(plan, session))
        legacy = json.loads(json.dumps(dispatch))
        legacy['context']['schema_version'] = 'research-review-source.2.8'
        with self.assertRaises(AgentError) as caught:
            compile_fairness_review(verdict_value(fairness), session, plan, findings, legacy)
        self.assertEqual(str(caught.exception), 'RESEARCH_MODEL_CONTEXT_MISMATCH')
        tampered = json.loads(json.dumps(dispatch))
        tampered['context']['request']['messages'][1]['content'] = \
            tampered['context']['request']['messages'][1]['content'].replace('addable_options', 'ADDABLE', 1)
        with self.assertRaises(AgentError) as caught:
            compile_fairness_review(verdict_value(fairness), session, plan, findings, tampered)
        self.assertEqual(str(caught.exception), 'RESEARCH_MODEL_CONTEXT_MISMATCH')


if __name__ == '__main__':
    unittest.main()
