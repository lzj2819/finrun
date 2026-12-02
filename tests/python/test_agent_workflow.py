from __future__ import annotations

from copy import deepcopy
import io
import json
from pathlib import Path
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "python"))

try:
    from langgraph.checkpoint.memory import InMemorySaver
    from finrun_agent.workflow import AttemptContext, build_graph, digest, run_workflow, validate_decision, first_messages, initial_state, model_request
    from finrun_agent.__main__ import validate_agent_bootstrap
    from finrun_agent.model import AgentError, DeepSeekModel, ModelConfig, strict_object
    from finrun_agent.reports import build_evidence
    from finrun_tools.metrics import calculate
    from finrun_tools.supplemental import calculate as supplement
    from finrun_tools.protocol import snapshot_hash
    HAS_AGENT_DEPENDENCIES = True
except ModuleNotFoundError:
    HAS_AGENT_DEPENDENCIES = False


def fixture():
    return json.loads((ROOT / "contracts/fixtures/tool_metrics_sample.json").read_text(encoding="utf-8"))["snapshot"]


def response(content=None, calls=None):
    message = {"role": "assistant", "content": content}
    if calls:
        message["tool_calls"] = calls
    return {"model": "controlled-model-no-network", "message": message,
            "finish_reason": "tool_calls" if calls else "stop", "usage": {"total_tokens": 3}}


def call(name="cashflow_analysis", identifier="call-1"):
    return {"id": identifier, "type": "function", "function": {"name": name, "arguments": json.dumps({
        "reason_code": "cashflow_quality" if name == "cashflow_analysis" else "leverage_structure",
        "evidence_ids": ["current.operating_cash_flow" if name == "cashflow_analysis" else "current.total_liabilities"]})}}


def stop():
    return response(json.dumps({"decision": "stop", "reason_code": "sufficient_evidence", "evidence_ids": ["revenue_yoy"]}))


def claims(snapshot):
    evidence = build_evidence(snapshot, calculate(snapshot))
    subject = evidence["subjects"]["revenue_yoy"]
    return {"snapshot_id": evidence["snapshot_id"], "input_hash": evidence["input_hash"], "observations": [
        {key: deepcopy(subject[key]) for key in ("subject_id", "value_decimal", "direction", "evidence_ids")}], "hypotheses": []}


class ControlledModel:
    model = "controlled-model-no-network"

    def __init__(self, responses):
        self.responses, self.requests = list(responses), []

    async def complete(self, request):
        self.requests.append(deepcopy(request))
        if not self.responses:
            raise AssertionError("Unexpected model request")
        result = self.responses.pop(0)
        if isinstance(result, Exception):
            raise result
        return deepcopy(result)


class ControlledGo:
    def __init__(self, snapshot):
        self.snapshot, self.calls, self.operations = snapshot, [], {}
        self.epoch, self.authority, self.model_sends, self.drop_finish_once = 1, {}, 0, False

    async def call(self, action, payload):
        self.calls.append((action, deepcopy(payload)))
        step = payload["step_id"]
        if action == "permit":
            token = f"context-secret-permit-{self.epoch}-{len(self.calls)}"
            self.authority[step] = token
            return {"step_id": step, "step_token": token}
        assert payload["step_token"] == self.authority[step], "Go rejects old or missing permit"
        if action == "fetch":
            return {"snapshot_id": self.snapshot["snapshot_id"], "snapshot_hash": snapshot_hash(self.snapshot), "snapshot": deepcopy(self.snapshot), "source_metadata": {}}
        if action == "metrics":
            return {"metrics_ref": "a" * 64, "result": calculate(self.snapshot)}
        if action == "tool":
            return {"tool_ref": digest(payload["tool_name"]), "result": supplement(self.snapshot, payload["tool_name"])}
        if action == "model_begin":
            key = payload["logical_key"]
            previous = self.operations.get(key)
            if previous:
                assert previous["input_hash"] == payload["input_hash"]
                return {"operation_id": key, "dispatch": False, "response": previous["response"], "model_ref": previous["ref"]}
            if self.model_sends >= 6:
                raise AgentError("MODEL_BUDGET_EXHAUSTED")
            self.model_sends += 1
            self.operations[key] = {"input_hash": payload["input_hash"], "response": None}
            return {"operation_id": key, "dispatch": True, "response": None, "model_ref": None}
        if action == "model_finish":
            saved = self.operations[payload["operation_id"]]
            saved["response"], saved["ref"] = deepcopy(payload["response"]), digest(payload["response"])
            if self.drop_finish_once:
                self.drop_finish_once = False
                raise AgentError("CONTROLLED_RESPONSE_LOST")
            return {"model_ref": saved["ref"], "response": saved["response"]}
        if action == "model_error":
            return {"accepted": True}
        if action == "propose":
            assert set(payload) == {"step_id", "step_token", "claims", "model_refs", "supplemental_refs", "decision_trace"}
            return {"accepted": True, "report_ref": "b" * 64, "markdown_ref": "c" * 64}
        raise AssertionError(action)


