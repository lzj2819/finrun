"""Actual graph/effect admission with feedback-dependent local models, no network."""
import asyncio
import copy
import json
import unittest

from test_research_workflow import FakeGo
from langgraph.checkpoint.memory import InMemorySaver
from finrun_tools.history_metrics import digest
from finrun_agent.model import AgentError, canonical
from finrun_agent.research_v26 import WORKFLOW_VERSION, PROMPT_VERSION
from finrun_agent.research_v26.effects import execute
from finrun_agent.research_v26.__main__ import MockModel
from finrun_agent.research_v26.workflow import AttemptContext, WorkflowPaused, build_graph, run_workflow


class Port26(FakeGo):
    def effect(self, name, key, data):
        name = name.replace('research_', 'research26_', 1)
        data = {**data, 'binding': {'snapshot_id': 'h-controlled', 'input_hash': digest(self.frozen)}}
        request = {'schema_version': 'research-effect.2.6', 'tool_name': name, 'call_id': 'h-controlled.' + key,
                   'input_hash': digest(self.frozen), 'analysis_input': self.frozen, 'report_input': data}
        result = execute(name, request)['result']
        ref = digest({'key': key, 'result': result})
        self.records[ref] = result
        return {'tool_ref': ref, 'result': result}

    async def call(self, action, payload):
        if action == 'propose':
            self.calls.append((action, copy.deepcopy(payload)))
            docs = {key: self.records[ref]['document'] for key, ref in payload['node_refs'].items()}
            tools = [self.records[ref] for _, ref in sorted(payload['tool_refs'].items())]
            meta = {'run_id': 'h-controlled', 'workflow_version': WORKFLOW_VERSION, 'prompt_version': PROMPT_VERSION,
                    'model_mode': 'mock', 'model_calls': self.sends, 'generated_at': '2026-10-24T00:00:00Z'}
            result = self.effect('research_validate_candidate', payload['step_id'],
                                 {'documents': docs, 'tool_results': tools, 'metadata': meta})['result']
            self.report, self.markdown = result['report'], result['markdown']
            return {'accepted': True, 'report_ref': digest(self.report), 'markdown_ref': digest({'markdown': self.markdown})}
        return await super().call(action, payload)


class FeedbackReviewModel(MockModel):
    def __init__(self):
        super().__init__('controlled', broad=False)
        self.bad = None
        self.repairs = []

    async def complete(self, request):
        result = await super().complete(request)
        value = json.loads(result['message']['content'])
        data = json.loads(request['messages'][1]['content'].split('INPUT_DATA\n')[1].split('\nOUTPUT_SCHEMA')[0])
        if value['schema_version'] == 'research-review.2.6':
            if self.bad is None:
                self.bad = copy.deepcopy(value)
                row = next(d for d in self.bad['decisions'] if d['target_id'].startswith('q_'))
                row.update(comparability='fail', decision='repair', reason_code='wrong_scope', objections=[])
                self.bad['status'] = 'revise'
                value = self.bad
            else:
                repair = data.get('REPAIR_DATA', {})
                self.repairs.append(copy.deepcopy(data))
                view = repair.get('previous_draft_view')
                feedback = repair.get('feedback') or {}
                applicable = [i for i in feedback.get('issues', []) if i['path'].endswith('/comparability')]
                if not view or not view.get('source_model_ref') or not applicable:
                    value = self.bad
                else:
                    # Recovery actually consumes the trusted allowed value, not a fixed call count.
                    index = int(applicable[0]['path'].split('/')[2])
                    value['decisions'][index]['comparability'] = applicable[0]['allowed'][0]
        result['message']['content'] = canonical(value).decode('utf-8')
        return result


class BrokenReviewFeedbackPort(Port26):
    def effect(self, name, key, data):
        reply = super().effect(name, key, data)
        if key.startswith('r_accept_reviewer') and not reply['result']['accepted']:
            reply['result'].update(repair_feedback=None, repair_context=None)
        return reply


