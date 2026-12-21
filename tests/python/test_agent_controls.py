from __future__ import annotations

from copy import deepcopy
from contextlib import asynccontextmanager
from importlib.util import find_spec
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "python"))

try:
    from langgraph.checkpoint.memory import InMemorySaver
    from finrun_agent.__main__ import AgentBootstrap, ControlClient, agent_main
    from finrun_agent.model import AgentError, PauseRequested
    from finrun_agent.workflow import AttemptContext, PROMPT_VERSION, WORKFLOW_VERSION, WorkflowPaused, build_graph, run_workflow, summarize_checkpoint
    from finrun_worker.driver import validate_bootstrap
    from test_agent_workflow import ControlledGo, ControlledModel, claims, fixture, response, stop
    HAS_DEPENDENCIES = True
except ModuleNotFoundError:
    HAS_DEPENDENCIES = False

try:
    HAS_POSTGRES_DEPENDENCY = find_spec("langgraph.checkpoint.postgres.aio") is not None
except (ModuleNotFoundError, ValueError):
    HAS_POSTGRES_DEPENDENCY = False


def snapshot_for_run():
    value = fixture()
    value["snapshot_id"] = "workflow-controlled-run"
    return value


class ControlledPauseGo(ControlledGo if HAS_DEPENDENCIES else object):
    def __init__(self, snapshot, pause_step=None):
        super().__init__(snapshot)
        self.pause_step = pause_step

    async def call(self, action, payload):
        if action == "permit" and payload["step_id"] == self.pause_step:
            self.calls.append((action, deepcopy(payload)))
            raise PauseRequested()
        if action == "model_begin":
            previous = self.operations.get(payload["logical_key"])
            if previous is not None and previous["response"] is None:
                raise AgentError("MODEL_OUTCOME_UNKNOWN")
        return await super().call(action, payload)


