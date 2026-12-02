"""Actual 2.2 graph with local effect authority; no network/model provider."""
import asyncio
import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'python'))
from test_research_workflow import FakeGo
from langgraph.checkpoint.memory import InMemorySaver
from finrun_tools.history_metrics import digest, calculate
from finrun_agent.model import AgentError
from finrun_agent.research_v22 import WORKFLOW_VERSION, PROMPT_VERSION
from finrun_agent.research_v22.__main__ import MockModel
from finrun_agent.research_v22.effects import execute
from finrun_agent.research_v22.workflow import (AttemptContext, WorkflowPaused, build_graph,
    run_workflow, summarize_checkpoint, plan as step_plan)
from finrun_agent.research_v22.semantics import binding_for


class Port22(FakeGo):
    def effect(self, name, key, data):
        name = name.replace('research_', 'research22_', 1)
        data = {**data, 'binding': {'snapshot_id': 'h-controlled', 'input_hash': digest(self.frozen)}}
        request = {'schema_version': 'research-effect.2.2', 'tool_name': name, 'call_id': 'h-controlled.' + key,
            'input_hash': digest(self.frozen), 'analysis_input': self.frozen, 'report_input': data}
        result = execute(name, request)['result']
        ref = digest({'key': key, 'result': result})
        self.records[ref] = result
        return {'tool_ref': ref, 'result': result}

    async def call(self, action, payload):
        if action == 'propose':
            self.calls.append((action, copy.deepcopy(payload)))
            docs = {key: self.records[ref]['document'] for key, ref in payload['node_refs'].items()}
            results = [self.records[ref] for _, ref in sorted(payload['tool_refs'].items())]
            meta = {'run_id': 'h-controlled', 'workflow_version': WORKFLOW_VERSION, 'prompt_version': PROMPT_VERSION,
                'model_mode': 'mock', 'model_calls': self.sends, 'generated_at': '2026-10-23T00:00:00Z'}
            candidate = self.effect('research_validate_candidate', payload['step_id'],
                {'documents': docs, 'tool_results': results, 'metadata': meta})['result']
            self.report, self.markdown = candidate['report'], candidate['markdown']
            return {'accepted': True, 'report_ref': digest(self.report), 'markdown_ref': digest({'markdown': self.markdown})}
        return await super().call(action, payload)


class Model22(MockModel):
    def __init__(self, invalid=(), revise=False, stop=False, interpretations=False):
        super().__init__('controlled', broad=False)
        self.invalid, self.revise, self.stop = set(invalid), revise, stop
        self.interpretations = interpretations
        self.counts, self.requests = {}, []

    async def complete(self, request):
        reply = await super().complete(request)
        value = json.loads(reply['message']['content'])
        role = {'research-plan-selection.2.2': 'planner', 'research-findings.2.2': 'analyst',
                'research-review.2.2': 'reviewer'}[value['schema_version']]
        self.counts[role] = self.counts.get(role, 0) + 1
        self.requests.append(copy.deepcopy(request))
        raw = request['messages'][1]['content']
        data = json.loads(raw.split('INPUT_DATA\n', 1)[1].split('\nOUTPUT_SCHEMA\n')[0])
        if self.interpretations and role == 'analyst':
            fact = next((f for f in value['facts'] if all(data['metric_catalog'][r]['state'] == 'available' for r in f['metric_refs'])), None)
            if fact:
                value['interpretations'] = [{'interpretation_id': 'formula', 'kind': 'accounting_relation',
                    'usage': 'definition', 'supports_claim_ids': [fact['claim_id']], 'text': None,
                    'metric_bindings': [binding_for(r, data['semantic_catalog']) for r in fact['metric_refs']],
                    'limitations': ['数据不包含经营原因。']}]
        if role == 'reviewer':
            value['interpretation_checks'] = [{'interpretation_id': item['interpretation_id'],
                'metric_bindings': item['metric_bindings'], 'formula_period': 'pass',
                'comparability': 'not_applicable', 'evidence_support': 'pass', 'limitations': 'pass',
                'no_hypothesis': 'pass', 'rationale': '已核对公式、字段和期间依赖。'} for item in data['findings']['interpretations']]
        if (role, self.counts[role]) in self.invalid:
            value['untrusted_extra'] = 'must not echo rejected model content'
        if role == 'reviewer' and (self.revise or self.stop) and self.counts[role] == 1:
            value.update(status='stop' if self.stop else 'revise', issues=[{'issue_id': 'coverage',
                'target_id': 'findings', 'code': 'insufficient_coverage', 'action': 'repair', 'detail': '请复核问题覆盖。'}])
        reply['message']['content'] = json.dumps(value, ensure_ascii=False)
        return reply


