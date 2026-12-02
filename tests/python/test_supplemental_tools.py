"""Deterministic supplemental semantics and immutable protocol binding."""

from __future__ import annotations

import json
import subprocess
import sys
import unittest

from test_financial_metrics import change, child_env, sample
from finrun_tools.protocol import ProtocolError, snapshot_hash, validate_request
from finrun_tools.supplemental import calculate


class SupplementalTests(unittest.TestCase):
    def setUp(self) -> None:
        self.snapshot = sample()["snapshot"]

    def test_cashflow_uses_consolidated_profit_and_yuan_delta(self) -> None:
        result = calculate(self.snapshot, "cashflow_analysis")
        self.assertEqual(result["input_hash"], snapshot_hash(self.snapshot))
        metrics = result["metrics"]
        self.assertEqual(metrics["cashflow_profit_gap"]["value_decimal"], "-120")
        self.assertEqual(metrics["operating_cash_flow_change_amount"]["value_decimal"], "-70")
        self.assertEqual(metrics["cashflow_profit_coverage"]["value_decimal"], "-0.2")
        self.assertEqual(result["data_quality"], "complete")
        self.assertTrue(all(item["affects_quality"] is False for item in result["uncovered_items"]))

    def test_debt_ratio_change_is_not_percentage_growth(self) -> None:
        result = calculate(self.snapshot, "debt_analysis")
        self.assertEqual(result["metrics"]["previous_debt_ratio"]["value_decimal"], "0.6")
        self.assertEqual(result["metrics"]["debt_ratio_change"]["value_decimal"], "0.1")
        self.assertEqual(result["data_quality"], "partial")
        self.assertEqual({item["field_id"] for item in result["uncovered_items"]}, {"short_term_borrowings", "long_term_borrowings", "monetary_funds"})

    def test_nonpositive_cashflow_base_keeps_absolute_delta(self) -> None:
        change(self.snapshot, "previous", "operating_cash_flow", "-10")
        result = calculate(self.snapshot, "cashflow_analysis")
        self.assertEqual(result["metrics"]["operating_cash_flow_yoy"]["status"], "not_applicable")
        self.assertEqual(result["metrics"]["operating_cash_flow_change_amount"]["value_decimal"], "-10")
        self.assertEqual(result["data_quality"], "complete")

    def test_missing_cashflow_is_unknown_never_zero(self) -> None:
        change(self.snapshot, "current", "operating_cash_flow", None)
        result = calculate(self.snapshot, "cashflow_analysis")
        self.assertEqual(result["data_quality"], "partial")
        self.assertIsNone(result["metrics"]["cashflow_profit_gap"]["value_decimal"])
        self.assertEqual(result["metrics"]["cashflow_profit_gap"]["reason"]["code"], "FIELD_MISSING")

    def test_noncomparable_prior_period_blocks_both_debt_comparisons(self) -> None:
        self.snapshot["previous"]["period"]["end"] = "2025-03-31"
        self.snapshot["previous"]["period"]["type"] = "Q1"
        result = calculate(self.snapshot, "debt_analysis")
        self.assertEqual(result["metrics"]["debt_ratio"]["status"], "available")
        for name in ("previous_debt_ratio", "debt_ratio_change"):
            self.assertEqual(result["metrics"][name]["status"], "unknown")
            self.assertIsNone(result["metrics"][name]["value_decimal"])

    def test_zero_previous_assets_is_inapplicable_not_fabricated(self) -> None:
        change(self.snapshot, "previous", "total_assets", "0")
        result = calculate(self.snapshot, "debt_analysis")
        self.assertEqual(result["metrics"]["previous_debt_ratio"]["status"], "not_applicable")
        self.assertIsNone(result["metrics"]["debt_ratio_change"]["value_decimal"])

    def test_supplemental_cli_retains_request_and_snapshot_identity(self) -> None:
        for name in ("cashflow_analysis", "debt_analysis"):
            request = sample()
            request["tool_name"] = name
            process = subprocess.run([sys.executable, "-m", "finrun_tools", name], input=(json.dumps(request)+"\n").encode(), capture_output=True, env=child_env(), timeout=10)
            self.assertEqual(process.returncode, 0, process.stderr)
            result = json.loads(process.stdout)
            self.assertEqual(result["tool_name"], name)
            self.assertEqual(result["input_hash"], request["input_hash"])
            self.assertEqual(result["result"], calculate(request["snapshot"], name))

    def test_wrong_entrypoint_unknown_tool_and_unbound_extra_params_fail(self) -> None:
        request = sample()
        request["tool_name"] = "cashflow_analysis"
        process = subprocess.run([sys.executable, "-m", "finrun_tools", "debt_analysis"], input=(json.dumps(request)+"\n").encode(), capture_output=True, env=child_env(), timeout=10)
        self.assertEqual(json.loads(process.stdout)["error"]["code"], "TOOL_IDENTITY_MISMATCH")
        for extra in ("stock_code", "shell", "reason_code", "snapshot_id"):
            request = sample() | {extra: "do-not-run"}
            with self.assertRaises(ProtocolError):
                validate_request(request)
        with self.assertRaises(ProtocolError):
            calculate(self.snapshot, "read_file")


if __name__ == "__main__":
    unittest.main()
