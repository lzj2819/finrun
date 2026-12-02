"""Real asyncio/ASGI lifecycle tests, controlled provider; never live source data."""

from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
import os
import time
import unittest
from unittest.mock import patch

import httpx

from finrun_data.app import MAX_REQUEST_BYTES, create_app
from finrun_data.errors import DataError
from finrun_data.operations import OperationError, OperationManager, canonical_bytes

TOKEN = "test-only-service-token-0123456789abcdef"


class ImmediateProvider:
    async def run(self, kind, payload):
        return {"kind": kind, "code": payload["code"], "source_mode": "controlled_test"}


class OperationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.managers = []

    async def asyncTearDown(self):
        for manager in self.managers:
            await manager.shutdown()

    def manager(self, factory=ImmediateProvider, **kwargs):
        result = OperationManager(factory, **kwargs)
        self.managers.append(result)
        return result

    async def done(self, manager, operation_id="op-1"):
        await asyncio.wait_for(manager.records[operation_id].ended.wait(), 1)
        return manager.get(operation_id)

    def submit(self, manager, operation_id="op-1", **kwargs):
        return manager.submit(operation_id, kwargs.pop("kind", "company"),
                              kwargs.pop("payload", {"code": "600519"}), **kwargs)

    async def test_terminal_receipt_proves_actual_task_completion(self):
        manager = self.manager()
        created, fresh = self.submit(manager)
        self.assertTrue(fresh)
        self.assertEqual(created["status"], "queued")
        self.assertFalse(created["exit_confirmed"])
        view = await self.done(manager)
        self.assertEqual(view["status"], "completed")
        self.assertTrue(manager.records["op-1"].task.done())
        self.assertTrue(view["exit_confirmed"])
        receipt = view.pop("receipt_sha256")
        self.assertEqual(receipt, hashlib.sha256(canonical_bytes(view)).hexdigest())

    async def test_reentrant_input_runs_provider_once(self):
        calls = []
        class Provider:
            async def run(self, kind, payload):
                calls.append(payload)
                return {"ok": True}
        manager = self.manager(Provider)
        first, _ = self.submit(manager)
        second, fresh = self.submit(manager)
        self.assertFalse(fresh)
        self.assertEqual(first["input_hash"], second["input_hash"])
        await self.done(manager)
        _, fresh = self.submit(manager)
        self.assertFalse(fresh)
        self.assertEqual(len(calls), 1)

    async def test_conflict_includes_kind_payload_and_timeout(self):
        manager = self.manager()
        self.submit(manager)
        for kwargs in ({"kind": "discover"}, {"payload": {"code": "000858"}}, {"timeout_seconds": 119}):
            with self.subTest(kwargs=kwargs), self.assertRaises(OperationError) as caught:
                self.submit(manager, **kwargs)
            self.assertEqual(caught.exception.code, "IDEMPOTENCY_CONFLICT")

    async def test_provider_per_operation_and_caller_input_frozen(self):
        constructed = []
        class Provider:
            def __init__(self):
                constructed.append(self)
            async def run(self, kind, payload):
                return {"code": payload["code"]}
        manager = self.manager(Provider)
        payload = {"code": "600519"}
        self.submit(manager, payload=payload)
        payload["code"] = "000858"
        self.submit(manager, "op-2")
        view = await self.done(manager)
        await self.done(manager, "op-2")
        self.assertEqual(view["result"]["code"], "600519")
        self.assertEqual(len(constructed), 2)
        self.assertIsNot(constructed[0], constructed[1])

    async def test_capacity_retains_unacked_terminal(self):
        manager = self.manager(max_records=1, max_active=1, max_lifetime_ids=2)
        self.submit(manager)
        view = await self.done(manager)
        with self.assertRaises(OperationError) as caught:
            self.submit(manager, "op-2")
        self.assertEqual(caught.exception.code, "OPERATION_CAPACITY")
        manager.acknowledge("op-1", view["receipt_sha256"])
        self.submit(manager, "op-2")
        await self.done(manager, "op-2")

    async def test_ack_requires_terminal_and_exact_receipt(self):
        manager = self.manager()
        self.submit(manager)
        with self.assertRaises(OperationError) as caught:
            manager.acknowledge("op-1", "0" * 64)
        self.assertEqual(caught.exception.code, "OPERATION_NOT_TERMINAL")
        view = await self.done(manager)
        with self.assertRaises(OperationError) as caught:
            manager.acknowledge("op-1", "0" * 64)
        self.assertEqual(caught.exception.code, "RECEIPT_MISMATCH")
        ack = manager.acknowledge("op-1", view["receipt_sha256"])
        self.assertTrue(ack["acked"])
        self.assertEqual(ack, manager.acknowledge("op-1", view["receipt_sha256"]))
        self.assertNotIn("op-1", manager.records)
        with self.assertRaises(OperationError) as caught:
            manager.get("op-1")
        self.assertEqual(caught.exception.status_code, 410)

    async def test_tombstone_saturation_rejects_ids_instead_of_reusing(self):
        manager = self.manager(max_records=1, max_active=1, max_lifetime_ids=1)
        self.submit(manager)
        view = await self.done(manager)
        manager.acknowledge("op-1", view["receipt_sha256"])
        with self.assertRaises(OperationError) as caught:
            self.submit(manager)
        self.assertEqual(caught.exception.code, "OPERATION_ACKED")
        with self.assertRaises(OperationError) as caught:
            self.submit(manager, payload={"code": "000858"})
        self.assertEqual(caught.exception.code, "IDEMPOTENCY_CONFLICT")
        with self.assertRaises(OperationError) as caught:
            self.submit(manager, "op-2")
        self.assertEqual(caught.exception.code, "ID_CAPACITY_EXHAUSTED")

    async def test_cancel_before_start_has_done_proof(self):
        manager = self.manager()
        self.submit(manager)
        view = await manager.cancel("op-1")
        self.assertEqual(view["status"], "cancelled")
        self.assertTrue(view["exit_confirmed"])
        self.assertTrue(manager.records["op-1"].task.done())

    async def test_slow_cancel_never_claims_exit_or_delivers_late_result(self):
        started, cleanup, release = asyncio.Event(), asyncio.Event(), asyncio.Event()
        class Provider:
            async def run(self, kind, payload):
                started.set()
                try:
                    await asyncio.Event().wait()
                except asyncio.CancelledError:
                    cleanup.set()
                    await release.wait()
                    return {"late": "must be discarded"}
        manager = self.manager(Provider, cancel_wait_seconds=0.02)
        self.submit(manager)
        await started.wait()
        first = await manager.cancel("op-1")
        await cleanup.wait()
        self.assertTrue(first["cancel_requested"])
        self.assertFalse(first["exit_confirmed"])
        self.assertEqual(first["status"], "running")
        repeated = await manager.cancel("op-1")
        self.assertFalse(repeated["exit_confirmed"])
        release.set()
        done = await self.done(manager)
        self.assertEqual(done["status"], "cancelled")
        self.assertIsNone(done["result"])
        self.assertTrue(done["exit_confirmed"])

    async def test_cancel_waiter_disconnect_does_not_cancel_cleanup(self):
        started, cleaning, release = asyncio.Event(), asyncio.Event(), asyncio.Event()
        class Provider:
            async def run(self, kind, payload):
                started.set()
                try:
                    await asyncio.Event().wait()
                except asyncio.CancelledError:
                    cleaning.set()
                    await release.wait()
        manager = self.manager(Provider)
        self.submit(manager)
        await started.wait()
        waiter = asyncio.create_task(manager.cancel("op-1"))
        await cleaning.wait()
        waiter.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await waiter
        self.assertFalse(manager.get("op-1")["exit_confirmed"])
        release.set()
        self.assertTrue((await self.done(manager))["exit_confirmed"])

    async def test_cancel_preserves_evidence_after_provider_cleanup(self):
        started, closed = asyncio.Event(), asyncio.Event()
        class Provider:
            async def run(self, kind, payload):
                started.set()
                try:
                    await asyncio.Event().wait()
                finally:
                    closed.set()
            def safe_diagnostics(self):
                if not closed.is_set():
                    raise AssertionError("Diagnostics read before stream cleanup")
                return {"raw_responses": [{"id": "raw.before-cancel"}], "request_count": 1, "arbitrary": TOKEN}
        manager = self.manager(Provider)
        self.submit(manager)
        await started.wait()
        view = await manager.cancel("op-1")
        self.assertEqual(view["status"], "cancelled")
        self.assertTrue(view["exit_confirmed"])
        self.assertEqual(view["diagnostics"], {"raw_responses": [{"id": "raw.before-cancel"}], "request_count": 1})
        self.assertNotIn(TOKEN, str(view))

    async def test_deadline_marks_timeout_only_after_cleanup_exits(self):
        started, cleaning, release = asyncio.Event(), asyncio.Event(), asyncio.Event()
        class Provider:
            async def run(self, kind, payload):
                started.set()
                try:
                    await asyncio.Event().wait()
                except asyncio.CancelledError:
                    cleaning.set()
                    await release.wait()
        manager = self.manager(Provider)
        self.submit(manager, timeout_seconds=1)
        await started.wait()
        await asyncio.wait_for(cleaning.wait(), 1.5)
        view = manager.get("op-1")
        self.assertFalse(view["exit_confirmed"])
        self.assertTrue(view["cancel_requested"])
        release.set()
        view = await self.done(manager)
        self.assertEqual(view["status"], "failed")
        self.assertEqual(view["error"]["code"], "OPERATION_TIMEOUT")

    async def test_two_active_with_queued_cancel_does_not_enter_provider(self):
        calls, release = [], asyncio.Event()
        class Provider:
            async def run(self, kind, payload):
                calls.append(payload["code"])
                await release.wait()
                return {"ok": True}
        manager = self.manager(Provider, max_records=3, max_active=2)
        for key in ("op-1", "op-2", "op-3"):
            self.submit(manager, key)
        await asyncio.sleep(0)
        self.assertEqual(len(calls), 2)
        self.assertEqual(manager.get("op-3")["status"], "queued")
        self.assertTrue((await manager.cancel("op-3"))["exit_confirmed"])
        release.set()
        await self.done(manager)
        await self.done(manager, "op-2")
        self.assertEqual(len(calls), 2)

    async def test_late_synchronous_return_cannot_beat_delayed_watchdog(self):
        class Provider:
            async def run(self, kind, payload):
                # Controlled event-loop blocking verifies terminal enforcement
                # when the watchdog has not had a chance to run.
                time.sleep(0.03)
                return {"late": True}
        manager = self.manager(Provider)
        self.submit(manager)
        manager.records["op-1"].deadline_monotonic = asyncio.get_running_loop().time() + 0.01
        view = await self.done(manager)
        self.assertEqual(view["status"], "failed")
        self.assertEqual(view["error"]["code"], "OPERATION_TIMEOUT")
        self.assertIsNone(view["result"])
        self.assertTrue(view["exit_confirmed"])

    async def test_late_cancel_leaves_completed_receipt_unchanged(self):
        manager = self.manager()
        self.submit(manager)
        view = await self.done(manager)
        self.assertEqual(view, await manager.cancel("op-1"))

    async def test_unknown_after_restart_is_not_exit_proof(self):
        first, second = self.manager(), self.manager()
        self.assertNotEqual(first.instance_id, second.instance_id)
        self.submit(first)
        await self.done(first)
        with self.assertRaises(OperationError) as caught:
            second.get("op-1")
        self.assertEqual(caught.exception.code, "OPERATION_UNKNOWN")

    async def test_source_failure_body_token_and_details_not_reflected(self):
        class SensitiveError(Exception):
            code = "SOURCE_UNAVAILABLE"
            details = {"raw_body": TOKEN}
        class Provider:
            async def run(self, kind, payload):
                raise SensitiveError(f"response token={TOKEN}")
        manager = self.manager(Provider)
        self.submit(manager)
        view = await self.done(manager)
        self.assertEqual(view["error"]["code"], "SOURCE_UNAVAILABLE")
        self.assertNotIn(TOKEN, str(view))
        self.assertTrue(view["exit_confirmed"])

    async def test_trusted_source_failure_preserves_only_bounded_evidence(self):
        class Provider:
            async def run(self, kind, payload):
                raise DataError("LATEST_DATA_PENDING", "Private upstream body must not echo", {
                    "raw_responses": [{"id": "raw.001", "body_base64": "e30="}],
                    "announcement": {"id": "announcement-1"}, "request_count": 3,
                    "secret": TOKEN, "trace": "private traceback"})
        manager = self.manager(Provider)
        self.submit(manager)
        view = await self.done(manager)
        self.assertEqual(view["diagnostics"], {"raw_responses": [{"id": "raw.001", "body_base64": "e30="}],
                                              "announcement": {"id": "announcement-1"}, "request_count": 3})
        self.assertNotIn(TOKEN, str(view))
        self.assertNotIn("Private upstream body", str(view))
        self.assertEqual(view["error"]["code"], "LATEST_DATA_PENDING")

    async def test_trusted_diagnostics_limit_does_not_hold_unbounded_result(self):
        class Provider:
            async def run(self, kind, payload):
                raise DataError("SOURCE_FAILURE", "safe", {"raw_responses": [{"body_base64": "x" * 2048}]})
        manager = self.manager(Provider, max_result_bytes=1024)
        self.submit(manager)
        view = await self.done(manager)
        self.assertEqual(view["diagnostics"], {"evidence_unavailable_reason": "DIAGNOSTIC_BYTE_OR_FORMAT_LIMIT"})
        self.assertTrue(view["exit_confirmed"])

    async def test_oversized_and_nonfinite_provider_results_fail(self):
        for result, expected in (({"value": "x" * 2048}, "RESULT_TOO_LARGE"),
                                 ({"value": float("nan")}, "INVALID_RESULT")):
            class Provider:
                async def run(self, kind, payload):
                    return result
            manager = self.manager(Provider, max_result_bytes=1024)
            self.submit(manager)
            view = await self.done(manager)
            self.assertEqual(view["status"], "failed")
            self.assertEqual(view["error"]["code"], expected)
            self.assertIsNone(view["result"])


class AppTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.manager = OperationManager(ImmediateProvider)
        self.app = create_app(token=TOKEN, manager=self.manager)
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app), base_url="http://internal")
        self.headers = {"X-FinRun-Token": TOKEN, "X-FinRun-Instance": self.manager.instance_id}
        self.body = {"operation_id": "http-1", "kind": "company", "payload": {"code": "600519"}}

    async def asyncTearDown(self):
        await self.client.aclose()
        await self.manager.shutdown()

    async def test_health_contains_only_generation_and_protocol(self):
        result = await self.client.get("/healthz")
        self.assertEqual(result.status_code, 200)
        self.assertEqual(set(result.json()), {"instance_id", "schema_version"})

    async def test_missing_token_fails_closed_and_no_operation_created(self):
        result = await self.client.post("/v1/operations", json=self.body)
        self.assertEqual(result.status_code, 401)
        self.assertEqual(self.manager.records, {})

    async def test_instance_mismatch_does_not_admit_or_confirm_exit(self):
        headers = dict(self.headers, **{"X-FinRun-Instance": "old-instance"})
        result = await self.client.post("/v1/operations", json=self.body, headers=headers)
        self.assertEqual(result.status_code, 409)
        self.assertEqual(result.json()["error"]["code"], "INSTANCE_MISMATCH")
        self.assertFalse(result.json()["exit_confirmed"])
        self.assertEqual(self.manager.records, {})

    async def test_http_submit_poll_ack_and_reuse_rejected(self):
        result = await self.client.post("/v1/operations", json=self.body, headers=self.headers)
        self.assertEqual(result.status_code, 202)
        await self.manager.records["http-1"].ended.wait()
        result = await self.client.get("/v1/operations/http-1", headers=self.headers)
        self.assertEqual(result.status_code, 200)
        self.assertTrue(result.json()["exit_confirmed"])
        receipt = result.json()["receipt_sha256"]
        result = await self.client.post("/v1/operations/http-1/ack", json={"receipt_sha256": receipt}, headers=self.headers)
        self.assertEqual(result.status_code, 200)
        result = await self.client.post("/v1/operations", json=self.body, headers=self.headers)
        self.assertEqual(result.status_code, 410)

    async def test_unknown_404_explicitly_cannot_prove_exit(self):
        result = await self.client.get("/v1/operations/missing", headers=self.headers)
        self.assertEqual(result.status_code, 404)
        self.assertFalse(result.json()["exit_confirmed"])

    async def test_body_size_rejected_before_source_dispatch(self):
        result = await self.client.post("/v1/operations", content=b"x" * (MAX_REQUEST_BYTES + 1), headers=self.headers)
        self.assertEqual(result.status_code, 413)
        self.assertFalse(self.manager.records)

    async def test_duplicate_keys_nonfinite_and_invalid_utf8_rejected(self):
        bodies = [b'{"kind":"company","kind":"bundle"}', b'{"x": NaN}', b'"\xff"']
        for raw in bodies:
            with self.subTest(raw=raw):
                result = await self.client.post("/v1/operations", content=raw, headers=self.headers)
                self.assertEqual(result.status_code, 422)
        self.assertFalse(self.manager.records)

    async def test_arbitrary_urls_dates_extra_and_coerced_payload_rejected(self):
        variants = [dict(self.body, url="https://example.com"),
                    dict(self.body, payload={"code": "600519", "url": "http://169.254.169.254"}),
                    dict(self.body, payload={"code": "600519", "report_period": "2020-12-31"}),
                    dict(self.body, payload={"code": 600519}),
                    dict(self.body, timeout_seconds=True), dict(self.body, timeout_seconds="2"),
                    dict(self.body, timeout_seconds=121),
                    dict(self.body, payload={"code": "600519", "snapshot_id": "ignored"})]
        for body in variants:
            with self.subTest(body=body):
                result = await self.client.post("/v1/operations", json=body, headers=self.headers)
                self.assertEqual(result.status_code, 422)
        self.assertFalse(self.manager.records)

    async def test_bundle_accepts_only_bounded_snapshot_identifier(self):
        body = dict(self.body, kind="bundle", payload={"code": "600519", "snapshot_id": "snapshot-1"})
        result = await self.client.post("/v1/operations", json=body, headers=self.headers)
        self.assertEqual(result.status_code, 202)

    async def test_exchange_hint_survives_http_dispatch_and_is_part_of_idempotency(self):
        for index, code in enumerate(("600519.SH", "SH600519", "000858.SZ", "SZ000858", "600519.sh")):
            with self.subTest(code=code):
                operation_id = f"exchange-{index}"
                body = dict(self.body, operation_id=operation_id, payload={"code": code})
                result = await self.client.post("/v1/operations", json=body, headers=self.headers)
                self.assertEqual(result.status_code, 202)
                await self.manager.records[operation_id].ended.wait()
                view = (await self.client.get("/v1/operations/"+operation_id, headers=self.headers)).json()
                self.assertEqual(view["status"], "completed")
                self.assertEqual(view["result"]["code"], code)
                self.assertEqual(self.manager.records[operation_id].payload["code"], code)
                replay = await self.client.post("/v1/operations", json=body, headers=self.headers)
                self.assertEqual(replay.status_code, 200)
        # Dropping/changing a hint cannot reuse the original physical operation.
        for code in ("600519", "600519.SZ"):
            changed = dict(self.body, operation_id="exchange-0", payload={"code": code})
            result = await self.client.post("/v1/operations", json=changed, headers=self.headers)
            self.assertEqual(result.status_code, 409)
            self.assertEqual(result.json()["error"]["code"], "IDEMPOTENCY_CONFLICT")

    async def test_exchange_hint_boundary_rejects_other_markets_and_extra_syntax(self):
        for code in ("600519.BJ", "HK600519", "600519.SH.SZ", "SH600519.SZ", "SH600519.SH",
                     "600519/SH", "600519.SH?url=x", " 600519.SH", "600519.SH\n", "ſH600519",
                     "https://example.com/600519", "600519;rm", "600519.SSE"):
            with self.subTest(code=code):
                result = await self.client.post("/v1/operations", json=dict(self.body, payload={"code": code}),
                                                headers=self.headers)
                self.assertEqual(result.status_code, 422)
                self.assertEqual(result.json()["error"]["code"], "INVALID_INPUT")
        self.assertFalse(self.manager.records)

    async def test_real_provider_checks_preserved_exchange_hint_after_http_admission(self):
        # Exercise the real FinanceProvider identity checks with controlled
        # HTTP upstreams, rather than merely echoing a code in a fake provider.
        from finrun_data.sources import ANNOUNCEMENT_URL, FinanceProvider
        from test_data_sources import Upstream
        for code, expected in (("600519.SH", "completed"), ("SH600519", "completed"),
                               ("600519.SZ", "failed")):
            with self.subTest(code=code):
                upstream, dispatched = Upstream(), []
                async with httpx.AsyncClient(transport=httpx.MockTransport(upstream.handle)) as source_client:
                    class RecordingProvider(FinanceProvider):
                        async def run(self, kind, payload):
                            dispatched.append(payload["code"])
                            return await super().run(kind, payload)
                    manager = OperationManager(lambda: RecordingProvider(source_client, as_of=dt.date(2026, 10, 15)))
                    app = create_app(token=TOKEN, manager=manager)
                    headers = {"X-FinRun-Token": TOKEN, "X-FinRun-Instance": manager.instance_id}
                    try:
                        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://internal") as client:
                            response = await client.post("/v1/operations", json=dict(self.body, payload={"code": code}),
                                                         headers=headers)
                            self.assertEqual(response.status_code, 202)
                            await asyncio.wait_for(manager.records["http-1"].ended.wait(), 1)
                            view = (await client.get("/v1/operations/http-1", headers=headers)).json()
                            self.assertEqual(dispatched, [code])
                            self.assertEqual(view["status"], expected)
                            self.assertTrue(view["exit_confirmed"])
                            self.assertEqual(len(upstream.calls), 3)
                            self.assertFalse(any(str(call.url).split("?")[0] == ANNOUNCEMENT_URL for call in upstream.calls))
                            if expected == "failed":
                                self.assertEqual(view["error"]["code"], "UNSUPPORTED_SECURITY")
                                self.assertIsNone(view["result"])
                            else:
                                self.assertEqual(view["result"]["company_metadata"]["exchange"], "SH")
                    finally:
                        await manager.shutdown()

    async def test_unconfigured_production_token_refuses_start(self):
        with patch.dict(os.environ, {"FINRUN_DATA_TOKEN": ""}):
            with self.assertRaises(RuntimeError):
                create_app()
        for invalid in ("short", "a" * 31, "x y" * 20, "密钥" * 32):
            with self.subTest(invalid=invalid), self.assertRaises(RuntimeError):
                create_app(token=invalid)


if __name__ == "__main__":
    unittest.main()