class Workflow22Tests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        asyncio.get_running_loop().set_debug(False)

    async def run_case(self, model=None, port=None, saver=None):
        model, port = model or Model22(), port or Port22()
        graph = build_graph(saver or InMemorySaver())
        state = await run_workflow(graph, AttemptContext(port, model), 'h-controlled')
        return state, port, model, graph

    async def test_normal_three_sends_no_writer_and_actual_candidate(self):
        state, port, model, _ = await self.run_case(Model22(interpretations=True))
        self.assertEqual(port.sends, 3)
        self.assertEqual(model.counts, {'planner': 1, 'analyst': 1, 'reviewer': 1})
        self.assertEqual(port.report['schema_version'], 'history-report.2.2')
        self.assertEqual(port.report['rules'], calculate(port.frozen)['rules'])
        self.assertEqual(port.report['effective_hash'], calculate(port.frozen)['effective_hash'])
        self.assertTrue(port.report['research']['analyst']['interpretations'])
        self.assertIsNone(port.report['research']['analyst']['interpretations'][0]['text'])
        self.assertTrue(port.report['presentation']['analyst']['interpretations'][0]['text'])
        self.assertIn('依赖区间', port.markdown)
        self.assertNotIn('ephemeral-permit-secret', json.dumps(state))

    async def test_hk_failure_sequence_now_completes_exactly_six_sends(self):
        state, port, model, _ = await self.run_case(Model22(invalid=[('planner', 1)], revise=True))
        self.assertEqual(port.sends, 6)
        self.assertEqual(state['repairs_used'], 3)
        self.assertEqual(model.counts, {'planner': 2, 'analyst': 2, 'reviewer': 2})
        self.assertEqual(state['phase'], 'done')
        self.assertTrue(port.report)
        repair = model.requests[1]['messages'][1]['content']
        self.assertIn('RESEARCH_NODE_SCHEMA', repair)
        self.assertNotIn('must not echo rejected model content', repair)

    async def test_planner_only_one_retry_preserves_review_budget(self):
        port = Port22()
        with self.assertRaisesRegex(AgentError, 'RESEARCH_CORRECTION_EXHAUSTED'):
            await self.run_case(Model22(invalid=[('planner', 1), ('planner', 2)]), port)
        self.assertEqual(port.sends, 2)
        self.assertIsNone(port.report)

    async def test_no_seventh_send_or_report_after_exhausted_revision(self):
        port = Port22()
        model = Model22(invalid=[('planner', 1), ('analyst', 1)], revise=True)
        with self.assertRaisesRegex(AgentError, 'RESEARCH_CORRECTION_EXHAUSTED'):
            await self.run_case(model, port)
        self.assertEqual(port.sends, 5)
        self.assertIsNone(port.report)
        self.assertFalse(any(action == 'propose' for action, _ in port.calls))

    async def test_review_stop_never_proposes(self):
        port = Port22()
        with self.assertRaisesRegex(AgentError, 'RESEARCH_REVIEW_STOPPED'):
            await self.run_case(Model22(stop=True), port)
        self.assertEqual(port.sends, 3)
        self.assertIsNone(port.report)

    async def test_truncation_stops_without_repeating_same_request(self):
        class Truncated(Model22):
            async def complete(self, request):
                result = await super().complete(request)
                result['finish_reason'] = 'length'
                result['message']['content'] = '{'
                return result
        port = Port22()
        with self.assertRaisesRegex(AgentError, 'RESEARCH_MODEL_TRUNCATED'):
            await self.run_case(Truncated(), port)
        self.assertEqual(port.sends, 1)
        self.assertIsNone(port.report)

    async def test_broad_plan_uses_all_four_batches_and_three_sends(self):
        state, port, _, _ = await self.run_case(MockModel('controlled'))
        self.assertEqual(state['phase'], 'done')
        self.assertEqual(port.sends, 3)
        plan = port.report['research']['planner']
        self.assertEqual(len(plan['tool_intents']), 4)
        required = {r for q in plan['questions'] for r in q['required_metric_refs']}
        self.assertEqual(len(required), 48)
        self.assertEqual(required, {r for f in port.report['research']['analyst']['facts'] for r in f['metric_refs']})

    async def test_unknown_result_never_resent_after_restart(self):
        port, saver = Port22(), InMemorySaver()
        port.drop_finish = True
        with self.assertRaisesRegex(AgentError, 'CONTROL_TRANSPORT_UNKNOWN'):
            await self.run_case(port=port, saver=saver)
        port.drop_finish = False
        with self.assertRaisesRegex(AgentError, 'MODEL_OUTCOME_UNKNOWN'):
            await self.run_case(port=port, saver=saver)
        self.assertEqual(port.sends, 1)
        self.assertIsNone(port.report)

    async def test_completed_callback_loss_reuses_original_reservation(self):
        port, saver = Port22(), InMemorySaver()
        port.drop_after_finish = True
        with self.assertRaisesRegex(AgentError, 'CONTROL_TRANSPORT_UNKNOWN'):
            await self.run_case(port=port, saver=saver)
        state, port, _, _ = await self.run_case(port=port, saver=saver)
        self.assertEqual(port.sends, 3)
        self.assertEqual(state['phase'], 'done')

    async def test_pause_before_each_effect_restores_original_snapshot(self):
        _, reference, _, _ = await self.run_case()
        steps = [payload['step_id'] for action, payload in reference.calls if action == 'permit']
        self.assertEqual(len(set(steps)), 10)
        for step in steps:
            with self.subTest(step=step):
                port, saver = Port22(), InMemorySaver()
                port.pause_step = step
                with self.assertRaises(WorkflowPaused):
                    await self.run_case(port=port, saver=saver)
                if port.frozen:
                    original = digest(port.frozen)
                    port.latest['company']['name'] = 'different later source'
                else:
                    original = digest(port.latest)
                port.pause_step = None
                state, port, _, graph = await self.run_case(port=port, saver=saver)
                self.assertEqual(state['snapshot_hash'], original)
                self.assertEqual(port.sends, 3)
                saved = await graph.aget_state({'configurable': {'thread_id': 'h-controlled'}})
                self.assertEqual(summarize_checkpoint(saved, 'h-controlled')['resume_kind'], 'done')


if __name__ == '__main__':
    unittest.main()