@unittest.skipUnless(HAS_DEPENDENCIES, "S5 control tests run in the Linux Agent image")
class AgentControlTests(unittest.IsolatedAsyncioTestCase):
    async def test_pause_before_fetch_keeps_durable_interrupt_and_runs_no_effect(self):
        go, model, saver = ControlledPauseGo(snapshot_for_run(), "fetch"), ControlledModel([]), InMemorySaver()
        with self.assertRaises(WorkflowPaused) as caught:
            await run_workflow(build_graph(saver), AttemptContext(go, model), "workflow-controlled-run")
        summary = caught.exception.checkpoint
        self.assertEqual(summary["resume_kind"], "interrupt")
        self.assertEqual(summary["phase"], "fetch")
        self.assertIsNone(summary["snapshot_hash"])
        self.assertEqual(summary["next"], ["gate"])
        self.assertEqual([action for action, _ in go.calls], ["permit"])
        self.assertEqual(model.requests, [])

    @unittest.skipUnless(HAS_POSTGRES_DEPENDENCY, "Requires langgraph-checkpoint-postgres; verified in the Linux Agent image")
    async def test_pause_main_closes_model_and_returns_only_seven_safe_summary_keys(self):
        bootstrap = validate_bootstrap({"protocol_version": 1, "run_id": "workflow-controlled-run", "attempt_id": "attempt-one", "epoch": 1,
                                        "attempt_token": "a" * 40, "go_url": "http://runtime:8080"})
        saver, go = InMemorySaver(), ControlledPauseGo(snapshot_for_run(), "fetch")
        model = ControlledModel([])
        closed = []
        async def close():
            closed.append(True)
        model.close = close
        @asynccontextmanager
        async def checkpoint(_):
            yield saver
        with patch("finrun_agent.__main__.build_model", return_value=model), patch("finrun_agent.__main__.ControlClient", return_value=go), patch(
                "langgraph.checkpoint.postgres.aio.AsyncPostgresSaver.from_conn_string", side_effect=checkpoint):
            summary = await agent_main(AgentBootstrap(bootstrap, "controlled-key", "controlled-model", "postgresql://cp:controlled@postgres/finrun", "", reviewer_model=""))
        self.assertEqual(set(summary), {"protocol_version", "run_id", "attempt_id", "status", "snapshot_id", "snapshot_hash", "metrics_ref"})
        self.assertEqual(summary["status"], "paused")
        self.assertEqual((summary["snapshot_id"], summary["snapshot_hash"], summary["metrics_ref"]), ("", "", ""))
        self.assertEqual(closed, [True])
        self.assertNotIn("controlled-key", json.dumps(summary))

    async def test_pause_after_model_reply_waits_for_saved_checkpoint_and_resume_keeps_inputs(self):
        snapshot = snapshot_for_run()
        go, model, saver = ControlledPauseGo(snapshot, "explain"), ControlledModel([stop()]), InMemorySaver()
        with self.assertRaises(WorkflowPaused) as caught:
            await run_workflow(build_graph(saver), AttemptContext(go, model), "workflow-controlled-run")
        summary = caught.exception.checkpoint
        self.assertEqual(summary["phase"], "explain")
        self.assertEqual(len(summary["model_refs"]), 1)
        self.assertIsNotNone(go.operations["decide_1"]["response"])
        self.assertEqual(go.model_sends, 1)
        self.assertNotIn("model_error", [action for action, _ in go.calls])
        old_hash, old_ref = summary["snapshot_hash"], summary["model_refs"][0]
        go.pause_step, go.epoch = None, 2
        go.authority.clear()
        model = ControlledModel([response(json.dumps(claims(snapshot)))])
        final = await run_workflow(build_graph(saver), AttemptContext(go, model), "workflow-controlled-run")
        self.assertEqual(final["snapshot_hash"], old_hash)
        self.assertEqual(final["model_refs"][0], old_ref)
        self.assertEqual(go.model_sends, 2)
        self.assertEqual(sum(action == "fetch" for action, _ in go.calls), 1)
        self.assertEqual(sum(action == "metrics" for action, _ in go.calls), 1)
        self.assertEqual(len(model.requests), 1)

    async def test_pause_pending_effect_after_response_gap_does_not_reuse_old_permit(self):
        snapshot = snapshot_for_run()
        go, saver = ControlledPauseGo(snapshot), InMemorySaver()
        go.drop_finish_once = True
        model = ControlledModel([stop(), response(json.dumps(claims(snapshot)))])
        with self.assertRaisesRegex(AgentError, "CONTROLLED_RESPONSE_LOST"):
            await run_workflow(build_graph(saver), AttemptContext(go, model), "workflow-controlled-run")
        go.pause_step, go.epoch = "decide_1", 2
        go.authority.clear()
        with self.assertRaises(WorkflowPaused) as caught:
            await run_workflow(build_graph(saver), AttemptContext(go, model), "workflow-controlled-run")
        self.assertEqual(caught.exception.checkpoint["resume_kind"], "pending_effect")
        self.assertEqual(go.model_sends, 1)
        self.assertEqual(len(model.requests), 1)
        go.pause_step, go.epoch = None, 3
        final = await run_workflow(build_graph(saver), AttemptContext(go, model), "workflow-controlled-run")
        self.assertEqual(final["phase"], "done")
        self.assertEqual(go.model_sends, 2)
        self.assertEqual(len(model.requests), 2)
        begins = [payload for action, payload in go.calls if action == "model_begin" and payload["logical_key"] == "decide_1"]
        self.assertEqual(len(begins), 2)
        self.assertNotEqual(begins[0]["step_token"], begins[1]["step_token"])

    async def test_unknown_model_operation_cannot_trigger_a_blind_resend(self):
        snapshot = snapshot_for_run()
        go, saver = ControlledPauseGo(snapshot), InMemorySaver()
        model = ControlledModel([RuntimeError("CONTROLLED_PROCESS_LOSS")])
        with self.assertRaisesRegex(RuntimeError, "CONTROLLED_PROCESS_LOSS"):
            await run_workflow(build_graph(saver), AttemptContext(go, model), "workflow-controlled-run")
        self.assertEqual(go.model_sends, 1)
        go.epoch = 2
        go.authority.clear()
        replacement = ControlledModel([stop()])
        with self.assertRaisesRegex(AgentError, "MODEL_OUTCOME_UNKNOWN"):
            await run_workflow(build_graph(saver), AttemptContext(go, replacement), "workflow-controlled-run")
        self.assertEqual(replacement.requests, [])
        self.assertEqual(go.model_sends, 1)

    async def test_only_exact_permit_409_body_is_a_pause_signal(self):
        bootstrap = validate_bootstrap({"protocol_version": 1, "run_id": "run-one", "attempt_id": "attempt-one", "epoch": 1,
                                        "attempt_token": "a" * 40, "go_url": "http://runtime:8080"})
        for action, status, body, paused in (("permit", 409, b"STEP_PAUSE_REQUESTED\n", True),
                                            ("model_finish", 409, b"STEP_PAUSE_REQUESTED", False),
                                            ("permit", 422, b"STEP_PAUSE_REQUESTED", False),
                                            ("permit", 409, b"prefix STEP_PAUSE_REQUESTED", False),
                                            ("permit", 409, b"STEP_PAUSE_REQUESTED" + b" " * 200, False)):
            reply = SimpleNamespace(status=status, read=lambda amount, body=body: body[:amount])
            connection = SimpleNamespace(request=lambda *args, **kwargs: None, getresponse=lambda reply=reply: reply, close=lambda: None)
            with patch("finrun_agent.__main__.http.client.HTTPConnection", return_value=connection):
                with self.assertRaises(PauseRequested if paused else AgentError) as caught:
                    await ControlClient(bootstrap).call(action, {})
            self.assertEqual(caught.exception.code, "STEP_PAUSE_REQUESTED" if paused else "CONTROL_REJECTED")

    async def test_readonly_summary_contains_only_safe_metadata_and_marks_incompatibility(self):
        values = {"run_id": "workflow-controlled-run", "phase": "fetch", "workflow_version": WORKFLOW_VERSION,
                  "prompt_version": PROMPT_VERSION, "model_refs": [], "supplemental_refs": {},
                  "model_key": "context-secret-never-in-summary", "messages": [{"content": "context-secret-never-in-summary"}]}
        saved = SimpleNamespace(values=values, next=("gate",), tasks=(SimpleNamespace(interrupts=(SimpleNamespace(
            value={"step_id": "fetch", "input_hash": "a" * 64}),)),), config={"configurable": {"checkpoint_id": "aaaaaaaa-aaaa-aaaa-aaaa"}})
        summary = summarize_checkpoint(saved, "workflow-controlled-run")
        self.assertTrue(summary["compatible"])
        self.assertNotIn("context-secret", json.dumps(summary))
        self.assertNotIn("messages", summary)
        self.assertEqual(summary["resume_kind"], "interrupt")
        values["prompt_version"] = "context-secret-never-in-summary"
        summary = summarize_checkpoint(saved, "workflow-controlled-run")
        self.assertFalse(summary["compatible"])
        self.assertEqual(summary["resume_kind"], "incompatible")
        self.assertNotIn("context-secret", json.dumps(summary))
        values["prompt_version"], values["run_id"] = PROMPT_VERSION, "other-run"
        self.assertFalse(summarize_checkpoint(saved, "workflow-controlled-run")["identity_matches"])


if __name__ == "__main__":
    unittest.main()