class RevisionModel(MockModel):
    def __init__(self, *, unchanged=False, rename=False, unresolved=False, planner_repair=False, stop=False):
        super().__init__('controlled', broad=False)
        self.unchanged, self.rename, self.unresolved = unchanged, rename, unresolved
        self.planner_repair, self.stop = planner_repair, stop
        self.counts = {}

    async def complete(self, request):
        result = await super().complete(request)
        doc = json.loads(result['message']['content'])
        data = json.loads(request['messages'][1]['content'].split('INPUT_DATA\n')[1].split('\nOUTPUT_SCHEMA')[0])
        role = {'research-plan-selection.2.6': 'plan', 'research-analysis-selection.2.6': 'analysis',
                'research-review.2.6': 'review'}[doc['schema_version']]
        self.counts[role] = self.counts.get(role, 0) + 1
        if role == 'plan':
            refs = sorted(r for r, m in data['metric_catalog'].items() if r.endswith(':current_ratio') and m['state'] == 'available')[-4:]
            doc['questions'] = [{**doc['questions'][0], 'goal_code': 'cross_period_order', 'required_metric_refs': refs}]
            doc['tool_choices'][0]['question_ids'] = [doc['questions'][0]['question_id']]
            if self.planner_repair and self.counts[role] == 1: doc['untrusted_field'] = 'not echoed'
        elif role == 'analysis':
            if self.counts[role] == 1 or self.unchanged or self.unresolved:
                doc['themes'][0]['statements'].pop()
            if self.rename and self.counts[role] > 1:
                doc['themes'][0]['statements'].reverse()
                doc['themes'][0]['theme_id'] = 'definitions'
                for i, row in enumerate(doc['themes'][0]['statements']): row['statement_id'] = 'changed_id_' + str(i)
            if self.unresolved and self.counts[role] > 1:
                qid = data['questions'][0]['question_id']
                sid = data['catalog']['options'][doc['themes'][0]['statements'][0]['option_id']]['scope_id']
                doc['themes'][0]['verification_requests'] = [{'question_id': qid, 'scope_id': sid, 'missing_evidence': 'operating_context_not_in_current_data'}]
        elif role == 'review' and self.counts[role] == 1:
            if self.stop:
                target = data['compiled_findings']['statements'][0]
                row = next(d for d in doc['decisions'] if d['target_id'] == target['statement_id'])
                row.update(decision='stop', evidence_support='fail', reason_code='unsupported_statement', objections=[{
                    'kind': 'unsupported_statement', 'check': 'evidence_support', 'fact_ids': target['fact_ids'],
                    'statement_ids': [target['statement_id']], 'action': 'stop', 'option_id': None}])
                doc['status'] = 'stop'
            else:
                contract = data['review_contract']
                tid = data['questions'][0]['question_id']
                oid = contract['targets'][tid]['allowed_addition_option_ids'][0]
                option = contract['addition_options'][oid]
                row = next(d for d in doc['decisions'] if d['target_id'] == tid)
                row.update(decision='repair', coverage='fail', reason_code='selection_bias', objections=[{
                    'kind': 'selection_bias', 'check': 'coverage', 'fact_ids': option['fact_ids'],
                    'statement_ids': [], 'action': 'add_option', 'option_id': oid}])
                doc['status'] = 'revise'
        result['message']['content'] = canonical(doc).decode('utf-8')
        return result


class ReviewerWorkflowTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        asyncio.get_running_loop().set_debug(False)

    async def run_case(self, model=None, port=None, saver=None):
        port = port or Port26()
        graph = build_graph(saver or InMemorySaver())
        state = await run_workflow(graph, AttemptContext(port, model or MockModel('controlled')), 'h-controlled')
        return state, port, graph

    async def test_broad_complete_report_remains_three_sends(self):
        state, port, _ = await self.run_case()
        self.assertEqual(state['phase'], 'done')
        self.assertEqual(port.sends, 3)
        self.assertEqual(port.report['schema_version'], 'history-report.2.6')
        self.assertEqual(len(port.report['research']['analyst']['facts']), 96)
        self.assertIn('## 逐期 M2 / TTM', port.markdown)

    async def test_actual_reviewer_feedback_and_safe_draft_are_needed_for_recovery(self):
        state, port, _ = await self.run_case(FeedbackReviewModel())
        self.assertEqual(state['phase'], 'done')
        self.assertEqual(port.sends, 4)
        broken = BrokenReviewFeedbackPort()
        with self.assertRaisesRegex(AgentError, 'RESEARCH_NODE_ATTEMPT_LIMIT'):
            await self.run_case(FeedbackReviewModel(), broken)
        self.assertEqual(broken.sends, 5)
        self.assertIsNone(broken.report)

    async def test_unchanged_or_cosmetically_renamed_revision_stops_before_paid_review(self):
        for rename in (False, True):
            model, port = RevisionModel(unchanged=True, rename=rename), Port26()
            with self.subTest(rename=rename), self.assertRaisesRegex(AgentError, 'RESEARCH_REVISION_UNCHANGED'):
                await self.run_case(model, port)
            self.assertEqual(port.sends, 4)
            self.assertEqual(model.counts['review'], 1)
            self.assertIsNone(port.report)

    async def test_changed_but_unresolved_objection_stops_without_repeat_review(self):
        model, port = RevisionModel(unresolved=True), Port26()
        with self.assertRaisesRegex(AgentError, 'RESEARCH_REVISION_UNRESOLVED'):
            await self.run_case(model, port)
        self.assertEqual(port.sends, 4)
        self.assertEqual(model.counts['review'], 1)

    async def test_executable_addition_and_reviewer_recheck_complete_within_six(self):
        model = RevisionModel(planner_repair=True)
        state, port, _ = await self.run_case(model)
        self.assertEqual(state['phase'], 'done')
        self.assertEqual(port.sends, 6)
        self.assertEqual(model.counts, {'plan': 2, 'analysis': 2, 'review': 2})

    async def test_located_stop_concern_never_reaches_propose(self):
        port = Port26()
        with self.assertRaisesRegex(AgentError, 'RESEARCH_REVIEW_STOPPED'):
            await self.run_case(RevisionModel(stop=True), port)
        self.assertEqual(port.sends, 3)
        self.assertIsNone(port.report)

    async def test_reviewer_repair_pause_resume_keeps_contract_and_frozen_input(self):
        port, model, saver = Port26(), FeedbackReviewModel(), InMemorySaver()
        port.pause_step = 'r_reviewer_2'
        graph = build_graph(saver)
        with self.assertRaises(WorkflowPaused):
            await run_workflow(graph, AttemptContext(port, model), 'h-controlled')
        saved = await graph.aget_state({'configurable': {'thread_id': 'h-controlled'}})
        view = saved.values['correction_context']
        self.assertEqual(view['schema_version'], 'research-review-repair-context.2.6')
        snapshot_hash = saved.values['snapshot_hash']
        port.latest['company']['name'] = 'later source must not replace original'
        port.pause_step = None
        state = await run_workflow(graph, AttemptContext(port, model), 'h-controlled')
        self.assertEqual(state['phase'], 'done')
        self.assertEqual(state['snapshot_hash'], snapshot_hash)
        self.assertEqual(port.sends, 4)
        self.assertEqual(model.repairs[0]['REPAIR_DATA']['previous_draft_view'], view)

    async def test_unknown_result_is_not_resent(self):
        port, saver = Port26(), InMemorySaver()
        port.drop_finish = True
        with self.assertRaisesRegex(AgentError, 'CONTROL_TRANSPORT_UNKNOWN'):
            await self.run_case(port=port, saver=saver)
        port.drop_finish = False
        with self.assertRaisesRegex(AgentError, 'MODEL_OUTCOME_UNKNOWN'):
            await self.run_case(port=port, saver=saver)
        self.assertEqual(port.sends, 1)

    async def test_completed_callback_loss_reuses_send_and_cancel_before_model_is_zero(self):
        for attr in ('drop_after_finish', 'drop_accept'):
            port, saver = Port26(), InMemorySaver()
            setattr(port, attr, True)
            with self.subTest(attr=attr), self.assertRaisesRegex(AgentError, 'CONTROL_TRANSPORT_UNKNOWN'):
                await self.run_case(port=port, saver=saver)
            state, port, _ = await self.run_case(port=port, saver=saver)
            self.assertEqual(state['phase'], 'done')
            self.assertEqual(port.sends, 3)
        port = Port26()
        port.cancel_step = 'r_planner_1'
        with self.assertRaisesRegex(AgentError, 'CONTROL_CANCELLED'):
            await self.run_case(port=port)
        self.assertEqual(port.sends, 0)


if __name__ == '__main__':
    unittest.main()
