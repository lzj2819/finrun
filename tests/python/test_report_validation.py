"""Reject plausible but ungrounded financial claims before publication."""

from __future__ import annotations

import copy
import json
import subprocess
import sys
import unittest

from test_financial_metrics import ROOT, change, child_env, sample
from finrun_agent.reports import (ReportValidationError, build_evidence, build_report,
                                 render_markdown, validate_claims)
from finrun_tools.metrics import calculate
from finrun_tools.supplemental import calculate as supplemental


def metadata() -> dict:
    return {"run_id": "r_demo", "model": "test-double", "model_mode": "mock", "model_calls": 1,
            "generated_at": "2026-10-15T14:00:00+08:00"}


def claims_for(evidence: dict, subject: str = "revenue_yoy") -> dict:
    item = evidence["subjects"][subject]
    return {"snapshot_id": evidence["snapshot_id"], "input_hash": evidence["input_hash"],
            "observations": [{key: copy.deepcopy(item[key]) for key in ("subject_id", "value_decimal", "direction", "evidence_ids")}], "hypotheses": []}


class ReportTests(unittest.TestCase):
    def setUp(self) -> None:
        self.snapshot = sample()["snapshot"]
        self.basics = calculate(self.snapshot)
        self.evidence = build_evidence(self.snapshot, self.basics)
        self.claims = claims_for(self.evidence)

    def rejected(self, claims: dict, code: str) -> None:
        with self.assertRaises(ReportValidationError) as caught:
            validate_claims(claims, self.evidence)
        self.assertEqual(caught.exception.code, code)

    def test_correct_claims_render_canonical_program_values(self) -> None:
        self.claims["observations"][0]["value_decimal"] = "-0.1000"
        result = validate_claims(self.claims, self.evidence)
        self.assertEqual(result[0]["value_decimal"], "-0.1")
        report = build_report(self.snapshot, self.basics, {}, self.claims, metadata())
        self.assertEqual(report["quality"], "complete")
        self.assertFalse(report["formal_report"])
        self.assertIn("模拟输出", render_markdown(report))
        self.assertIn("原始 Decimal", render_markdown(report))

    def test_optional_monitor_references_are_copied_and_render_generation_baseline(self) -> None:
        original = metadata()
        ordinary = build_report(self.snapshot, self.basics, {}, self.claims, original)
        self.assertEqual(ordinary["metadata"], original)
        self.assertNotIn("生成时比较基准", render_markdown(ordinary))
        context = {"monitor_id": "m-demo", "version_id": "v-two", "comparison_baseline_report_id": "report-one"}
        report = build_report(self.snapshot, self.basics, {}, self.claims, original | {"monitor_context": context})
        context["version_id"] = "changed"
        self.assertEqual(report["metadata"]["monitor_context"]["version_id"], "v-two")
        rendered = render_markdown(report)
        self.assertIn("生成时比较基准报告：report-one", rendered)
        self.assertIn("规则变化事件由发布时基准单独判定", rendered)
        for empty in (None, ""):
            report = build_report(self.snapshot, self.basics, {}, self.claims, original | {"monitor_context": {
                "monitor_id": "m-demo", "version_id": "v-one", "comparison_baseline_report_id": empty}})
            self.assertIn("无；本次为初始基准", render_markdown(report))

    def test_monitor_metadata_rejects_unknown_keys_unsafe_ids_and_whole_baseline(self) -> None:
        good = {"monitor_id": "m-demo", "version_id": "v-two", "comparison_baseline_report_id": "report-one"}
        invalid = [None, {}, good | {"baseline_report": {}}, good | {"api_key": "test-only"}]
        for key in good:
            invalid.extend(good | {key: value} for value in ([], {}, True, "x" * 129, "../outside", "a\nb", "<script>"))
        invalid.extend(good | {key: ""} for key in ("monitor_id", "version_id"))
        for context in invalid:
            with self.subTest(context=context), self.assertRaises(ReportValidationError) as caught:
                build_report(self.snapshot, self.basics, {}, self.claims, metadata() | {"monitor_context": context})
            self.assertEqual(caught.exception.code, "REPORT_METADATA_INVALID")

    def test_wrong_number_direction_or_incomplete_evidence_rejected(self) -> None:
        for field, number, code in (("value_decimal", "0.1", "CLAIM_VALUE_MISMATCH"), ("direction", "increase", "CLAIM_DIRECTION_MISMATCH"), ("evidence_ids", ["current.revenue"], "CLAIM_EVIDENCE_MISMATCH")):
            claims = copy.deepcopy(self.claims)
            claims["observations"][0][field] = number
            self.rejected(claims, code)

    def test_missing_unknown_duplicate_or_cross_snapshot_claims_rejected(self) -> None:
        for field in ("snapshot_id", "input_hash"):
            claims = copy.deepcopy(self.claims)
            claims[field] = "another-task"
            self.rejected(claims, "CLAIMS_SNAPSHOT_MISMATCH")
        for subject in ("unknown_metric", "parent_net_profit"):
            claims = copy.deepcopy(self.claims)
            claims["observations"][0]["subject_id"] = subject
            self.rejected(claims, "CLAIM_SUBJECT_INVALID")
        claims = copy.deepcopy(self.claims)
        claims["observations"] *= 2
        self.rejected(claims, "CLAIM_SUBJECT_INVALID")

    def test_causal_free_text_extra_fields_and_nondecimal_numbers_fail(self) -> None:
        for patch in ({"explanation": "客户拖欠货款导致现金流恶化"}, {"reason": "客户拖欠货款"}):
            claims = copy.deepcopy(self.claims)
            claims["observations"][0].update(patch)
            self.rejected(claims, "CLAIMS_SCHEMA_INVALID")
        for number in (0.1, "NaN", "1e-1", True):
            claims = copy.deepcopy(self.claims)
            claims["observations"][0]["value_decimal"] = number
            self.rejected(claims, "CLAIM_VALUE_MISMATCH")

    def test_conditional_hypotheses_require_prevalidated_condition(self) -> None:
        code = "cashflow_timing_or_accrual"
        self.claims["hypotheses"] = [{"code": code, "evidence_ids": self.evidence["hypothesis_options"][code]["evidence_ids"]}]
        result = validate_claims(self.claims, self.evidence)
        self.assertIn("不能确认具体原因", result[-1]["text"])
        self.claims["hypotheses"][0]["code"] = "customers_late_payment"
        self.rejected(self.claims, "HYPOTHESIS_NOT_SUPPORTED")
        change(self.snapshot, "current", "operating_cash_flow", "20")
        evidence = build_evidence(self.snapshot, calculate(self.snapshot))
        claims = claims_for(evidence)
        claims["hypotheses"] = [{"code": code, "evidence_ids": ["current.net_profit", "current.operating_cash_flow"]}]
        with self.assertRaises(ReportValidationError) as caught:
            validate_claims(claims, evidence)
        self.assertEqual(caught.exception.code, "HYPOTHESIS_NOT_SUPPORTED")

    def test_tampered_or_other_snapshot_tool_output_rejected(self) -> None:
        tampered = copy.deepcopy(self.basics)
        tampered["metrics"]["revenue_yoy"]["value_decimal"] = "99"
        with self.assertRaises(ReportValidationError) as caught:
            build_evidence(self.snapshot, tampered)
        self.assertEqual(caught.exception.code, "BASICS_BINDING_MISMATCH")
        result = supplemental(self.snapshot, "cashflow_analysis")
        result["snapshot_id"] = "another-task"
        with self.assertRaises(ReportValidationError) as caught:
            build_evidence(self.snapshot, self.basics, {"cashflow_analysis": result})
        self.assertEqual(caught.exception.code, "SUPPLEMENTAL_BINDING_MISMATCH")
        result = supplemental(self.snapshot, "debt_analysis")
        result["uncovered_items"][0]["affects_quality"] = 1
        with self.assertRaises(ReportValidationError) as caught:
            build_evidence(self.snapshot, self.basics, {"debt_analysis": result})
        self.assertEqual(caught.exception.code, "SUPPLEMENTAL_BINDING_MISMATCH")

    def test_partial_and_nonapplicable_have_different_quality(self) -> None:
        change(self.snapshot, "previous", "operating_cash_flow", "0")
        basics = calculate(self.snapshot)
        evidence = build_evidence(self.snapshot, basics)
        report = build_report(self.snapshot, basics, {}, claims_for(evidence), metadata())
        self.assertEqual(report["quality"], "complete")
        self.assertEqual(report["metrics"]["operating_cash_flow_yoy"]["status"], "not_applicable")
        change(self.snapshot, "current", "net_profit", None)
        basics = calculate(self.snapshot)
        evidence = build_evidence(self.snapshot, basics)
        report = build_report(self.snapshot, basics, {}, claims_for(evidence), metadata())
        self.assertEqual(report["quality"], "partial")
        self.assertNotIn("current.net_profit", evidence["subjects"])

    def test_unconfirmed_prior_currency_cannot_be_described_as_yuan(self) -> None:
        self.snapshot["previous"]["currency"] = "unknown"
        basics = calculate(self.snapshot)
        evidence = build_evidence(self.snapshot, basics)
        self.assertNotIn("previous.revenue", evidence["subjects"])
        self.assertNotIn("revenue_yoy", evidence["subjects"])
        self.assertIn("current.revenue", evidence["subjects"])
        report = build_report(self.snapshot, basics, {}, claims_for(evidence, "current.revenue"), metadata())
        self.assertEqual(report["quality"], "partial")
        self.assertIn("unknown/yuan", render_markdown(report))

    def test_selected_debt_tool_marks_structure_missing_without_inventing_it(self) -> None:
        supplements = {"debt_analysis": supplemental(self.snapshot, "debt_analysis")}
        evidence = build_evidence(self.snapshot, self.basics, supplements)
        report = build_report(self.snapshot, self.basics, supplements, claims_for(evidence), metadata())
        self.assertEqual(report["quality"], "partial")
        rendered = render_markdown(report)
        self.assertIn("未覆盖：短期借款", rendered)
        self.assertIn("未估算、未填零", rendered)

    def test_model_failure_cannot_be_encoded_as_partial_success(self) -> None:
        for patch in ({"model_mode": "error"}, {"model_calls": 0, "model_mode": "live"}, {"model_calls": True}, {"model": ""}, {"generated_at": "2026-10-15T14:00:00"}, {"api_key": "not-a-key"}):
            with self.assertRaises(ReportValidationError) as caught:
                build_report(self.snapshot, self.basics, {}, self.claims, metadata() | patch)
            self.assertEqual(caught.exception.code, "REPORT_METADATA_INVALID")

    def test_untrusted_source_markup_is_escaped_and_not_a_link(self) -> None:
        self.snapshot["company"]["name"] = "<script>alert(1)</script> [click](javascript:alert(1))"
        self.snapshot["current"]["fields"]["revenue"]["source_ref"] = "javascript:alert(1)"
        basics = calculate(self.snapshot)
        evidence = build_evidence(self.snapshot, basics)
        report = build_report(self.snapshot, basics, {}, claims_for(evidence), metadata())
        rendered = render_markdown(report)
        self.assertNotIn("<script>", rendered)
        self.assertNotIn("](javascript:", rendered)

    def test_validate_report_cli_recomputes_all_inputs(self) -> None:
        meta = metadata() | {"monitor_context": {"monitor_id": "m-demo", "version_id": "v-two", "comparison_baseline_report_id": "report-one"}}
        request = sample() | {"tool_name": "validate_report", "report_input": {"basics": self.basics, "supplemental": {}, "claims": self.claims, "metadata": meta}}
        for tamper in (False, True):
            if tamper:
                request["report_input"]["basics"]["rules"]["R-04"]["state"] = "not_triggered"
            process = subprocess.run([sys.executable, "-m", "finrun_tools", "validate_report"], input=(json.dumps(request)+"\n").encode(), capture_output=True, env=child_env(), timeout=10)
            result = json.loads(process.stdout)
            self.assertEqual(result["status"], "error" if tamper else "ok")
            if tamper:
                self.assertEqual(result["error"]["code"], "BASICS_BINDING_MISMATCH")
            else:
                self.assertFalse(result["result"]["report"]["formal_report"])
                self.assertIn("六项基础指标", result["result"]["markdown"])
                self.assertEqual(result["result"]["report"]["metadata"]["monitor_context"], meta["monitor_context"])

    def test_successes_match_public_report_and_tool_schemas(self) -> None:
        try:
            from jsonschema import Draft202012Validator
            from referencing import Registry, Resource
        except ImportError:
            self.skipTest("Optional jsonschema package not installed")
        schemas = {path.name: json.loads(path.read_text(encoding="utf-8")) for path in (ROOT / "contracts/schemas").glob("*.json")}
        registry = Registry().with_resources((schema["$id"], Resource.from_contents(schema)) for schema in schemas.values() if "$id" in schema)
        report = build_report(self.snapshot, self.basics, {}, self.claims, metadata())
        Draft202012Validator(schemas["report.schema.json"], registry=registry).validate(report)
        for baseline in (None, "", "report-one"):
            context = {"monitor_id": "m-demo", "version_id": "v-two", "comparison_baseline_report_id": baseline}
            report = build_report(self.snapshot, self.basics, {}, self.claims, metadata() | {"monitor_context": context})
            Draft202012Validator(schemas["report.schema.json"], registry=registry).validate(report)
        for name in ("cashflow_analysis", "debt_analysis", "validate_report"):
            request = sample() | {"tool_name": name}
            if name == "validate_report":
                request["report_input"] = {"basics": self.basics, "supplemental": {}, "claims": self.claims, "metadata": metadata()}
            Draft202012Validator(schemas["tool-request.schema.json"], registry=registry).validate(request)
            process = subprocess.run([sys.executable, "-m", "finrun_tools", name], input=(json.dumps(request)+"\n").encode(), capture_output=True, env=child_env(), timeout=10)
            Draft202012Validator(schemas["tool-response.schema.json"], registry=registry).validate(json.loads(process.stdout))


if __name__ == "__main__":
    unittest.main()
