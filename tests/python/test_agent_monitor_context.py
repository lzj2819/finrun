"""Frozen monitoring context never enlarges current model evidence or routing."""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "python"))
from finrun_agent.model import AgentError, PauseRequested
from finrun_agent.monitor_context import MAX_CONTEXT_BYTES, validate_frozen_monitor_context
from finrun_tools.metrics import calculate

try:
    from langgraph.checkpoint.memory import InMemorySaver
    from finrun_agent.workflow import AttemptContext, WorkflowPaused, build_graph, run_workflow
    from test_agent_workflow import ControlledGo, ControlledModel, claims, response, stop
    HAS_GRAPH = True
except ModuleNotFoundError:
    HAS_GRAPH = False


def snapshot():
    return json.loads((ROOT / "contracts/fixtures/tool_metrics_sample.json").read_text(encoding="utf-8"))["snapshot"]


def monitor_context():
    snap = snapshot()
    basics = calculate(snap)
    return {"monitor_id": "monitor-controlled", "version_id": "version-controlled",
            "comparison_baseline_report_id": "baseline-controlled",
            "baseline_report": {"current_period": snap["current"]["period"],
                                "metrics": basics["metrics"], "rules": basics["rules"]}}


class FrozenMonitorContextTests(unittest.TestCase):
    def test_empty_context_has_no_ordinary_run_projection(self):
        self.assertEqual(validate_frozen_monitor_context({}), {})
        value = {"monitor_id": "m-one", "version_id": "v-one", "comparison_baseline_report_id": ""}
        self.assertEqual(validate_frozen_monitor_context(value), value)
        with self.assertRaisesRegex(AgentError, "MONITOR_CONTEXT_INVALID"):
            validate_frozen_monitor_context(None)

    def test_frozen_projection_is_copied_and_has_only_three_baseline_fields(self):
        value = monitor_context()
        frozen = validate_frozen_monitor_context(value)
        self.assertEqual(set(frozen["baseline_report"]), {"current_period", "metrics", "rules"})
        value["baseline_report"]["metrics"]["revenue_yoy"]["value_decimal"] = "999"
        self.assertEqual(frozen["baseline_report"]["metrics"]["revenue_yoy"]["value_decimal"], "-0.1")

    def test_context_rejects_unknown_fields_and_unsafe_reference(self):
        invalid = [monitor_context() | {"messages": []}, monitor_context() | {"source": {}},
                   monitor_context() | {"api_key": "controlled-not-a-key"}]
        for key in ("monitor_id", "version_id", "comparison_baseline_report_id"):
            invalid.extend(monitor_context() | {key: value} for value in (True, {}, [], "x" * 129, "a\nb", "../outside"))
        for value in invalid:
            with self.subTest(value=value), self.assertRaisesRegex(AgentError, "MONITOR_CONTEXT_INVALID"):
                validate_frozen_monitor_context(value)

    def test_baseline_reference_requires_matching_present_projection(self):
        missing = monitor_context()
        missing.pop("baseline_report")
        for value in (missing, monitor_context() | {"comparison_baseline_report_id": ""},
                      monitor_context() | {"baseline_report": None}):
            with self.assertRaisesRegex(AgentError, "MONITOR_CONTEXT_INVALID"):
                validate_frozen_monitor_context(value)

    def test_projection_rejects_free_text_fields_and_invalid_financial_shapes(self):
        mutations = []
        for key in ("messages", "metadata", "source"):
            value = monitor_context()
            value["baseline_report"][key] = {}
            mutations.append(value)
        value = monitor_context()
        value["baseline_report"]["metrics"]["revenue_yoy"]["value_decimal"] = 0.1
        mutations.append(value)
        value = monitor_context()
        value["baseline_report"]["metrics"]["revenue_yoy"]["api_key"] = "controlled-not-a-key"
        mutations.append(value)
        value = monitor_context()
        value["baseline_report"]["current_period"]["end"] = "2026-02-30"
        mutations.append(value)
        value = monitor_context()
        value["baseline_report"]["rules"]["R-03"]["state"] = "cleared"
        mutations.append(value)
        value = monitor_context()
        value["baseline_report"]["metrics"]["debt_ratio"]["evidence_ids"] = ["../credential"]
        mutations.append(value)
        for value in mutations:
            with self.assertRaisesRegex(AgentError, "MONITOR_CONTEXT_INVALID"):
                validate_frozen_monitor_context(value)

    def test_context_has_finite_utf8_and_size_bounds(self):
        value = monitor_context()
        for entry in value["baseline_report"]["metrics"].values():
            entry["reason"] = {"code": "controlled", "message": "界" * 4096}
        self.assertGreater(len(json.dumps(value, ensure_ascii=False).encode("utf-8")), MAX_CONTEXT_BYTES)
        with self.assertRaisesRegex(AgentError, "MONITOR_CONTEXT_INVALID"):
            validate_frozen_monitor_context(value)
        value = monitor_context()
        value["baseline_report"]["metrics"]["revenue_yoy"]["reason"] = {"code": "controlled", "message": "\ud800"}
        with self.assertRaisesRegex(AgentError, "MONITOR_CONTEXT_INVALID"):
            validate_frozen_monitor_context(value)


