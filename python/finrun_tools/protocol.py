"""Validate the small v0.1 protocol without optional third-party packages."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import date
from typing import Any

SCHEMA_VERSION = "0.1.0"
TOOL_NAME = "financial_metrics"
TOOL_NAMES = (TOOL_NAME, "cashflow_analysis", "debt_analysis", "validate_report")
MAX_INPUT_BYTES = 1_048_576
DECIMAL_PATTERN = r"^-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?$"
FIELDS = (
    "revenue", "parent_net_profit", "net_profit", "operating_cash_flow",
    "total_assets", "total_liabilities",
)
ID_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$"


class ProtocolError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _object(value: Any, keys: set[str], path: str) -> dict:
    if not isinstance(value, dict) or set(value) != keys:
        raise ProtocolError("INVALID_INPUT", f"{path}: object fields do not match schema")
    return value


def _text(value: Any, path: str, *, maximum: int = 512) -> str:
    if not isinstance(value, str) or not value or len(value) > maximum:
        raise ProtocolError("INVALID_INPUT", f"{path}: expected bounded nonempty string")
    # A snapshot hash must have the same UTF-8 representation in every language.
    if any(0xD800 <= ord(char) <= 0xDFFF for char in value):
        raise ProtocolError("INVALID_INPUT", f"{path}: unpaired Unicode surrogate")
    return value


def _choice(value: Any, choices: tuple[str, ...], path: str) -> None:
    if not isinstance(value, str) or value not in choices:
        raise ProtocolError("INVALID_INPUT", f"{path}: unsupported enum value")


def _identifier(value: Any, path: str) -> None:
    if not isinstance(value, str) or re.fullmatch(ID_PATTERN, value) is None:
        raise ProtocolError("INVALID_INPUT", f"{path}: invalid identifier")


def canonical_snapshot_bytes(snapshot: dict) -> bytes:
    """Constrained canonical JSON v0.1; this is NOT general RFC 8785/JCS.

    The snapshot contains dictionaries with ASCII keys, strings and null only.
    No floats, integers, booleans or surrogate codepoints are valid. Strings use
    JSON escaping, printable Unicode remains literal (including U+2028/U+2029),
    keys sort lexically, whitespace is absent. Go must not use default Marshal:
    it escapes HTML and U+2028/U+2029. Shared vectors pin this distinction.
    """
    return json.dumps(
        snapshot, sort_keys=True, ensure_ascii=False, separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def snapshot_hash(snapshot: dict) -> str:
    return hashlib.sha256(canonical_snapshot_bytes(snapshot)).hexdigest()


def _period(value: Any, path: str) -> None:
    _object(value, {"start", "end", "type"}, path)
    for key in ("start", "end"):
        item = value[key]
        if not isinstance(item, str) or re.fullmatch(r"\d{4}-\d{2}-\d{2}", item) is None:
            raise ProtocolError("INVALID_INPUT", f"{path}.{key}: expected ISO date")
        try:
            date.fromisoformat(item)
        except ValueError as exc:
            raise ProtocolError("INVALID_INPUT", f"{path}.{key}: invalid date") from exc
    _choice(value["type"], ("Q1", "H1", "Q3", "FY"), f"{path}.type")


def _field(value: Any, path: str) -> None:
    _object(value, {"value_decimal", "missing_reason", "source_ref"}, path)
    number = value["value_decimal"]
    if number is None:
        _text(value["missing_reason"], f"{path}.missing_reason")
        if value["source_ref"] is not None:
            _text(value["source_ref"], f"{path}.source_ref")
        return
    if not isinstance(number, str) or len(number) > 100 or re.fullmatch(DECIMAL_PATTERN, number) is None:
        raise ProtocolError("INVALID_INPUT", f"{path}.value_decimal: expected finite decimal string")
    if value["missing_reason"] is not None:
        raise ProtocolError("INVALID_INPUT", f"{path}.missing_reason: must be null when value exists")
    _text(value["source_ref"], f"{path}.source_ref")


def _bundle(value: Any, path: str) -> None:
    _object(value, {"period", "currency", "amount_unit", "consolidation", "flow_basis", "fields"}, path)
    _period(value["period"], f"{path}.period")
    _choice(value["currency"], ("CNY", "unknown"), f"{path}.currency")
    _choice(value["amount_unit"], ("yuan", "unknown"), f"{path}.amount_unit")
    _choice(value["consolidation"], ("consolidated", "parent_only", "unknown"), f"{path}.consolidation")
    _choice(value["flow_basis"], ("year_to_date", "single_quarter", "unknown"), f"{path}.flow_basis")
    _object(value["fields"], set(FIELDS), f"{path}.fields")
    for field in FIELDS:
        _field(value["fields"][field], f"{path}.fields.{field}")


def validate_snapshot(snapshot: Any) -> dict:
    _object(snapshot, {"snapshot_id", "source_mode", "company", "current", "previous"}, "snapshot")
    _identifier(snapshot["snapshot_id"], "snapshot.snapshot_id")
    _choice(snapshot["source_mode"], ("sample", "online"), "snapshot.source_mode")
    company = _object(snapshot["company"], {"code", "exchange", "name"}, "snapshot.company")
    if not isinstance(company["code"], str) or re.fullmatch(r"[0-9]{6}", company["code"]) is None:
        raise ProtocolError("INVALID_INPUT", "snapshot.company.code: expected six digits")
    _choice(company["exchange"], ("SH", "SZ"), "snapshot.company.exchange")
    _text(company["name"], "snapshot.company.name", maximum=128)
    _bundle(snapshot["current"], "snapshot.current")
    _bundle(snapshot["previous"], "snapshot.previous")
    return snapshot


def validate_request(request: Any) -> dict:
    keys = {"schema_version", "tool_name", "call_id", "input_hash", "snapshot"}
    if isinstance(request, dict) and request.get("tool_name") == "validate_report":
        keys.add("report_input")
    _object(request, keys, "request")
    if request["schema_version"] != SCHEMA_VERSION or request["tool_name"] not in TOOL_NAMES:
        raise ProtocolError("UNSUPPORTED_PROTOCOL", "Unsupported schema version or fixed tool name")
    _identifier(request["call_id"], "request.call_id")
    digest = request["input_hash"]
    if not isinstance(digest, str) or re.fullmatch(r"[a-f0-9]{64}", digest) is None:
        raise ProtocolError("INVALID_INPUT", "request.input_hash: expected lowercase SHA-256")
    validate_snapshot(request["snapshot"])
    if snapshot_hash(request["snapshot"]) != digest:
        raise ProtocolError("INPUT_HASH_MISMATCH", "Snapshot content does not match input_hash")
    if request["tool_name"] == "validate_report":
        _object(request["report_input"], {"basics", "supplemental", "claims", "metadata"}, "request.report_input")
    return request


def decode_request(raw: bytes) -> dict:
    def unique_object(pairs: list[tuple[str, Any]]) -> dict:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise ProtocolError("INVALID_INPUT", "Duplicate JSON object key")
            result[key] = value
        return result

    def reject_number(_: str) -> None:
        raise ProtocolError("INVALID_INPUT", "Financial values must be decimal strings; JSON numbers are forbidden")

    # Version 0.1 financial snapshots still forbid all JSON numbers. The report
    # validator adds only a trusted metadata call count, checked after decoding.
    def parse_integer(text: str) -> int:
        if len(text) > 10:
            raise ProtocolError("INVALID_INPUT", "JSON integer is outside the report metadata bound")
        return int(text)

    try:
        request = json.loads(
            raw.decode("utf-8"), object_pairs_hook=unique_object,
            parse_float=reject_number, parse_int=parse_integer, parse_constant=reject_number,
        )
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ProtocolError("INVALID_INPUT", "Input must be one bounded UTF-8 JSON object") from exc
    def contains_number(value: Any) -> bool:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return True
        if isinstance(value, dict):
            return any(contains_number(item) for item in value.values())
        if isinstance(value, list):
            return any(contains_number(item) for item in value)
        return False

    if isinstance(request, dict) and request.get("tool_name") == "validate_report":
        checked = {key: item for key, item in request.items() if key != "report_input"}
    else:
        checked = request
    if contains_number(checked):
        reject_number("")
    return validate_request(request)


def response_identity(request: Any, tool_name: str = TOOL_NAME) -> dict:
    call_id = "unknown"
    digest = "unknown"
    if isinstance(request, dict):
        if isinstance(request.get("call_id"), str) and re.fullmatch(ID_PATTERN, request["call_id"]):
            call_id = request["call_id"]
        if isinstance(request.get("input_hash"), str) and re.fullmatch(r"[a-f0-9]{64}", request["input_hash"]):
            digest = request["input_hash"]
    return {"schema_version": SCHEMA_VERSION, "tool_name": tool_name, "call_id": call_id, "input_hash": digest}
