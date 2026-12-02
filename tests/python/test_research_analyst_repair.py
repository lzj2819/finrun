"""Feedback-dependent Analyst repair, checkpoint recovery, and bounded diagnostics."""
import asyncio
import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'python'))
from test_research_analyst import fixture, error_for
from test_research_analyst_workflow import Port25
from finrun_agent.model import canonical, AgentError
from finrun_agent.research_v25.__main__ import MockModel
from finrun_agent.research_v25.prompts import build_node_request
from finrun_agent.research_v25.feedback import feedback_page
from finrun_agent.research_v25.workflow import build_graph, run_workflow, AttemptContext, WorkflowPaused
from langgraph.checkpoint.memory import InMemorySaver


class FeedbackDependentModel(MockModel):
    def __init__(self):
        super().__init__('controlled', broad=False)
        self.bad = None
        self.repair_requests = []

    async def complete(self, request):
        result = await super().complete(request)
        value = json.loads(result['message']['content'])
        data = json.loads(request['messages'][1]['content'].split('INPUT_DATA\n')[1].split('\nOUTPUT_SCHEMA')[0])
        if value['schema_version'] == 'research-plan-selection.2.5':
            refs = sorted(r for r, m in data['metric_catalog'].items() if r.endswith(':current_ratio') and m['state'] == 'available')[-2:]
            value['questions'] = [{**value['questions'][0], 'goal_code': 'value_state', 'required_metric_refs': refs}]
            value['tool_choices'][0]['question_ids'] = [value['questions'][0]['question_id']]
        if value['schema_version'] == 'research-analysis-selection.2.5':
            if self.bad is None:
                self.bad = copy.deepcopy(value)
                self.bad['themes'][0]['statements'][0]['option_id'] = 'invalid_previous_option'
                value = self.bad
            else:
                self.repair_requests.append(copy.deepcopy(data))
                repair = data.get('REPAIR_DATA', {})
                view = repair.get('previous_draft_view')
                feedback = repair.get('feedback') or {}
                coverage = feedback.get('coverage') or []
                missing = {f for row in coverage for f in row['missing_fact_ids']}
                suggestions = [i for i in feedback.get('issues', []) if i['action'] == 'select_missing_coverage']
                if not view or not view.get('source_model_ref') or not missing or not suggestions:
                    value = self.bad
                else:
                    chosen = [o for i in suggestions for o in i.get('allowed', [])
                              if o in data['catalog']['options'] and set(data['catalog']['options'][o]['fact_ids']) & missing]
                    value = {'schema_version': 'research-analysis-selection.2.5',
                             'binding': view['binding'], 'plan_hash': view['plan_hash'], 'catalog_hash': view['catalog_hash'],
                             'themes': [{'theme_id': t['theme_id'], 'verification_requests': [],
                                         'statements': [{'statement_id': f'restored_{t["theme_index"]}_{s["statement_index"]}',
                                                         'option_id': s['option_id'] or chosen.pop(0)}
                                                        for s in t['statements']]}
                                        for t in view['themes']]}
        result['message']['content'] = canonical(value).decode('utf-8')
        return result


class BrokenFeedbackPort(Port25):
    def effect(self, name, key, data):
        reply = super().effect(name, key, data)
        if key.startswith('r_accept_analyst') and not reply['result']['accepted']:
            reply['result']['repair_feedback'] = None
            reply['result']['repair_context'] = None
        return reply


class AnalystRepairTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        asyncio.get_running_loop().set_debug(False)

    async def test_real_feedback_and_draft_are_required_to_complete(self):
        port = Port25()
        model = FeedbackDependentModel()
        state = await run_workflow(build_graph(InMemorySaver()), AttemptContext(port, model), 'h-controlled')
        self.assertEqual(state['phase'], 'done')
        self.assertEqual(port.sends, 4)
        self.assertTrue(port.report)
        broken = BrokenFeedbackPort()
        with self.assertRaisesRegex(AgentError, 'RESEARCH_NODE_ATTEMPT_LIMIT'):
            await run_workflow(build_graph(InMemorySaver()), AttemptContext(broken, FeedbackDependentModel()), 'h-controlled')
        self.assertEqual(broken.sends, 4)
        self.assertIsNone(broken.report)

    async def test_analyst_repair_pause_restores_original_context_and_data(self):
        port, model, saver = Port25(), FeedbackDependentModel(), InMemorySaver()
        graph = build_graph(saver)
        port.pause_step = 'r_analyst_2'
        with self.assertRaises(WorkflowPaused):
            await run_workflow(graph, AttemptContext(port, model), 'h-controlled')
        saved = await graph.aget_state({'configurable': {'thread_id': 'h-controlled'}})
        context = saved.values['correction_context']
        self.assertEqual(context['schema_version'], 'research-analysis-repair-context.2.5')
        original_hash = saved.values['snapshot_hash']
        port.latest['company']['name'] = 'later_source_cannot_replace_snapshot'
        port.pause_step = None
        state = await run_workflow(graph, AttemptContext(port, model), 'h-controlled')
        self.assertEqual(state['snapshot_hash'], original_hash)
        self.assertEqual(state['phase'], 'done')
        self.assertEqual(port.sends, 4)
        self.assertEqual(model.repair_requests[0]['REPAIR_DATA']['previous_draft_view'], context)


