"""Financial semantics and transport tests; no model/network/third-party libs."""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "python"))

from finrun_tools.metrics import calculate
from finrun_tools.protocol import (
    MAX_INPUT_BYTES, ProtocolError, canonical_snapshot_bytes, decode_request,
    snapshot_hash, validate_request,
)


def sample() -> dict:
    return json.loads((ROOT / "contracts/fixtures/tool_metrics_sample.json").read_text(encoding="utf-8"))


def change(snapshot: dict, bundle: str, field: str, number: str | None) -> None:
    entry = snapshot[bundle]["fields"][field]
    entry["value_decimal"] = number
    entry["missing_reason"] = "Provider did not return this field" if number is None else None
    if number is None:
        entry["source_ref"] = None


def command() -> list[str]:
    return [sys.executable, "-m", "finrun_tools", "financial_metrics"]


def child_env() -> dict:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT / "python")
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def invoke(raw: bytes) -> tuple[subprocess.CompletedProcess, dict]:
    process = subprocess.run(command(), input=raw, capture_output=True, env=child_env(), timeout=10)
    return process, json.loads(process.stdout)


class FinancialSemanticsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.snapshot = sample()["snapshot"]

    def test_six_metrics_four_rules_and_distinct_profit_attribution(self) -> None:
        result = calculate(self.snapshot)
        expected = {
            "revenue_yoy": "-0.1", "parent_net_profit_yoy": "-0.2",
            "operating_cash_flow_yoy": "-1.4", "debt_ratio": "0.7",
            "net_margin": "0.11111111111111111111111111111111",
            "cashflow_profit_coverage": "-0.2",
        }
        self.assertEqual({key: item["value_decimal"] for key, item in result["metrics"].items()}, expected)
        self.assertEqual({key: item["state"] for key, item in result["rules"].items()}, {f"R-0{index}": "triggered" for index in range(1, 5)})
        self.assertEqual(result["evidence"]["current.parent_net_profit"]["attribution"], "parent")
        self.assertEqual(result["evidence"]["current.net_profit"]["attribution"], "consolidated")
        self.assertEqual(result["data_quality"], "complete")
        self.assertEqual(result["source_mode"], "sample")

    def test_revenue_rule_compares_unrounded_source_amounts(self) -> None:
        change(self.snapshot, "previous", "revenue", "100")
        change(self.snapshot, "current", "revenue", "90.000000000000000000000000000000001")
        result = calculate(self.snapshot)
        self.assertEqual(result["metrics"]["revenue_yoy"]["value_decimal"], "-0.1")
        self.assertEqual(result["rules"]["R-01"]["state"], "not_triggered")

    def test_debt_threshold_compares_unrounded_source_amounts(self) -> None:
        change(self.snapshot, "current", "total_assets", "100")
        change(self.snapshot, "current", "total_liabilities", "69.999999999999999999999999999999999")
        result = calculate(self.snapshot)
        self.assertEqual(result["metrics"]["debt_ratio"]["value_decimal"], "0.7")
        self.assertEqual(result["rules"]["R-04"]["state"], "not_triggered")

    def test_positive_to_negative_profit_keeps_absolute_delta(self) -> None:
        change(self.snapshot, "current", "parent_net_profit", "-10")
        result = calculate(self.snapshot)
        self.assertEqual(result["metrics"]["parent_net_profit_yoy"]["absolute_change_decimal"], "-110")
        self.assertEqual(result["profit_transition"]["transition"], "positive_to_negative")
        self.assertEqual(result["rules"]["R-02"]["state"], "triggered")

    def test_negative_comparison_profit_is_not_a_growth_percentage(self) -> None:
        change(self.snapshot, "previous", "parent_net_profit", "-10")
        result = calculate(self.snapshot)
        metric = result["metrics"]["parent_net_profit_yoy"]
        self.assertEqual(metric["status"], "not_applicable")
        self.assertIsNone(metric["value_decimal"])
        self.assertEqual(metric["absolute_change_decimal"], "90")
        self.assertEqual(result["profit_transition"]["transition"], "negative_to_positive")
        self.assertEqual(result["rules"]["R-02"]["state"], "unknown")
        self.assertEqual(result["data_quality"], "complete")

    def test_zero_comparison_cashflow_keeps_delta_without_ratio(self) -> None:
        change(self.snapshot, "previous", "operating_cash_flow", "0")
        result = calculate(self.snapshot)
        metric = result["metrics"]["operating_cash_flow_yoy"]
        self.assertEqual(metric["status"], "not_applicable")
        self.assertEqual(metric["absolute_change_decimal"], "-20")
        self.assertIsNone(metric["value_decimal"])

    def test_zero_assets_is_unknown_rule_and_not_applicable_ratio(self) -> None:
        change(self.snapshot, "current", "total_assets", "0")
        result = calculate(self.snapshot)
        self.assertEqual(result["metrics"]["debt_ratio"]["status"], "not_applicable")
        self.assertEqual(result["rules"]["R-04"]["state"], "unknown")
        self.assertEqual(result["data_quality"], "complete")

    def test_zero_or_negative_consolidated_profit_does_not_have_coverage(self) -> None:
        for number in ("0", "-1"):
            with self.subTest(number=number):
                change(self.snapshot, "current", "net_profit", number)
                result = calculate(self.snapshot)
                self.assertEqual(result["metrics"]["cashflow_profit_coverage"]["status"], "not_applicable")
                self.assertEqual(result["rules"]["R-03"]["state"], "not_triggered")

    def test_missing_cashflow_cannot_clear_a_signal(self) -> None:
        change(self.snapshot, "current", "operating_cash_flow", None)
        result = calculate(self.snapshot)
        self.assertEqual(result["rules"]["R-03"]["state"], "unknown")
        self.assertEqual(result["metrics"]["cashflow_profit_coverage"]["status"], "unknown")
        self.assertEqual(result["data_quality"], "partial")
        self.assertIsNone(result["evidence"]["current.operating_cash_flow"]["value_decimal"])

    def test_missing_current_core_rejects_analysis(self) -> None:
        for field in ("revenue", "parent_net_profit"):
            with self.subTest(field=field):
                snapshot = copy.deepcopy(self.snapshot)
                change(snapshot, "current", field, None)
                with self.assertRaises(ProtocolError) as caught:
                    calculate(snapshot)
                self.assertEqual(caught.exception.code, "CURRENT_CORE_FIELDS_MISSING")

    def test_current_scope_unknown_or_wrong_cannot_be_guessed(self) -> None:
        for key, invalid in (("currency", "unknown"), ("amount_unit", "unknown"), ("consolidation", "parent_only"), ("flow_basis", "single_quarter")):
            with self.subTest(key=key):
                snapshot = copy.deepcopy(self.snapshot)
                snapshot["current"][key] = invalid
                with self.assertRaises(ProtocolError) as caught:
                    calculate(snapshot)
                self.assertEqual(caught.exception.code, "CURRENT_SCOPE_UNCONFIRMED")

    def test_current_period_must_be_a_real_ytd_period(self) -> None:
        self.snapshot["current"]["period"]["start"] = "2026-04-01"
        with self.assertRaises(ProtocolError) as caught:
            calculate(self.snapshot)
        self.assertEqual(caught.exception.code, "CURRENT_SCOPE_UNCONFIRMED")

    def test_mismatched_period_disables_yoy_but_not_current_ratios(self) -> None:
        self.snapshot["previous"]["period"]["end"] = "2025-03-31"
        self.snapshot["previous"]["period"]["type"] = "Q1"
        result = calculate(self.snapshot)
        self.assertEqual(result["metrics"]["revenue_yoy"]["status"], "unknown")
        self.assertEqual(result["rules"]["R-01"]["state"], "unknown")
        self.assertEqual(result["metrics"]["debt_ratio"]["status"], "available")
        self.assertEqual(result["data_quality"], "partial")

    def test_prior_scope_unconfirmed_does_not_disable_current_cash_rule(self) -> None:
        self.snapshot["previous"]["currency"] = "unknown"
        result = calculate(self.snapshot)
        self.assertEqual(result["metrics"]["parent_net_profit_yoy"]["status"], "unknown")
        self.assertEqual(result["rules"]["R-03"]["state"], "triggered")

    def test_leading_zero_code_preserved_and_no_online_claim_created(self) -> None:
        result = calculate(self.snapshot)
        self.assertEqual(self.snapshot["company"]["code"], "000000")
        self.assertEqual(result["source_mode"], "sample")
        self.assertNotIn("latest_confirmed", result)