@unittest.skipUnless(HAS_AGENT_DEPENDENCIES, "S4 Agent dependencies are verified in the Linux Agent image")
class AgentWorkflowTests(unittest.IsolatedAsyncioTestCase):
    async def execute(self, replies, go=None, saver=None):
        snapshot = fixture()
        go = go or ControlledGo(snapshot)
        model = ControlledModel(replies)
        saver = saver or InMemorySaver()
        result = await run_workflow(build_graph(saver), AttemptContext(go, model), "workflow-controlled-run")
        return result, go, model, saver

    async def test_model_may_stop_without_running_supplemental_tools(self):
        snapshot = fixture()
        snapshot["current"]["fields"]["operating_cash_flow"]["value_decimal"] = "40"
        snapshot["current"]["fields"]["total_liabilities"]["value_decimal"] = "400"
        final, go, model, saver = await self.execute([stop(), response(json.dumps(claims(snapshot)))], go=ControlledGo(snapshot))
        self.assertEqual(final["phase"], "done")
        self.assertEqual(final["supplemental"], {})
        self.assertEqual(go.model_sends, 2)
        self.assertNotIn("tool", [action for action, _ in go.calls])
        self.assertTrue(any(action == "propose" for action, _ in go.calls))
        history = [item async for item in build_graph(saver).aget_state_history({"configurable": {"thread_id": "workflow-controlled-run"}})]
        self.assertNotIn("context-secret", json.dumps([{ "values": item.values, "metadata": item.metadata} for item in history], default=str))
        self.assertTrue(all(request["extra_body"] == {"thinking": {"type": "disabled"}} for request in model.requests))

    async def test_user_research_questions_follow_frozen_rules_without_executing_tools(self):
        cash = fixture()
        cash["current"]["fields"]["total_liabilities"]["value_decimal"] = "400"
        debt = fixture()
        debt["current"]["fields"]["operating_cash_flow"]["value_decimal"] = "40"
        for snapshot, wanted, absent in ((cash, "cash_profit_reconciliation", "debt_period_structure"),
                                         (debt, "debt_period_structure", "cash_profit_reconciliation")):
            state = {**initial_state("controlled"), "snapshot": snapshot, "basics": calculate(snapshot)}
            prompt = first_messages(state)[-1]["content"]
            self.assertIn('"question_id":"' + wanted + '"', prompt)
            self.assertNotIn('"question_id":"' + absent + '"', prompt)
            self.assertIn("只能", prompt)
            self.assertIn("不能自己心算", prompt)
            self.assertIn("工具选择由你决定", prompt)
        neutral = deepcopy(debt)
        neutral["current"]["fields"]["total_liabilities"]["value_decimal"] = "400"
        prompt = first_messages({**initial_state("controlled"), "snapshot": neutral, "basics": calculate(neutral)})[-1]["content"]
        self.assertIn('"question_id":"base_screening_review"', prompt)
        self.assertNotIn('"question_id":"cash_profit_reconciliation"', prompt)
        self.assertNotIn('"question_id":"debt_period_structure"', prompt)
        state = {**initial_state("controlled"), "phase": "decision", "snapshot": cash, "basics": calculate(cash)}
        allowed = model_request(state, "controlled")["tools"][0]["function"]["parameters"]["properties"]["evidence_ids"]["items"]["enum"]
        self.assertNotIn("operating_cash_flow_yoy.absolute_change", allowed)
        self.assertIn("operating_cash_flow_yoy", allowed)

    async def test_two_real_tool_messages_keep_original_call_ids_and_serial_order(self):
        final, go, model, _ = await self.execute([response(calls=[call()]), response(calls=[call("debt_analysis", "call-2")]), response(json.dumps(claims(fixture())))])
        self.assertEqual(set(final["supplemental"]), {"cashflow_analysis", "debt_analysis"})
        self.assertEqual(go.model_sends, 3)
        for index, identifier in ((1, "call-1"), (2, "call-2")):
            messages = model.requests[index]["messages"]
            assistant_index = next(i for i, message in enumerate(messages) if message.get("tool_calls", [{}])[0].get("id") == identifier)
            self.assertEqual(messages[assistant_index + 1]["role"], "tool")
            self.assertEqual(messages[assistant_index + 1]["tool_call_id"], identifier)
        self.assertEqual([payload["tool_name"] for action, payload in go.calls if action == "tool"], ["cashflow_analysis", "debt_analysis"])

    async def test_batch_is_validated_before_any_tool_executes(self):
        bad = response(calls=[call(), call("unknown_tool", "call-2")])
        final, go, model, _ = await self.execute([bad, stop(), response(json.dumps(claims(fixture())))])
        self.assertNotIn("tool", [action for action, _ in go.calls])
        self.assertEqual(go.model_sends, 3)
        self.assertEqual(final["decision_trace"][0]["decision"], "stop")
        self.assertNotIn("tool_calls", model.requests[1]["messages"][-1])
        self.assertIn("真实tool_calls", model.requests[1]["messages"][-1]["content"])

    async def test_corrections_are_bounded_by_two_decisions_and_six_total_sends(self):
        invalid = response("{}")
        valid = response(json.dumps(claims(fixture())))
        final, go, _, _ = await self.execute([invalid, response(calls=[call()]), invalid, response(calls=[call("debt_analysis", "call-2")]), invalid, valid])
        self.assertEqual(go.model_sends, 6)
        self.assertEqual(final["model_calls"], 6)
        self.assertEqual(set(go.operations), {"decide_1", "decide_1_retry", "decide_2", "decide_2_retry", "explain", "explain_retry"})
        self.assertEqual(len(final["decision_trace"]), 2)

    async def test_invalid_claims_never_reach_propose(self):
        wrong = claims(fixture())
        wrong["observations"][0]["value_decimal"] = "9999"
        go = ControlledGo(fixture())
        with self.assertRaisesRegex(AgentError, "MODEL_CORRECTION_EXHAUSTED"):
            await self.execute([stop(), response(json.dumps(wrong)), response(json.dumps(wrong))], go=go)
        self.assertNotIn("propose", [action for action, _ in go.calls])

    async def test_claim_correction_identifies_real_overlong_observations_and_keeps_evidence(self):
        snapshot = fixture()
        evidence = build_evidence(snapshot, calculate(snapshot))
        oversized = claims(snapshot)
        oversized["observations"] = [{key: deepcopy(subject[key]) for key in
                                      ("subject_id", "value_decimal", "direction", "evidence_ids")}
                                     for subject in evidence["subjects"].values()]
        self.assertGreater(len(oversized["observations"]), 12)
        final, go, model, _ = await self.execute([stop(), response(json.dumps(oversized)), response(json.dumps(claims(snapshot)))])
        correction = model.requests[-1]["messages"][-1]["content"]
        self.assertIn('"error_code":"CLAIMS_SCHEMA_INVALID"', correction)
        self.assertIn('"path":"observations"', correction)
        self.assertIn('"observations_received":' + str(len(oversized["observations"])), correction)
        self.assertIn('"required_count":"1..12"', correction)
        self.assertTrue(any(evidence["input_hash"] in message.get("content", "") and "subjects" in message.get("content", "")
                            for message in model.requests[-1]["messages"]))
        self.assertEqual(go.model_sends, 3)
        self.assertEqual(final["phase"], "done")

    async def test_claim_correction_gives_exact_mismatch_path_and_canonical_expected_value(self):
        wrong = claims(fixture())
        wrong["observations"][0]["value_decimal"] = "9999"
        final, _, model, _ = await self.execute([stop(), response(json.dumps(wrong)), response(json.dumps(claims(fixture())))])
        correction = model.requests[-1]["messages"][-1]["content"]
        self.assertIn('"error_code":"CLAIM_VALUE_MISMATCH"', correction)
        self.assertIn('"path":"observations[0].value_decimal"', correction)
        self.assertIn('"expected":"-0.1"', correction)
        self.assertEqual(final["phase"], "done")

    async def test_saved_model_response_is_reused_after_checkpoint_gap_with_new_permit(self):
        go, saver = ControlledGo(fixture()), InMemorySaver()
        go.drop_finish_once = True
        model = ControlledModel([stop(), response(json.dumps(claims(fixture())))])
        graph = build_graph(saver)
        with self.assertRaisesRegex(AgentError, "CONTROLLED_RESPONSE_LOST"):
            await run_workflow(graph, AttemptContext(go, model), "workflow-controlled-run")
        go.epoch = 2
        go.authority.clear()
        final = await run_workflow(build_graph(saver), AttemptContext(go, model), "workflow-controlled-run")
        self.assertEqual(final["phase"], "done")
        self.assertEqual(len(model.requests), 2)
        self.assertEqual(go.model_sends, 2)
        begins = [payload for action, payload in go.calls if action == "model_begin" and payload["logical_key"] == "decide_1"]
        self.assertEqual(len(begins), 2)
        self.assertNotEqual(begins[0]["step_token"], begins[1]["step_token"])

    async def test_sdk_failure_records_local_request_end_and_does_not_publish(self):
        go = ControlledGo(fixture())
        with self.assertRaisesRegex(AgentError, "MODEL_AUTHENTICATION"):
            await self.execute([AgentError("MODEL_AUTHENTICATION")], go=go)
        errors = [payload for action, payload in go.calls if action == "model_error"]
        self.assertEqual(errors[0]["error_code"], "MODEL_AUTHENTICATION")
        self.assertEqual(go.model_sends, 1)
        self.assertNotIn("propose", [action for action, _ in go.calls])

    async def test_duplicate_json_keys_and_bootstrap_secret_repr_are_rejected_or_hidden(self):
        with self.assertRaises(AgentError):
            strict_object('{"x":1,"x":2}')
        raw = {"protocol_version": 2, "run_id": "run-1", "attempt_id": "attempt-1", "epoch": 1,
               "attempt_token": "a" * 40, "go_url": "http://runtime:8080", "model_key": "controlled-key",
               "model_name": "deepseek-flash", "checkpoint_dsn": "postgresql://graph:controlled@postgres:5432/finrun"}
        bootstrap = validate_agent_bootstrap(raw)
        self.assertNotIn("controlled", repr(bootstrap))
        self.assertEqual(bootstrap.model_proxy, "")
        with self.assertRaises(AgentError):
            validate_agent_bootstrap({**raw, "unexpected": "field"})

    async def test_public_async_sdk_disables_retries_and_discards_reasoning_fields(self):
        model = DeepSeekModel(ModelConfig("controlled-not-a-user-key"))
        dumped = {"role": "assistant", "content": "{}", "reasoning_content": "internal-not-stored", "tool_calls": None}
        completed = SimpleNamespace(model="actual-controlled-model", choices=[SimpleNamespace(
            finish_reason="stop", message=SimpleNamespace(model_dump=lambda **kwargs: dumped))],
            usage=SimpleNamespace(model_dump=lambda **kwargs: {"total_tokens": 4}))
        try:
            self.assertEqual(model._client.max_retries, 0)
            with patch.object(model._client.chat.completions, "create", new=AsyncMock(return_value=completed)) as create:
                request = {"model": "deepseek-flash", "stream": False, "messages": [{"role": "user", "content": "controlled"}]}
                result = await model.complete(request)
                create.assert_awaited_once_with(**request)
            self.assertEqual(set(result), {"model", "message", "usage", "finish_reason"})
            self.assertEqual(result["model"], "actual-controlled-model")
            self.assertNotIn("reasoning_content", result["message"])
        finally:
            await model.close()

    async def test_sdk_diagnostics_cannot_expose_exception_text_or_credentials(self):
        model = DeepSeekModel(ModelConfig("controlled-not-a-user-key"))
        try:
            with patch.object(model._client.chat.completions, "create", new=AsyncMock(side_effect=RuntimeError("controlled-secret-error"))):
                with self.assertRaises(AgentError) as caught:
                    await model.complete({"model": "deepseek-flash", "stream": False, "messages": []})
                self.assertEqual(str(caught.exception), "MODEL_SDK_INTERNAL")
                self.assertNotIn("secret", str(caught.exception))
        finally:
            await model.close()

    async def test_provider_tool_index_is_normalized_before_actual_workflow_validation(self):
        model = DeepSeekModel(ModelConfig("controlled-not-a-user-key"))
        selected = call()
        selected["index"] = 0
        selected["function"]["provider_metadata"] = "transport-only"
        replies = [response(calls=[selected]), stop(), response(json.dumps(claims(fixture())))]
        def sdk_completion(reply):
            return SimpleNamespace(model=reply["model"], choices=[SimpleNamespace(
                finish_reason=reply["finish_reason"], message=SimpleNamespace(model_dump=lambda **kwargs: deepcopy(reply["message"])))],
                usage=SimpleNamespace(model_dump=lambda **kwargs: {"total_tokens": 4}))
        go = ControlledGo(fixture())
        try:
            with patch.object(model._client.chat.completions, "create", new=AsyncMock(side_effect=[sdk_completion(reply) for reply in replies])):
                final = await run_workflow(build_graph(InMemorySaver()), AttemptContext(go, model), "workflow-controlled-run")
            self.assertIn("cashflow_analysis", final["supplemental"])
            self.assertEqual(go.model_sends, 3)
            saved = go.operations["decide_1"]["response"]["message"]["tool_calls"][0]
            self.assertEqual(set(saved), {"id", "type", "function"})
            self.assertEqual(set(saved["function"]), {"name", "arguments"})
            self.assertEqual(saved["function"]["arguments"], selected["function"]["arguments"])
        finally:
            await model.close()

    async def test_sdk_transport_projection_does_not_drop_invalid_business_arguments(self):
        model = DeepSeekModel(ModelConfig("controlled-not-a-user-key"))
        selected = call()
        selected["index"] = 0
        arguments = json.loads(selected["function"]["arguments"])
        arguments["owner"] = "foreign-owner"
        selected["function"]["arguments"] = json.dumps(arguments)
        dumped = response(calls=[selected])["message"]
        completed = SimpleNamespace(model="controlled", choices=[SimpleNamespace(
            finish_reason="tool_calls", message=SimpleNamespace(model_dump=lambda **kwargs: dumped))], usage=None)
        try:
            with patch.object(model._client.chat.completions, "create", new=AsyncMock(return_value=completed)):
                normalized = await model.complete({"model": "deepseek-flash", "stream": False, "messages": []})
            state = {**initial_state("controlled"), "snapshot": fixture(), "basics": calculate(fixture())}
            with self.assertRaisesRegex(AgentError, "MODEL_TOOL_ARGUMENTS"):
                validate_decision(state, normalized["message"])
            self.assertEqual(normalized["message"]["tool_calls"][0]["function"]["arguments"], selected["function"]["arguments"])
        finally:
            await model.close()

    async def test_stop_after_tool_requires_namespaced_catalog_ids_and_feedback_corrects(self):
        bad_stop = response(json.dumps({"decision": "stop", "reason_code": "sufficient_evidence", "evidence_ids": [
            "cashflow_profit_gap", "operating_cash_flow_change_amount"]}))
        valid_stop = response(json.dumps({"decision": "stop", "reason_code": "sufficient_evidence", "evidence_ids": [
            "cashflow_analysis.cashflow_profit_gap", "cashflow_analysis.operating_cash_flow_change_amount"]}))
        final, go, model, _ = await self.execute([response(calls=[call()]), bad_stop, valid_stop,
                                                response(json.dumps(claims(fixture())))])
        fresh_catalog = model.requests[1]["messages"][-1]["content"]
        self.assertIn('"completed_tools":["cashflow_analysis"]', fresh_catalog)
        self.assertIn('"stop_allowed_evidence_ids"', fresh_catalog)
        self.assertIn('"tool_argument_allowed_evidence_ids"', fresh_catalog)
        self.assertIn('"cashflow_analysis.cashflow_profit_gap"', fresh_catalog)
        corrected = model.requests[2]["messages"][-1]["content"]
        self.assertIn('"error_code":"MODEL_EVIDENCE_UNKNOWN"', corrected)
        self.assertIn('"unknown_id":"cashflow_profit_gap"', corrected)
        self.assertIn('"path":"stop.evidence_ids[0]"', corrected)
        self.assertIn('"matching_catalog_ids":["cashflow_analysis.cashflow_profit_gap"]', corrected)
        self.assertEqual(go.model_sends, 4)
        self.assertEqual(final["decision_trace"][-1]["evidence_ids"], [
            "cashflow_analysis.cashflow_profit_gap", "cashflow_analysis.operating_cash_flow_change_amount"])
        self.assertEqual(final["phase"], "done")

    async def test_decision_argument_feedback_identifies_keys_reason_and_allowed_catalog(self):
        invalid = call()
        invalid["function"]["arguments"] = json.dumps({"reason_code": "wrong-reason", "evidence_ids": ["invented"], "owner": "foreign"})
        final, _, model, _ = await self.execute([response(calls=[invalid]), response(calls=[call()]), stop(),
                                               response(json.dumps(claims(fixture())))])
        feedback = model.requests[1]["messages"][-1]["content"]
        self.assertIn('"allowed_keys":["evidence_ids","reason_code"]', feedback)
        self.assertIn('"path":"tool_calls[0].function.arguments.reason_code"', feedback)
        self.assertIn('"expected":"cashflow_quality"', feedback)
        self.assertIn('"unknown_id":"invented"', feedback)
        self.assertIn('"remaining_tools":2', feedback)
        self.assertEqual(final["phase"], "done")


if __name__ == "__main__":
    unittest.main()