@unittest.skipUnless(HAS_GRAPH, "Durable graph cases run in the S6 Linux Agent image")
class MonitorGraphTests(unittest.IsolatedAsyncioTestCase):
    async def execute(self, context=None, *, pause=False):
        snap = snapshot()
        class Go(ControlledGo):
            pause_metrics = pause
            async def call(self, action, payload):
                if action == "permit" and payload["step_id"] == "metrics" and self.pause_metrics:
                    raise PauseRequested()
                reply = await super().call(action, payload)
                if action == "fetch" and context is not None:
                    reply["monitor_context"] = context
                return reply
        go = Go(snap)
        model = ControlledModel([stop(), response(json.dumps(claims(snap)))])
        saver = InMemorySaver()
        graph = build_graph(saver)
        if pause:
            with self.assertRaises(WorkflowPaused):
                await run_workflow(graph, AttemptContext(go, model), "workflow-controlled-run")
            paused = await graph.aget_state({"configurable": {"thread_id": "workflow-controlled-run"}})
            self.assertEqual(paused.values["monitor_context"], context)
            self.assertEqual(paused.values["phase"], "metrics")
            go.pause_metrics = False
        final = await run_workflow(graph, AttemptContext(go, model), "workflow-controlled-run")
        return final, go, model, saver

    async def test_fetch_context_persists_across_pause_resume_without_refetch_or_model_evidence(self):
        context = monitor_context()
        expected = deepcopy(context)
        final, go, model, saver = await self.execute(context, pause=True)
        self.assertEqual(final["monitor_context"], expected)
        self.assertEqual([action for action, _ in go.calls].count("fetch"), 1)
        for request in model.requests:
            encoded = json.dumps(request)
            self.assertNotIn("baseline-controlled", encoded)
            self.assertNotIn("monitor-controlled", encoded)
            self.assertNotIn("version-controlled", encoded)
        context["baseline_report"]["metrics"]["revenue_yoy"]["value_decimal"] = "999"
        self.assertEqual(final["monitor_context"], expected)
        saved = await build_graph(saver).aget_state({"configurable": {"thread_id": "workflow-controlled-run"}})
        self.assertEqual(saved.values["monitor_context"], expected)
        ordinary, _, ordinary_model, _ = await self.execute()
        self.assertNotIn("monitor_context", ordinary)
        self.assertEqual(model.requests, ordinary_model.requests)

    async def test_invalid_fetch_context_stops_before_metrics_or_model(self):
        context = monitor_context() | {"credential": "controlled-not-a-key"}
        with self.assertRaisesRegex(AgentError, "MONITOR_CONTEXT_INVALID"):
            await self.execute(context)

    async def test_explicit_empty_fetch_context_does_not_add_state(self):
        final, _, _, _ = await self.execute({})
        self.assertNotIn("monitor_context", final)


if __name__ == "__main__":
    unittest.main()
