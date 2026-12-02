"""S6 bounded monitor outcomes and explicitly synthetic versions; no live data."""
from __future__ import annotations

import asyncio
import copy
import datetime as dt
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import httpx

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "python"))
from finrun_data.errors import DataError
from finrun_data.monitor_samples import CASE_NAMES, build_monitor_samples
from finrun_data.normalization import effective_hash
from finrun_data.operations import OperationError, OperationManager
from finrun_data.sources import DIRECTORY_URL, FINANCE_BASE, FinanceProvider
from finrun_tools.metrics import calculate, comparable_reason
from finrun_tools.protocol import snapshot_hash, validate_snapshot
from test_data_sources import Upstream, WaitingStream, response


class CheckVersionTests(unittest.IsolatedAsyncioTestCase):
    async def run_upstream(self, upstream, kind="check_version", **budgets):
        async with httpx.AsyncClient(transport=httpx.MockTransport(upstream.handle)) as client:
            return await FinanceProvider(client, as_of=dt.date(2026, 10, 15), **budgets).run(
                kind, {"code": "600519", "snapshot_id": "online.monitor.candidate"})

    async def test_ready_wraps_the_exact_unchanged_bundle(self):
        with patch("finrun_data.sources.utc_now", return_value="2026-10-15T00:00:00+00:00"):
            bundle = await self.run_upstream(Upstream(), kind="bundle")
            checked = await self.run_upstream(Upstream())
        self.assertEqual(set(checked), {"schema_version", "availability", "envelope"})
        self.assertEqual(checked["schema_version"], "0.3.0")
        self.assertEqual(checked["availability"], "ready")
        self.assertEqual(checked["envelope"], bundle)
        self.assertEqual(bundle["schema_version"], "0.2.0")
        self.assertEqual(bundle["input_hash"], snapshot_hash(bundle["snapshot"]))
        self.assertEqual(bundle["effective_hash"], effective_hash(bundle["snapshot"]))
        self.assertEqual(bundle["snapshot"]["current"]["fields"]["revenue"]["value_decimal"], "9007199254740993.01")
        self.assertEqual(bundle["request_count"], 11)

    async def test_pending_preserves_new_announcement_and_raw_without_snapshot(self):
        upstream = Upstream()
        upstream.pending = True
        checked = await self.run_upstream(upstream)
        self.assertEqual(set(checked), {"schema_version", "availability", "error_code", "company_metadata",
                                        "announcement", "raw_responses", "request_count"})
        self.assertEqual(checked["availability"], "waiting_data")
        self.assertEqual(checked["error_code"], "LATEST_DATA_PENDING")
        self.assertEqual(checked["announcement"]["period"]["end"], "2026-06-30")
        self.assertEqual(checked["company_metadata"]["code"], "600519")
        self.assertEqual(len(checked["raw_responses"]), checked["request_count"])
        self.assertEqual(checked["request_count"], 11)
        # The still-available previous period is not an analysable substitute.
        self.assertNotIn("envelope", checked)
        self.assertNotIn("snapshot", checked)
        self.assertNotIn("input_hash", checked)
        with self.assertRaises(DataError) as caught:
            await self.run_upstream(upstream, kind="bundle")
        self.assertEqual(caught.exception.code, "LATEST_DATA_PENDING")

    async def test_revision_preserves_correction_and_stops_before_financial_requests(self):
        upstream = Upstream()
        upstream.revision = True
        checked = await self.run_upstream(upstream)
        self.assertEqual(checked["availability"], "revision_unconfirmed")
        self.assertEqual(checked["error_code"], "REVISION_DATA_UNCONFIRMED")
        self.assertTrue(checked["announcement"]["is_revision"])
        self.assertEqual(checked["request_count"], 8)
        self.assertFalse(any(str(call.url).split("?")[0].endswith("AjaxNew") for call in upstream.calls))
        self.assertNotIn("snapshot", checked)
        self.assertNotIn("envelope", checked)

    async def test_noncore_missing_is_ready_partial_with_unknown_cash_rule(self):
        upstream = Upstream()
        upstream.missing_cash = True
        checked = await self.run_upstream(upstream)
        self.assertEqual(checked["availability"], "ready")
        envelope = checked["envelope"]
        self.assertEqual(envelope["quality"], "partial")
        self.assertEqual(calculate(envelope["snapshot"])["rules"]["R-03"]["state"], "unknown")
        field = envelope["snapshot"]["current"]["fields"]["operating_cash_flow"]
        self.assertIsNone(field["value_decimal"])
        self.assertEqual(field["missing_reason"], "source_period_or_statement_missing")

    async def test_source_failure_budget_and_format_never_become_waiting(self):
        for case in ("denied", "budget", "format", "pagination"):
            upstream = Upstream()
            normal = upstream.handle
            def handle(request):
                url = str(request.url).split("?")[0]
                if case == "denied" and url == DIRECTORY_URL:
                    return response({"blocked": True}, 403)
                if case == "format" and url == FINANCE_BASE + "lrbAjaxNew":
                    return response({"data": "changed"})
                return normal(request)
            upstream.handle = handle
            upstream.inconsistent_total = case == "pagination"
            with self.subTest(case=case), self.assertRaises(DataError) as caught:
                await self.run_upstream(upstream, **({"max_requests": 2} if case == "budget" else {}))
            self.assertEqual(caught.exception.code, {"denied": "SOURCE_ACCESS_DENIED", "budget": "SOURCE_BUDGET_EXCEEDED",
                                                      "format": "SOURCE_FORMAT_CHANGED", "pagination": "ANNOUNCEMENT_FETCH_FAILED"}[case])
            self.assertIn("raw_responses", caught.exception.details)

    async def test_frozen_candidate_identity_can_change_without_effective_version(self):
        upstream = Upstream()
        async with httpx.AsyncClient(transport=httpx.MockTransport(upstream.handle)) as client:
            provider = FinanceProvider(client, as_of=dt.date(2026, 10, 15))
            first = (await provider.run("check_version", {"code": "600519", "snapshot_id": "check.one"}))["envelope"]
            second = (await provider.run("check_version", {"code": "600519", "snapshot_id": "check.two"}))["envelope"]
        self.assertNotEqual(first["input_hash"], second["input_hash"])
        self.assertEqual(first["effective_hash"], second["effective_hash"])
        frozen = copy.deepcopy(first)
        second["snapshot"]["current"]["fields"]["revenue"]["value_decimal"] = "1"
        self.assertEqual(first, frozen)
        self.assertEqual(first["input_hash"], snapshot_hash(first["snapshot"]))

    async def test_public_payload_cannot_select_sample_case_and_online_never_falls_back(self):
        with self.assertRaises(OperationError):
            OperationManager.validate_input("check.one", "check_version", {"code": "000000", "sample_case": "V1"}, 120)
        async with httpx.AsyncClient(transport=httpx.MockTransport(Upstream().handle)) as client:
            with self.assertRaises(DataError) as caught:
                await FinanceProvider(client).run("check_version", {"code": "000000"})
        self.assertEqual(caught.exception.code, "STOCK_NOT_FOUND")

    async def test_waiting_is_completed_receipted_operation_while_source_error_is_failed(self):
        upstream = Upstream()
        upstream.pending = True
        async with httpx.AsyncClient(transport=httpx.MockTransport(upstream.handle)) as client:
            manager = OperationManager(lambda: FinanceProvider(client, as_of=dt.date(2026, 10, 15)))
            try:
                manager.submit("check.pending", "check_version", {"code": "600519"})
                await asyncio.wait_for(manager.records["check.pending"].ended.wait(), 1)
                view = manager.get("check.pending")
                self.assertEqual(view["status"], "completed")
                self.assertTrue(view["exit_confirmed"])
                self.assertEqual(view["result"]["availability"], "waiting_data")
                self.assertIsNotNone(view["receipt_sha256"])
                self.assertTrue(manager.acknowledge("check.pending", view["receipt_sha256"])["acked"])
                manager.submit("check.failed", "check_version", {"code": "000000"})
                await asyncio.wait_for(manager.records["check.failed"].ended.wait(), 1)
                view = manager.get("check.failed")
                self.assertEqual(view["status"], "failed")
                self.assertTrue(view["exit_confirmed"])
                self.assertIsNone(view["result"])
                self.assertEqual(view["error"]["code"], "STOCK_NOT_FOUND")
            finally:
                await manager.shutdown()

    async def test_check_cancellation_exits_real_async_stream(self):
        started, closed = asyncio.Event(), asyncio.Event()
        def handle(request):
            return httpx.Response(200, stream=WaitingStream(started, closed))
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            provider = FinanceProvider(client)
            task = asyncio.create_task(provider.run("check_version", {"code": "600519"}))
            await asyncio.wait_for(started.wait(), 1)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
            self.assertTrue(closed.is_set())
            self.assertFalse(provider._active)

    async def test_capacity_rejection_never_allocates_or_dispatches_the_new_operation(self):
        created, dispatched = [], []
        class Provider:
            def __init__(self):
                created.append(self)
            async def run(self, kind, payload):
                dispatched.append((kind, payload["code"]))
                return {"controlled": True}
        manager = OperationManager(Provider, max_records=1, max_active=1, max_lifetime_ids=2)
        try:
            manager.submit("check.first", "check_version", {"code": "600519"})
            await asyncio.wait_for(manager.records["check.first"].ended.wait(), 1)
            first = manager.get("check.first")
            # A full unACKed record table still returns the existing operation;
            # capacity is checked only after physical-ID lookup.
            _, fresh = manager.submit("check.first", "check_version", {"code": "600519"})
            self.assertFalse(fresh)
            with self.assertRaises(OperationError) as caught:
                manager.submit("check.rejected", "check_version", {"code": "000001"})
            self.assertEqual(caught.exception.code, "OPERATION_CAPACITY")
            self.assertEqual(caught.exception.status_code, 429)
            self.assertNotIn("check.rejected", manager.records)
            self.assertNotIn("check.rejected", manager.tombstones)
            self.assertEqual(len(created), 1)
            self.assertEqual(dispatched, [("check_version", "600519")])
            # The rejected identity was never reserved: after releasing the
            # old receipt, it can be admitted as a genuinely new execution.
            manager.acknowledge("check.first", first["receipt_sha256"])
            _, fresh = manager.submit("check.rejected", "check_version", {"code": "000001"})
            self.assertTrue(fresh)
            await asyncio.wait_for(manager.records["check.rejected"].ended.wait(), 1)
            self.assertEqual(len(created), 2)
            self.assertEqual(dispatched[-1], ("check_version", "000001"))
        finally:
            await manager.shutdown()