class ProtocolTests(unittest.TestCase):
    def test_shared_hash_vectors_include_unicode_escaping(self) -> None:
        vectors = json.loads((ROOT / "contracts/fixtures/snapshot_hash_vectors.json").read_text(encoding="utf-8"))["vectors"]
        for vector in vectors:
            with self.subTest(name=vector["name"]):
                self.assertEqual(canonical_snapshot_bytes(vector["snapshot"]).hex(), vector["canonical_utf8_hex"])
                self.assertEqual(snapshot_hash(vector["snapshot"]), vector["sha256"])
        self.assertIn(b"\xe2\x80\xa8", bytes.fromhex(vectors[1]["canonical_utf8_hex"]))
        self.assertNotIn(b"\\u2028", bytes.fromhex(vectors[1]["canonical_utf8_hex"]))

    def test_whitespace_and_key_order_do_not_change_snapshot_hash(self) -> None:
        request = sample()
        raw = json.dumps(request, ensure_ascii=True, indent=2, sort_keys=True).encode()
        self.assertEqual(decode_request(raw)["input_hash"], request["input_hash"])

    def test_tampered_snapshot_rejected(self) -> None:
        request = sample()
        request["snapshot"]["current"]["fields"]["revenue"]["value_decimal"] = "901"
        with self.assertRaises(ProtocolError) as caught:
            validate_request(request)
        self.assertEqual(caught.exception.code, "INPUT_HASH_MISMATCH")

    def test_nonfinite_numbers_floats_duplicates_and_extra_keys_rejected(self) -> None:
        request = sample()
        for value in (float("nan"), float("inf"), 1.5, 1, "NaN", "Infinity", "1e3"):
            with self.subTest(value=str(value)):
                invalid = copy.deepcopy(request)
                invalid["snapshot"]["current"]["fields"]["revenue"]["value_decimal"] = value
                with self.assertRaises(ProtocolError):
                    decode_request(json.dumps(invalid).encode())
        with self.assertRaises(ProtocolError):
            decode_request(b'{"schema_version":"0.1.0","schema_version":"0.1.0"}')
        invalid = copy.deepcopy(request)
        invalid["secret"] = "not_a_real_key"
        with self.assertRaises(ProtocolError):
            validate_request(invalid)

    def test_missing_reason_is_required_and_not_zero(self) -> None:
        request = sample()
        request["snapshot"]["current"]["fields"]["operating_cash_flow"]["value_decimal"] = None
        with self.assertRaises(ProtocolError):
            validate_request(request)

    def test_unpaired_surrogate_and_invalid_calendar_date_rejected(self) -> None:
        for mutation in ("surrogate", "date"):
            with self.subTest(mutation=mutation):
                request = sample()
                if mutation == "surrogate":
                    request["snapshot"]["company"]["name"] = "\ud800"
                else:
                    request["snapshot"]["current"]["period"]["end"] = "2026-02-31"
                with self.assertRaises(ProtocolError):
                    validate_request(request)


