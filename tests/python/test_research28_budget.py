"""Four-role budget and correction decisions, with no external model calls."""
import sys
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "python"))

from finrun_agent.model import AgentError
from finrun_agent.research_v28 import workflow


class ResearchBudgetTests(unittest.IsolatedAsyncioTestCase):
    async def outcome(self, state, result):
        ctx = SimpleNamespace(model=SimpleNamespace(model='test'), _permit=('step', 'hash'),
                              action=AsyncMock(return_value={'result': result, 'tool_ref': 'receipt'}))
        with patch.object(workflow, 'plan', return_value=('step', 'hash', {})):
            return await workflow.effect(state, SimpleNamespace(context=ctx))

    def pending(self, phase, limit, used):
        return dict(workflow.initial_state('test'), phase=phase, model_calls=used,
                    model_budget_limit=limit, pending_model_step='r_' + phase + '_1')

    async def test_four_sends_cannot_pay_for_repair_and_finish_review(self):
        result = {'accepted': False, 'error_code': 'RESEARCH_NODE_SCHEMA'}
        for used, phase in enumerate(workflow.ROLES, start=1):
            with self.subTest(phase=phase):
                with self.assertRaisesRegex(AgentError, 'RESEARCH_TOTAL_SEND_LIMIT'):
                    await self.outcome(self.pending(phase, 4, used), result)
                update = await self.outcome(self.pending(phase, 5, used), result)
                self.assertEqual(update['attempts'][phase], 2)
                self.assertIsNone(update['pending_model_step'])

    async def test_failed_attempt_never_sends_if_budget_cannot_reach_publication(self):
        state = self.pending('analyst', 4, 2)
        state['pending_model_step'] = None
        with patch.object(workflow, 'bound_model', new_callable=AsyncMock) as send:
            with self.assertRaisesRegex(AgentError, 'RESEARCH_TOTAL_SEND_LIMIT'):
                await self.outcome(state, {})
            send.assert_not_awaited()

    async def test_review_revision_requires_two_more_roles_and_interpretation(self):
        state = self.pending('reviewer', 5, 3)
        state['documents'] = {'analyst': {}}
        review = SimpleNamespace(status='revise', model_dump=lambda **_: {})
        with patch.object(workflow, 'session_for'), patch.object(workflow, 'validate_node_output', return_value=review):
            with self.assertRaisesRegex(AgentError, 'RESEARCH_CORRECTION_EXHAUSTED'):
                await self.outcome(state, {'accepted': True, 'document': {}})
            state['model_budget_limit'] = 7
            retry = await self.outcome(state, {'accepted': True, 'document': {}})
            self.assertEqual(retry['phase'], 'analyst')
            self.assertEqual(retry['repairs_used'], 2)

    async def test_same_failure_and_evidence_stop_a_repeated_correction(self):
        state = self.pending('analyst', 7, 3)
        feedback = {'report_ref': 'a' * 64}
        state.update(correction_feedback=feedback, correction_code='RESEARCH_NODE_SCHEMA')
        state['attempts']['analyst'] = 2
        response = {'accepted': False, 'error_code': 'RESEARCH_NODE_SCHEMA', 'repair_feedback': feedback}
        with self.assertRaisesRegex(AgentError, 'RESEARCH_REPAIR_EXHAUSTED'):
            await self.outcome(state, response)
        response['repair_feedback'] = {'report_ref': 'b' * 64}
        update = await self.outcome(state, response)
        self.assertEqual(update['attempts']['analyst'], 3)
