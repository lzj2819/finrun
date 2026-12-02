"""Real LangGraph, controlled model and local Go-port simulation (no Docker/PG)."""
from __future__ import annotations

import copy
import asyncio
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'python'))
from test_research_tools import research_input
from langgraph.checkpoint.memory import InMemorySaver
from finrun_agent.model import AgentError, PauseRequested
from finrun_agent.research import MockModel
from finrun_agent.research_effects import execute, ROLES, WORKFLOW_VERSION, PROMPT_VERSION
from finrun_agent.research_workflow import (AttemptContext, WorkflowPaused, build_graph, run_workflow,
                                          summarize_checkpoint, plan, initial_state)
from finrun_tools.history_metrics import digest, calculate


class FakeGo:
    """Uses actual fixed effects; authority/provenance checks are also tested in Go."""
    def __init__(self):
        self.latest = research_input()
        self.frozen = None
        self.calls, self.ops, self.records, self.permits = [], {}, {}, {}
        self.sends = 0
        self.pause_step = None
        self.drop_finish = False
        self.drop_after_finish = False
        self.drop_accept = False
        self.cancel_step = None
        self.report = None

    def effect(self, name, key, data):
        data = {**data, 'binding': {'snapshot_id': 'h-controlled', 'input_hash': digest(self.frozen)}}
        request = {'schema_version': 'research-effect.2.0', 'tool_name': name, 'call_id': 'h-controlled.' + key,
                   'input_hash': digest(self.frozen), 'analysis_input': self.frozen, 'report_input': data}
        result = execute(name, request)['result']
        ref = digest({'key': key, 'result': result})
        self.records[ref] = result
        return {'tool_ref': ref, 'result': result}

    async def call(self, action, payload):
        self.calls.append((action, copy.deepcopy(payload)))
        step = payload['step_id']
        if action == 'permit':
            if step == self.pause_step:
                raise PauseRequested()
            if step == self.cancel_step:
                raise AgentError('CONTROL_CANCELLED')
            old = self.permits.setdefault(step, payload['input_hash'])
            if old != payload['input_hash']:
                raise AgentError('STEP_INPUT_CHANGED')
            return {'step_id': step, 'step_token': 'ephemeral-permit-secret'}
        if payload.get('step_token') != 'ephemeral-permit-secret':
            raise AgentError('PERMIT_REQUIRED')
        if action == 'fetch':
            self.frozen = copy.deepcopy(self.latest)
            return {'snapshot_id': 'h-controlled', 'snapshot_hash': digest(self.frozen), 'snapshot': self.frozen}
        if action == 'metrics':
            return {'metrics_ref': 'a' * 64, 'result': calculate(self.frozen)}
        if action == 'model_begin':
            if step in self.ops:
                if 'response' not in self.ops[step]:
                    raise AgentError('MODEL_OUTCOME_UNKNOWN')
                return {'operation_id': step, 'dispatch': False, **self.ops[step]}
            if self.sends >= 6:
                raise AgentError('BUDGET_EXHAUSTED')
            self.sends += 1
            self.ops[step] = {}
            return {'operation_id': step, 'dispatch': True}
        if action == 'model_finish':
            if self.drop_finish:
                raise AgentError('CONTROL_TRANSPORT_UNKNOWN')
            response = payload['response']
            result = {'model_ref': digest({'step': step, 'response': response}), 'response': response}
            self.ops[step] = result
            if self.drop_after_finish:
                self.drop_after_finish = False
                raise AgentError('CONTROL_TRANSPORT_UNKNOWN')
            return result
        if action == 'model_error':
            return {'accepted': True}
        if action == 'tool':
            if payload['operation'] == 'task':
                plan_doc = self.records[payload['plan_ref']]['document']
                name = plan_doc['tool_intents'][payload['index']]['tool']
                return self.effect('research_' + name, step, {'plan': plan_doc, 'index': payload['index']})
            docs = {key: self.records[ref]['document'] for key, ref in payload['node_refs'].items()}
            results = [self.records[ref] for key, ref in sorted(payload['tool_refs'].items())]
            op = self.ops[payload['model_step']]
            reply = self.effect('research_validate_node', step, {'node': payload['node'], 'response': op['response'],
                'documents': docs, 'tool_results': results, 'provenance': {'node': payload['node'],
                'model_step': payload['model_step'], 'model_ref': op['model_ref'], 'node_refs': payload['node_refs'], 'tool_refs': payload['tool_refs']}})
            if self.drop_accept:
                self.drop_accept = False
                raise AgentError('CONTROL_TRANSPORT_UNKNOWN')
            return reply
        if action == 'propose':
            docs = {key: self.records[ref]['document'] for key, ref in payload['node_refs'].items()}
            results = [self.records[ref] for key, ref in sorted(payload['tool_refs'].items())]
            meta = {'run_id': 'h-controlled', 'workflow_version': WORKFLOW_VERSION, 'prompt_version': PROMPT_VERSION,
                    'model_mode': 'mock', 'model_calls': self.sends, 'generated_at': '2026-10-22T00:00:00Z'}
            value = self.effect('research_validate_candidate', step, {'documents': docs, 'tool_results': results, 'metadata': meta})['result']
            self.report = value['report']
            return {'accepted': True, 'report_ref': digest(self.report), 'markdown_ref': digest({'markdown': value['markdown']})}
        raise AssertionError(action)