class TransportTests(unittest.TestCase):
    def test_cli_one_json_response_and_identity(self) -> None:
        raw = (ROOT / "contracts/fixtures/tool_metrics_sample.json").read_bytes()
        process, response = invoke(raw)
        self.assertEqual(process.returncode, 0, process.stderr.decode(errors="replace"))
        self.assertEqual(len(process.stdout.splitlines()), 1)
        request = sample()
        self.assertEqual({key: response[key] for key in ("schema_version", "tool_name", "call_id", "input_hash")}, {key: request[key] for key in ("schema_version", "tool_name", "call_id", "input_hash")})
        self.assertEqual(response["status"], "ok")
        self.assertNotIn("error", response)

    def test_cli_exits_after_newline_without_waiting_for_eof(self) -> None:
        process = subprocess.Popen(command(), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=child_env())
        output = []
        # Drain stdout while waiting: Windows anonymous pipes have a small
        # buffer, so wait-before-read would test a pipe deadlock, not framing.
        reader = threading.Thread(target=lambda: output.append(process.stdout.read()), daemon=True)
        reader.start()
        try:
            process.stdin.write((ROOT / "contracts/fixtures/tool_metrics_sample.json").read_bytes())
            process.stdin.flush()
            self.assertEqual(process.wait(timeout=10), 0)
            reader.join(timeout=10)
            self.assertFalse(reader.is_alive())
            self.assertEqual(json.loads(output[0])["status"], "ok")
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
            reader.join(timeout=10)
            for stream in (process.stdin, process.stdout, process.stderr):
                stream.close()

    def test_cli_utf8_survives_windows_legacy_encoding(self) -> None:
        request = sample()
        request["snapshot"]["current"]["fields"]["revenue"]["source_ref"] = "样例证据😀"
        request["input_hash"] = snapshot_hash(request["snapshot"])
        env = child_env()
        env["PYTHONIOENCODING"] = "cp936"
        process = subprocess.run(command(), input=(json.dumps(request, ensure_ascii=False) + "\n").encode("utf-8"), capture_output=True, env=env, timeout=10)
        self.assertEqual(process.returncode, 0, process.stderr.decode(errors="replace"))
        response = json.loads(process.stdout.decode("utf-8"))
        self.assertEqual(response["result"]["evidence"]["current.revenue"]["source_ref"], "样例证据😀")

    def test_cli_tampered_snapshot_is_a_failure(self) -> None:
        request = sample()
        request["snapshot"]["current"]["fields"]["revenue"]["value_decimal"] = "901"
        process, response = invoke((json.dumps(request) + "\n").encode())
        self.assertEqual(process.returncode, 2)
        self.assertEqual(response["error"]["code"], "INPUT_HASH_MISMATCH")
        self.assertNotIn("result", response)

    def test_bad_and_overlarge_frames_fail_without_leaking_input(self) -> None:
        for raw, code in ((b'{"secret":"do-not-echo-this"}\n', "INVALID_INPUT"), (b'{}', "INVALID_INPUT_FRAME"), (b' ' * MAX_INPUT_BYTES + b'\n', "INPUT_TOO_LARGE")):
            with self.subTest(code=code):
                process, response = invoke(raw)
                self.assertNotEqual(process.returncode, 0)
                self.assertEqual(response["status"], "error")
                self.assertEqual(response["error"]["code"], code)
                self.assertNotIn("result", response)
                self.assertNotIn(b"do-not-echo-this", process.stdout + process.stderr)


if __name__ == "__main__":
    unittest.main()
