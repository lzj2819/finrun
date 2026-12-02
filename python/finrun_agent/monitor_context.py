"""Bounded frozen monitor context, kept separate from model evidence and prompts."""
from __future__ import annotations

from copy import deepcopy
from datetime import date
import json
import re

from .model import AgentError
from .reports import ReportValidationError, validate_monitor_context_refs

MONITOR_ANALYSIS_VERSION = "monitor-analysis-0.1.0"
MAX_CONTEXT_BYTES = 64 * 1024
METRICS = {"revenue_yoy", "parent_net_profit_yoy", "operating_cash_flow_yoy", "debt_ratio", "net_margin", "cashflow_profit_coverage"}
RULES = {"R-01", "R-02", "R-03", "R-04"}
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}")
_DECIMAL = re.compile(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?")


def _reject() -> None:
    raise AgentError("MONITOR_CONTEXT_INVALID")


def _object(value: object, keys: set[str]) -> dict:
    if not isinstance(value, dict) or set(value) != keys:
        _reject()
    return value


def _text(value: object, maximum: int) -> bool:
    return isinstance(value, str) and 1 <= len(value) <= maximum


def _number(value: object) -> bool:
    return value is None or isinstance(value, str) and len(value) <= 100 and _DECIMAL.fullmatch(value) is not None


def _refs(value: object) -> None:
    if (not isinstance(value, list) or not 1 <= len(value) <= 12
            or any(not isinstance(item, str) or _ID.fullmatch(item) is None for item in value)
            or len(set(value)) != len(value)):
        _reject()


def _reason(value: object) -> None:
    if value is None:
        return
    item = _object(value, {"code", "message"})
    if not _text(item["code"], 128) or not _text(item["message"], 4096):
        _reject()


def _baseline(value: object) -> None:
    baseline = _object(value, {"current_period", "metrics", "rules"})
    period = _object(baseline["current_period"], {"start", "end", "type"})
    end = {"Q1": "03-31", "H1": "06-30", "Q3": "09-30", "FY": "12-31"}.get(period["type"]) if isinstance(period["type"], str) else None
    try:
        if (not isinstance(period["start"], str) or not isinstance(period["end"], str)
                or date.fromisoformat(period["end"]).isoformat() != period["end"]
                or period["start"] != period["end"][:4] + "-01-01" or period["end"][5:] != end):
            _reject()
    except ValueError:
        _reject()
    metrics = _object(baseline["metrics"], METRICS)
    for key, value in metrics.items():
        item = _object(value, {"metric_id", "status", "value_decimal", "unit", "formula", "reason", "evidence_ids", "absolute_change_decimal"})
        if (item["metric_id"] != key or item["status"] not in ("available", "unknown", "not_applicable")
                or item["unit"] != "ratio" or not _text(item["formula"], 512)
                or not _number(item["value_decimal"]) or not _number(item["absolute_change_decimal"])
                or (item["status"] == "available") != (item["value_decimal"] is not None)):
            _reject()
        _refs(item["evidence_ids"])
        _reason(item["reason"])
    rules = _object(baseline["rules"], RULES)
    for key, value in rules.items():
        item = _object(value, {"rule_id", "state", "condition", "evidence_ids", "reason"})
        if (item["rule_id"] != key or item["state"] not in ("triggered", "not_triggered", "unknown")
                or not _text(item["condition"], 512)):
            _reject()
        _refs(item["evidence_ids"])
        _reason(item["reason"])


def validate_frozen_monitor_context(value: object) -> dict:
    """Validate a Go-owned immutable projection; no baseline is model evidence.

    Missing/empty context is the ordinary-run contract. A nonempty baseline
    reference must have the frozen three-field projection, and an empty
    reference cannot carry an unbound baseline. Return a defensive copy.
    """
    if isinstance(value, dict) and not value:
        return {}
    refs = {"monitor_id", "version_id", "comparison_baseline_report_id"}
    if not isinstance(value, dict) or set(value) - (refs | {"baseline_report"}) or refs - set(value):
        _reject()
    try:
        validate_monitor_context_refs({key: value[key] for key in refs})
        encoded = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
    except (ReportValidationError, TypeError, ValueError, UnicodeError, RecursionError):
        _reject()
    if len(encoded) > MAX_CONTEXT_BYTES:
        _reject()
    baseline = value.get("baseline_report")
    if value["comparison_baseline_report_id"]:
        _baseline(baseline)
    elif baseline is not None:
        _reject()
    return deepcopy(value)