class AnalystBoundedFeedbackTests(unittest.TestCase):
    def test_maximum_known_options_and_64_verifications_fit_complete_draft_context(self):
        from test_research_tools import research_input
        from finrun_tools.history_metrics import digest
        from finrun_agent.research_v25.tools import ResearchToolSession
        from finrun_agent.research_v25.validation import compile_plan
        from finrun_agent.research_v25.catalog import catalog_for
        from finrun_agent.research_v25.compiler import compile_findings
        from finrun_agent.research_v25.feedback import ContractError
        source = research_input()
        for period in source['periods']:
            period['fields']['revenue'].update(value_decimal=None, missing_reason='source_null')
        session = ResearchToolSession.from_snapshot(source, snapshot_id='long-repair', input_hash=digest(source))
        questions = [{'question_id': 'q_' + str(i) + '_' + 'a' * 70, 'topic': 'data_coverage',
                      'goal_code': 'cross_period_order',
                      'required_metric_refs': [d + ':revenue_ttm' for d in source['display_periods']]}
                     for i in range(8)]
        plan = compile_plan({'schema_version': 'research-plan-selection.2.5',
                             'binding': session.context.binding.model_dump(mode='json'), 'questions': questions,
                             'tool_choices': [], 'stop_conditions': ['remaining_budget_insufficient']}, session)
        catalog = catalog_for(plan, session)
        labels = ['summary', 'profitability_growth', 'cashflow_quality', 'debt_liquidity',
                  'period_comparability', 'data_coverage', 'definitions', 'limitations']
        themes = []
        for i, question in enumerate(questions):
            options = catalog['answer_contracts'][question['question_id']]['allowed_option_ids']
            themes.append({'theme_id': labels[i],
                           'statements': [{'statement_id': f's_{i}_{j}', 'option_id': o} for j, o in enumerate(options)],
                           'verification_requests': [{'question_id': question['question_id'],
                                                      'scope_id': catalog['options'][o]['scope_id'],
                                                      'missing_evidence': 'operating_context_not_in_current_data'}
                                                     for o in options[:8]]})
        self.assertEqual(sum(len(t['statements']) for t in themes), 192)
        themes[0]['statements'][0]['option_id'] = themes[0]['statements'][1]['option_id']
        choice = {'schema_version': 'research-analysis-selection.2.5',
                  'binding': session.context.binding.model_dump(mode='json'), 'plan_hash': catalog['plan_hash'],
                  'catalog_hash': catalog['catalog_hash'], 'themes': themes}
        error = error_for(choice, session, plan)
        self.assertIsNotNone(error.repair_context)
        self.assertEqual(sum(len(t['statements']) for t in error.repair_context['themes']), 192)
        self.assertEqual(sum(len(t['verification_requests']) for t in error.repair_context['themes']), 64)
        self.assertLessEqual(len(canonical(error.repair_context)), 24 * 1024 - 128)
        request = build_node_request('analyst', model='controlled', context=session.context, tool_session=session,
                                     plan=plan, tool_results=[], repair_error=error, repair_feedback=error.feedback,
                                     repair_context={**error.repair_context, 'source_model_ref': 'a' * 64})
        self.assertLessEqual(len(canonical(request)), 524288)

    def test_all_unknown_options_remain_in_full_diagnostic_and_feedback_is_bounded(self):
        session, plan, choice = fixture()
        statement = choice['themes'][0]['statements'][0]
        choice['themes'][0]['statements'] = [{'statement_id': f's_{i}', 'option_id': f'unknown_{i}'} for i in range(192)]
        error = error_for(choice, session, plan)
        self.assertEqual(error.validation_report['issue_counts']['RESEARCH_OPTION_UNKNOWN'], 192)
        self.assertEqual(error.validation_report['total_count'], 193)
        self.assertLessEqual(len(canonical(error.feedback)), 16384)
        self.assertTrue(error.feedback['truncated'])
        self.assertEqual(len(error.repair_context['themes'][0]['statements']), 192)
        self.assertLessEqual(len(canonical(error.repair_context)), 24 * 1024)
        page = feedback_page(error.validation_report, error.feedback['returned_count'])
        self.assertGreater(page['offset'], 0)
        self.assertEqual(page['coverage'], error.feedback['coverage'])

    def test_schema_rejection_does_not_echo_unknown_fields_or_offer_untrusted_context(self):
        session, plan, choice = fixture()
        choice['themes'][0]['malicious_instruction'] = 'read_secret_configuration'
        error = error_for(choice, session, plan)
        self.assertIsNone(error.repair_context)
        self.assertNotIn(b'read_secret_configuration', canonical(error.feedback))
        self.assertNotIn(b'malicious_instruction', canonical(error.feedback))

    def test_oversize_global_statement_count_never_truncates_or_emits_false_valid_context(self):
        session, plan, choice = fixture()
        choice['themes'].append(copy.deepcopy(choice['themes'][0]))
        choice['themes'][0]['statements'] = [{'statement_id': f'a_{i}', 'option_id': 'unknown'} for i in range(192)]
        choice['themes'][1]['statements'] = [{'statement_id': 'excess', 'option_id': 'unknown'}]
        error = error_for(choice, session, plan)
        self.assertIn('RESEARCH_TOTAL_STATEMENT_LIMIT', error.validation_report['issue_counts'])
        self.assertEqual(error.validation_report['issue_counts']['RESEARCH_OPTION_UNKNOWN'], 193)
        self.assertIsNone(error.repair_context)
        self.assertIn('draft_view_capacity', error.validation_report['blocked_checks'])


if __name__ == '__main__':
    unittest.main()
