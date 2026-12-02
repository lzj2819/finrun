"""Bounded, process-local async operation ownership, never business authority."""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Protocol

from .errors import DataError

SCHEMA_VERSION = "0.2.0"
ID_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$"
KINDS = {"company", "discover", "bundle", "check_version", "history_bundle", "history_analysis_bundle", "history_identity"}
TERMINAL = {"completed", "failed", "cancelled"}
# A full view stays below Go's 32 MiB body limit: result+diagnostics share this
# budget, leaving bounded identity/timestamp/receipt metadata as small overhead.
MAX_RESULT_BYTES = 16 * 1024 * 1024
HISTORY_RESULT_BYTES = 24 * 1024 * 1024


class Provider(Protocol):
    async def run(self, kind: str, payload: dict) -> dict: ...


class OperationError(Exception):
    def __init__(self, code: str, message: str, status_code: int) -> None:
        super().__init__(message)
        self.code, self.message, self.status_code = code, message, status_code


def canonical_bytes(value: Any, maximum: int = MAX_RESULT_BYTES) -> bytes:
    """Bounded canonical JSON for service receipts, not snapshot canonicalization."""
    encoder = json.JSONEncoder(sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    result = bytearray()
    try:
        for part in encoder.iterencode(value):
            encoded = part.encode("utf-8")
            if len(result) + len(encoded) > maximum:
                raise OperationError("RESULT_TOO_LARGE", "Operation result exceeds its byte limit", 502)
            result.extend(encoded)
    except (ValueError, TypeError, UnicodeError, RecursionError) as exc:
        raise OperationError("INVALID_RESULT", "Provider returned an invalid JSON result", 502) from exc
    return bytes(result)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def timestamp(value: datetime) -> str:
    return value.isoformat(timespec="milliseconds").replace("+00:00", "Z")


@dataclass
class Operation:
    operation_id: str
    kind: str
    payload: dict
    input_hash: str
    timeout_seconds: int
    created_at: datetime
    deadline_at: datetime
    deadline_monotonic: float
    status: str = "queued"
    cancel_requested: bool = False
    stop_code: str | None = None
    exit_confirmed: bool = False
    result: dict | None = None
    diagnostics: dict | None = None
    candidate_result: dict | None = field(default=None, repr=False)
    candidate_diagnostics: dict | None = field(default=None, repr=False)
    error: dict | None = None
    receipt_sha256: str | None = None
    task: asyncio.Task | None = None
    watchdog: asyncio.Task | None = None
    ended: asyncio.Event = field(default_factory=asyncio.Event)


@dataclass(frozen=True)
class Tombstone:
    input_hash: str
    receipt_sha256: str


class OperationManager:
    """One event loop owns all state; no eviction before ACK, no physical ID reuse.

    ACK releases the result but keeps a tombstone until process exit. To bound
    tombstones without permitting ID reuse, admission stops at max_lifetime_ids.
    A new process gets a new instance_id and cannot prove old operations exited.
    """

    def __init__(self, provider_factory: Callable[[], Provider], *, instance_id: str | None = None,
                 max_records: int = 16, max_active: int = 2, max_lifetime_ids: int = 4096,
                 max_result_bytes: int = MAX_RESULT_BYTES, cancel_wait_seconds: float = 2.0) -> None:
        if not 1 <= max_active <= max_records <= max_lifetime_ids:
            raise ValueError("Operation capacity limits are inconsistent")
        if max_result_bytes < 1024 or not 0 < cancel_wait_seconds <= 10:
            raise ValueError("Operation byte/wait limits are inconsistent")
        self.instance_id = instance_id or str(uuid.uuid4())
        self.provider_factory = provider_factory
        self.max_records, self.max_lifetime_ids = max_records, max_lifetime_ids
        self.max_result_bytes, self.cancel_wait_seconds = max_result_bytes, cancel_wait_seconds
        self.records: dict[str, Operation] = {}
        self.tombstones: dict[str, Tombstone] = {}
        self.semaphore = asyncio.Semaphore(max_active)
        self.closed = False

    def result_limit(self, operation: Operation) -> int:
        if operation.kind in ('history_bundle', 'history_analysis_bundle', 'history_identity') and self.max_result_bytes == MAX_RESULT_BYTES:
            return HISTORY_RESULT_BYTES
        return self.max_result_bytes

    @staticmethod
    def validate_input(operation_id: str, kind: str, payload: dict, timeout_seconds: int) -> dict:
        if not isinstance(operation_id, str) or re.fullmatch(ID_PATTERN, operation_id) is None:
            raise OperationError("INVALID_INPUT", "Invalid operation identifier", 422)
        if not isinstance(kind, str) or kind not in KINDS or not isinstance(payload, dict):
            raise OperationError("INVALID_INPUT", "Unsupported operation kind or payload", 422)
        if kind in ('history_bundle', 'history_analysis_bundle', 'history_identity'):
            from .history_cache import HistoryService
            try:
                if kind=='history_identity':
                    from .history_identity import validate
                    validate(payload)
                else:HistoryService.validate_input(payload)
            except DataError as exc:
                raise OperationError('INVALID_INPUT', exc.message, 422) from exc
            if type(timeout_seconds) is not int or not 1 <= timeout_seconds <= 120:
                raise OperationError('INVALID_INPUT', 'Timeout must be between 1 and 120 seconds', 422)
            return {'kind': kind, 'payload': payload, 'timeout_seconds': timeout_seconds}
        allowed = {"code"} if kind in {"company", "discover"} else {"code", "snapshot_id"}
        if set(payload) - allowed or "code" not in payload:
            raise OperationError("INVALID_INPUT", "Payload fields are not allowed for this operation", 422)
        # Preserve the explicit exchange hint in both the frozen provider input
        # and idempotency hash. Source identity checks, not a routing guess,
        # decide whether that hint matches the real security's exchange.
        if not isinstance(payload["code"], str) or re.fullmatch(
                r"(?:[0-9]{6}(?:\.(?:SH|SZ))?|(?:SH|SZ)[0-9]{6})", payload["code"],
                flags=re.IGNORECASE | re.ASCII) is None:
            raise OperationError("INVALID_INPUT", "Expected six digits with an optional SH/SZ prefix or suffix", 422)
        if "snapshot_id" in payload and (not isinstance(payload["snapshot_id"], str)
                or re.fullmatch(ID_PATTERN, payload["snapshot_id"]) is None):
            raise OperationError("INVALID_INPUT", "Invalid snapshot identifier", 422)
        if type(timeout_seconds) is not int or not 1 <= timeout_seconds <= 120:
            raise OperationError("INVALID_INPUT", "Timeout must be an integer between 1 and 120 seconds", 422)
        return {"kind": kind, "payload": payload, "timeout_seconds": timeout_seconds}

    def submit(self, operation_id: str, kind: str, payload: dict, timeout_seconds: int = 120) -> tuple[dict, bool]:
        normalized = self.validate_input(operation_id, kind, payload, timeout_seconds)
        digest = hashlib.sha256(canonical_bytes(normalized, 8192)).hexdigest()
        tombstone = self.tombstones.get(operation_id)
        if tombstone:
            if tombstone.input_hash != digest:
                raise OperationError("IDEMPOTENCY_CONFLICT", "Operation identifier already has different input", 409)
            raise OperationError("OPERATION_ACKED", "Operation was acknowledged and cannot be reused", 410)
        existing = self.records.get(operation_id)
        if existing:
            if existing.input_hash != digest:
                raise OperationError("IDEMPOTENCY_CONFLICT", "Operation identifier already has different input", 409)
            return self.view(existing), False
        if self.closed:
            raise OperationError("SERVICE_STOPPING", "Data service is stopping", 503)
        if len(self.records) >= self.max_records:
            raise OperationError("OPERATION_CAPACITY", "Unacknowledged operation capacity is full", 429)
        if len(self.records) + len(self.tombstones) >= self.max_lifetime_ids:
            raise OperationError("ID_CAPACITY_EXHAUSTED", "Process identifier capacity is full; new instance required", 429)
        now = utc_now()
        # Copy through canonical JSON so callers cannot mutate admitted input.
        frozen_payload = json.loads(canonical_bytes(payload, 8192))
        operation = Operation(operation_id, kind, frozen_payload, digest, timeout_seconds, now,
                              now + timedelta(seconds=timeout_seconds), asyncio.get_running_loop().time() + timeout_seconds)
        self.records[operation_id] = operation
        operation.task = asyncio.create_task(self._run(operation), name=f"source:{operation_id}")
        operation.task.add_done_callback(lambda task: self._finish(operation, task))
        operation.watchdog = asyncio.create_task(self._watch_deadline(operation), name=f"deadline:{operation_id}")
        return self.view(operation), True

    async def _run(self, operation: Operation) -> None:
        async with self.semaphore:
            if operation.cancel_requested:
                return
            operation.status = "running"
            # Providers hold request counters/raw records, so one instance per operation.
            provider = self.provider_factory()
            try:
                result = await provider.run(operation.kind, operation.payload)
                if not isinstance(result, dict):
                    raise OperationError("INVALID_RESULT", "Provider result must be an object", 502)
                serialized = canonical_bytes(result, self.result_limit(operation))
                operation.candidate_result = json.loads(serialized)
            finally:
                # A trusted provider exposes only bounded public-source evidence
                # after closing its HTTP streams, including on cancellation.
                diagnostic_reader = getattr(provider, "safe_diagnostics", None)
                if callable(diagnostic_reader):
                    try:
                        operation.candidate_diagnostics = self._safe_diagnostics(diagnostic_reader(), self.result_limit(operation))
                    except Exception:
                        operation.candidate_diagnostics = {"evidence_unavailable_reason": "DIAGNOSTIC_READ_FAILED"}

    def _safe_diagnostics(self, details: Any, maximum: int | None = None) -> dict | None:
        if not isinstance(details, dict):
            return None
        allowed = {}
        if isinstance(details.get("raw_responses"), list):
            allowed["raw_responses"] = details["raw_responses"]
        if isinstance(details.get("announcement"), dict):
            allowed["announcement"] = details["announcement"]
        count = details.get("request_count")
        if type(count) is int and 0 <= count <= 64:
            allowed["request_count"] = count
        if not allowed:
            return None
        try:
            return json.loads(canonical_bytes(allowed, self.max_result_bytes if maximum is None else maximum))
        except OperationError:
            # Do not retain an unbounded object or disclose exception text.
            return {"evidence_unavailable_reason": "DIAGNOSTIC_BYTE_OR_FORMAT_LIMIT"}

    async def _watch_deadline(self, operation: Operation) -> None:
        await asyncio.sleep(max(0, operation.deadline_monotonic - asyncio.get_running_loop().time()))
        if not operation.exit_confirmed:
            self._request_cancel(operation, "OPERATION_TIMEOUT")

    def _request_cancel(self, operation: Operation, reason: str) -> None:
        if operation.exit_confirmed or operation.cancel_requested:
            return
        operation.cancel_requested = True
        operation.stop_code = reason
        if operation.task is not None and not operation.task.done():
            operation.task.cancel()

    def _finish(self, operation: Operation, task: asyncio.Task) -> None:
        # Only a completed provider task is exit evidence, including cancellation
        # before its coroutine entered. No HTTP context or deadline sets this flag.
        if operation.exit_confirmed:
            return
        exc = None if task.cancelled() else task.exception()
        # A provider that returns without yielding can delay the watchdog. It
        # still cannot publish a late success: admission deadline is monotonic.
        if not operation.cancel_requested and asyncio.get_running_loop().time() >= operation.deadline_monotonic:
            operation.cancel_requested = True
            operation.stop_code = "OPERATION_TIMEOUT"
        if operation.cancel_requested or task.cancelled():
            operation.result = None
            operation.diagnostics = operation.candidate_diagnostics
            operation.status = "failed" if operation.stop_code == "OPERATION_TIMEOUT" else "cancelled"
            operation.error = {"code": operation.stop_code or "OPERATION_CANCELLED",
                               "message": "Source coroutine exited after the stop request"}
        elif exc is not None:
            operation.result = None
            operation.diagnostics = operation.candidate_diagnostics
            code = getattr(exc, "code", "SOURCE_OPERATION_FAILED")
            if not isinstance(code, str) or re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", code) is None:
                code = "SOURCE_OPERATION_FAILED"
            # Never reflect upstream body/details, credentials or traceback.
            operation.status = "failed"
            operation.error = {"code": code, "message": "Source operation failed; inspect the stable error code"}
            if isinstance(exc, DataError):
                operation.diagnostics = self._safe_diagnostics(exc.details, self.result_limit(operation)) or operation.diagnostics
        else:
            operation.status = "completed"
            operation.result = operation.candidate_result
            # Successful source results already include their raw responses.
            operation.diagnostics = None
        operation.candidate_result = None
        operation.candidate_diagnostics = None
        operation.exit_confirmed = True
        if operation.watchdog is not None and not operation.watchdog.done():
            operation.watchdog.cancel()
        receipt = self.view(operation)
        receipt.pop("receipt_sha256")
        operation.receipt_sha256 = hashlib.sha256(canonical_bytes(receipt, self.result_limit(operation) + 8192)).hexdigest()
        operation.ended.set()

    def _lookup(self, operation_id: str) -> Operation:
        if operation_id in self.tombstones:
            raise OperationError("OPERATION_ACKED", "Operation was acknowledged and cannot be reused", 410)
        operation = self.records.get(operation_id)
        if operation is None:
            raise OperationError("OPERATION_UNKNOWN", "Operation is unknown; no exit can be inferred", 404)
        return operation

    def get(self, operation_id: str) -> dict:
        return self.view(self._lookup(operation_id))

    async def cancel(self, operation_id: str) -> dict:
        operation = self._lookup(operation_id)
        self._request_cancel(operation, "OPERATION_CANCELLED")
        if not operation.exit_confirmed:
            # Event wait cancellation cannot cancel the provider task. Repeated
            # DELETE does not inject a second cancellation into cleanup code.
            try:
                await asyncio.wait_for(operation.ended.wait(), self.cancel_wait_seconds)
            except TimeoutError:
                pass
        return self.view(operation)

    def acknowledge(self, operation_id: str, receipt_sha256: str) -> dict:
        tombstone = self.tombstones.get(operation_id)
        if tombstone:
            if receipt_sha256 != tombstone.receipt_sha256:
                raise OperationError("RECEIPT_MISMATCH", "Acknowledgment receipt does not match", 409)
            return {"schema_version": SCHEMA_VERSION, "instance_id": self.instance_id,
                    "operation_id": operation_id, "acked": True}
        operation = self._lookup(operation_id)
        if not operation.exit_confirmed or operation.status not in TERMINAL:
            raise OperationError("OPERATION_NOT_TERMINAL", "Operation has not confirmed exit", 409)
        if not isinstance(receipt_sha256, str) or receipt_sha256 != operation.receipt_sha256:
            raise OperationError("RECEIPT_MISMATCH", "Acknowledgment receipt does not match", 409)
        self.tombstones[operation_id] = Tombstone(operation.input_hash, receipt_sha256)
        del self.records[operation_id]
        return {"schema_version": SCHEMA_VERSION, "instance_id": self.instance_id,
                "operation_id": operation_id, "acked": True}

    def view(self, operation: Operation) -> dict:
        return {"schema_version": SCHEMA_VERSION, "instance_id": self.instance_id,
                "operation_id": operation.operation_id, "kind": operation.kind,
                "input_hash": operation.input_hash, "status": operation.status,
                "cancel_requested": operation.cancel_requested, "exit_confirmed": operation.exit_confirmed,
                "created_at": timestamp(operation.created_at), "deadline_at": timestamp(operation.deadline_at),
                "result": operation.result, "diagnostics": operation.diagnostics,
                "error": operation.error, "receipt_sha256": operation.receipt_sha256}

    async def shutdown(self) -> bool:
        self.closed = True
        unfinished = [op for op in self.records.values() if not op.exit_confirmed]
        for operation in unfinished:
            self._request_cancel(operation, "SERVICE_STOPPING")
        if unfinished:
            try:
                await asyncio.wait_for(asyncio.gather(*(op.ended.wait() for op in unfinished)), self.cancel_wait_seconds)
            except TimeoutError:
                return False
        return True