class ScriptedModel(MockModel):
    def __init__(self, invalid=(), review_status=None):
        super().__init__('controlled')
        self.invalid, self.review_status = set(invalid), review_status
        self.counts, self.requests = {}, []

    async def complete(self, request):
        reply = await super().complete(request)
        value = json.loads(reply['message']['content'])
        role = {'research-plan.2.0': 'planner', 'research-findings.2.0': 'analyst',
                'research-review.2.0': 'reviewer', 'research-report-layout.2.0': 'writer'}[value['schema_version']]
        self.counts[role] = self.counts.get(role, 0) + 1
        self.requests.append(copy.deepcopy(request))
        if (role, self.counts[role]) in self.invalid:
            value['untrusted_extra'] = 'rejected'
        if role == 'reviewer' and self.review_status and self.counts[role] == 1:
            value.update(status=self.review_status, issues=[{'issue_id': 'coverage', 'target_id': 'findings',
                'code': 'insufficient_coverage', 'action': 'repair', 'detail': '请复核现有问题的覆盖情况。'}])
        reply['message']['content'] = json.dumps(value, ensure_ascii=False)
        return reply


class ResearchWorkflowTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        # Real graph checks do not require asyncio's costly per-task stack capture.
        asyncio.get_running_loop().set_debug(False)

    async def run_case(self, model=None, port=None, saver=None):
        port = port or FakeGo()
        model = model or ScriptedModel()
        graph = build_graph(saver or InMemorySaver())
        state = await run_workflow(graph, AttemptContext(port, model), 'h-controlled')
        return state, port, model, graph

    async def test_four_role_graph_actual_fixed_tools_and_deterministic_rules(self):
        state, port, model, graph = await self.run_case()
        self.assertEqual(state['phase'], 'done')
        self.assertEqual(port.sends, 4)
        self.assertEqual(model.counts, {role: 1 for role in ROLES})
        self.assertEqual(port.report['rules'], calculate(port.frozen)['rules'])
        self.assertEqual(port.report['effective_hash'], calculate(port.frozen)['effective_hash'])
        self.assertEqual(len(port.report['periods']), 12)
        self.assertNotIn('ephemeral-permit-secret', json.dumps(state))
        self.assertEqual(port.report['schema_version'], 'history-report.2.0')
        self.assertEqual(port.report['presentation_version'], 'research-presentation.1.0')
        self.assertEqual(set(port.report['versions']['nodes']), set(ROLES))
        proposal = next(payload for action,payload in port.calls if action=='propose')
        value = port.effect('research_validate_candidate', 'markdown-check', {
            'documents': state['documents'], 'tool_results': state['tool_results'],
            'metadata': port.report['metadata']})
        for text in ('研究范围与工具选择','审查结果','逐期 M2 / TTM','最新期四条演示规则','版本与追溯'):
            self.assertIn(text, value['result']['markdown'])
        saved = await graph.aget_state({'configurable': {'thread_id': 'h-controlled'}})
        self.assertEqual(summarize_checkpoint(saved, 'h-controlled')['resume_kind'], 'done')

    async def test_single_role_invalid_output_repaired_within_shared_budget(self):
        for role in ROLES:
            with self.subTest(role=role):
                state, port, model, _ = await self.run_case(ScriptedModel(invalid=[(role, 1)]))
                self.assertEqual(port.sends, 5)
                self.assertEqual(state['repairs_used'], 1)
                self.assertTrue(any('RESEARCH_NODE_SCHEMA' in r['messages'][1]['content'] for r in model.requests))

    async def test_two_repairs_shared_across_roles_and_no_seventh_send(self):
        state, port, _, _ = await self.run_case(ScriptedModel(invalid=[('planner', 1), ('writer', 1)]))
        self.assertEqual(port.sends, 6)
        self.assertEqual(state['repairs_used'], 2)
        port = FakeGo()
        with self.assertRaisesRegex(AgentError, 'RESEARCH_CORRECTION_EXHAUSTED'):
            await self.run_case(ScriptedModel(invalid=[('planner', 1), ('planner', 2), ('planner', 3)]), port)
        self.assertEqual(port.sends, 3)
        self.assertIsNone(port.report)

    async def test_reviewer_revision_repeats_analysis_and_review_six_total(self):
        state, port, model, _ = await self.run_case(ScriptedModel(review_status='revise'))
        self.assertEqual(port.sends, 6)
        self.assertEqual(model.counts, {'planner': 1, 'analyst': 2, 'reviewer': 2, 'writer': 1})
        self.assertIn('revision', model.requests[3]['messages'][1]['content'])
        self.assertEqual(state['repairs_used'], 2)

    async def test_review_stop_and_insufficient_revision_budget_never_propose(self):
        for model, code, expected in [(ScriptedModel(review_status='stop'), 'RESEARCH_REVIEW_STOPPED', 3),
                (ScriptedModel(invalid=[('planner', 1)], review_status='revise'), 'RESEARCH_CORRECTION_EXHAUSTED', 4)]:
            port = FakeGo()
            with self.assertRaisesRegex(AgentError, code):
                await self.run_case(model, port)
            self.assertEqual(port.sends, expected)
            self.assertIsNone(port.report)

    async def test_pause_at_each_effect_and_resume_original_snapshot(self):
        steps = ['fetch', 'metrics', 'r_planner_1', 'r_accept_planner_1', 'r_tool_1', 'r_analyst_1',
                 'r_accept_analyst_1', 'r_reviewer_1', 'r_accept_reviewer_1', 'r_writer_1', 'r_accept_writer_1', 'propose']
        for step in steps:
            with self.subTest(step=step):
                port, model = FakeGo(), ScriptedModel()
                port.pause_step = step
                graph = build_graph(InMemorySaver())
                with self.assertRaises(WorkflowPaused) as caught:
                    await run_workflow(graph, AttemptContext(port, model), 'h-controlled')
                self.assertTrue(caught.exception.checkpoint['compatible'])
                self.assertNotIn('ephemeral-permit-secret', json.dumps(caught.exception.checkpoint))
                if port.frozen:
                    port.latest['periods'][0]['fields']['revenue']['value_decimal'] = '999'
                    original = digest(port.frozen)
                else:
                    original = digest(port.latest)
                port.pause_step = None
                state = await run_workflow(graph, AttemptContext(port, model), 'h-controlled')
                self.assertEqual(state['snapshot_hash'], original)
                self.assertEqual(port.sends, 4)
                self.assertEqual(sum(action == 'fetch' for action, _ in port.calls), 1)

    async def test_completed_model_receipt_reused_after_lost_callback(self):
        port, model, graph = FakeGo(), ScriptedModel(), build_graph(InMemorySaver())
        port.drop_after_finish = True
        with self.assertRaisesRegex(AgentError, 'CONTROL_TRANSPORT_UNKNOWN'):
            await run_workflow(graph, AttemptContext(port, model), 'h-controlled')
        state = await run_workflow(graph, AttemptContext(port, model), 'h-controlled')
        self.assertEqual(state['phase'], 'done')
        self.assertEqual(port.sends, 4)
        self.assertEqual(model.counts['planner'], 1)

    async def test_unknown_model_result_never_resent(self):
        port, model, graph = FakeGo(), ScriptedModel(), build_graph(InMemorySaver())
        port.drop_finish = True
        with self.assertRaisesRegex(AgentError, 'CONTROL_TRANSPORT_UNKNOWN'):
            await run_workflow(graph, AttemptContext(port, model), 'h-controlled')
        port.drop_finish = False
        with self.assertRaisesRegex(AgentError, 'MODEL_OUTCOME_UNKNOWN'):
            await run_workflow(graph, AttemptContext(port, model), 'h-controlled')
        self.assertEqual(port.sends, 1)
        self.assertEqual(model.counts['planner'], 1)

    async def test_validation_callback_loss_does_not_resend_model(self):
        port, model, graph = FakeGo(), ScriptedModel(), build_graph(InMemorySaver())
        port.drop_accept = True
        with self.assertRaises(AgentError):
            await run_workflow(graph, AttemptContext(port, model), 'h-controlled')
        state = await run_workflow(graph, AttemptContext(port, model), 'h-controlled')
        self.assertEqual(state['phase'], 'done')
        self.assertEqual(port.sends, 4)

    async def test_cancel_at_boundary_never_dispatches_next_model(self):
        port = FakeGo()
        port.cancel_step = 'r_analyst_1'
        with self.assertRaisesRegex(AgentError, 'CONTROL_CANCELLED'):
            await self.run_case(port=port)
        self.assertEqual(port.sends, 1)
        self.assertIsNone(port.report)

    async def test_candidate_replay_rejects_tampered_documents_and_tool_values(self):
        state, port, _, _ = await self.run_case()
        docs = copy.deepcopy(state['documents'])
        docs['writer']['review_hash'] = 'b' * 64
        meta = {'run_id': 'h-controlled', 'workflow_version': WORKFLOW_VERSION, 'prompt_version': PROMPT_VERSION, 'model_mode': 'mock', 'model_calls': 4}
        with self.assertRaises(AgentError):
            port.effect('research_validate_candidate', 'bad', {'documents': docs, 'tool_results': state['tool_results'], 'metadata': meta})
        results = copy.deepcopy(state['tool_results'])
        results[0]['tool_result_ref'] = 'b' * 64
        with self.assertRaises(ValueError):
            port.effect('research_validate_candidate', 'bad', {'documents': state['documents'], 'tool_results': results, 'metadata': meta})

    async def test_checkpoint_whitelist_rejects_foreign_version_and_pending_node(self):
        _, _, _, graph = await self.run_case()
        config = {'configurable': {'thread_id': 'h-controlled'}}
        saved = await graph.aget_state(config)
        self.assertFalse(summarize_checkpoint(saved, 'other-run')['compatible'])
        await graph.aupdate_state(config, {'workflow_version': 'finrun-history-agent.1.0'})
        with self.assertRaisesRegex(AgentError, 'CHECKPOINT_VERSION_MISMATCH'):
            await run_workflow(graph, AttemptContext(FakeGo(), ScriptedModel()), 'h-controlled')


if __name__ == '__main__':
    unittest.main()