class MonitorSampleTests(unittest.TestCase):
    def test_checked_in_fixture_exactly_matches_deterministic_builder(self):
        path = ROOT / "contracts/fixtures/monitor_sample_versions.json"
        expected = json.dumps(build_monitor_samples(), ensure_ascii=False, indent=2) + "\n"
        self.assertEqual(path.read_text(encoding="utf-8"), expected)

    def test_every_ready_case_is_compatible_hash_bound_and_same_prior_year_period(self):
        catalog = build_monitor_samples()
        self.assertEqual(catalog["sequence"], list(CASE_NAMES))
        for name, entry in catalog["cases"].items():
            if entry["availability"] != "ready":
                self.assertNotIn("snapshot", entry)
                self.assertNotIn("input_hash", entry)
                continue
            snapshot = validate_snapshot(entry["snapshot"])
            self.assertEqual(snapshot["source_mode"], "sample")
            self.assertEqual(snapshot["company"]["code"], "000000")
            self.assertIn("非真实证券", snapshot["company"]["name"])
            self.assertEqual(snapshot["current"]["period"], entry["announcement"]["period"])
            self.assertEqual(entry["input_hash"], snapshot_hash(snapshot))
            self.assertEqual(entry["effective_hash"], effective_hash(snapshot))
            self.assertIsNone(comparable_reason(snapshot))
            self.assertEqual(calculate(snapshot)["data_quality"], entry["quality"])

    def test_same_announcement_new_values_new_period_and_partial_have_distinct_meaning(self):
        cases = build_monitor_samples()["cases"]
        self.assertEqual(cases["V1"]["announcement"], cases["V2"]["announcement"])
        self.assertNotEqual(cases["V1"]["effective_hash"], cases["V2"]["effective_hash"])
        self.assertGreater(cases["V3"]["snapshot"]["current"]["period"]["end"], cases["V2"]["snapshot"]["current"]["period"]["end"])
        for name in ("V1", "V3"):
            rules = calculate(cases[name]["snapshot"])["rules"]
            self.assertTrue(all(rule["state"] == "not_triggered" for rule in rules.values()))
        rules = calculate(cases["V2"]["snapshot"])["rules"]
        self.assertEqual(rules["R-01"]["state"], "triggered")
        self.assertEqual(rules["R-03"]["state"], "triggered")
        partial = calculate(cases["partial"]["snapshot"])
        self.assertEqual(partial["rules"]["R-03"]["state"], "unknown")
        self.assertIsNone(partial["metrics"]["operating_cash_flow_yoy"]["value_decimal"])
        self.assertEqual(cases["revision"]["announcement"]["is_revision"], True)

    def test_sample_catalog_is_not_shared_mutable_state(self):
        first = build_monitor_samples()
        first["cases"]["V1"]["snapshot"]["company"]["name"] = "modified"
        first["cases"]["waiting"]["announcement"]["period"]["end"] = "2000-01-01"
        second = build_monitor_samples()
        self.assertIn("非真实证券", second["cases"]["V1"]["snapshot"]["company"]["name"])
        self.assertEqual(second["cases"]["waiting"]["announcement"]["period"]["end"], "2026-09-30")


if __name__ == "__main__":
    unittest.main()
