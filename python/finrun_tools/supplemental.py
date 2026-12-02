"""Two registered, network-free analyses over the six-field frozen snapshot.

These tools do not infer receivables, bank borrowing, monetary funds, operating
receipts/payments or business causes from aggregate statement values.
"""

from __future__ import annotations

from decimal import Decimal, localcontext

from .metrics import (calculate as calculate_basics, comparable_reason,
                      decimal_text, missing_reason, ratio_text, reason, value)
from .protocol import ProtocolError, snapshot_hash

TOOL_VERSION = "0.1.0"
TOOLS = ("cashflow_analysis", "debt_analysis")


def _metric(metric_id: str, refs: list[str], formula: str, unit: str, *,
            number: str | None = None, why: dict | None = None,
            not_applicable: bool = False, change: bool = False) -> dict:
    return {"metric_id": metric_id, "status": ("not_applicable" if not_applicable else "unknown") if why else "available",
            "value_decimal": number, "unit": unit, "formula": formula,
            "reason": why, "evidence_ids": refs, "is_change": change}


def _difference(snapshot: dict, field: str, metric_id: str) -> dict:
    refs = [("current", field), ("previous", field)]
    why = comparable_reason(snapshot) or missing_reason(snapshot, refs)
    number = None if why else decimal_text(value(snapshot, "current", field) - value(snapshot, "previous", field))
    return _metric(metric_id, [f"{part}.{name}" for part, name in refs], "current - previous", "yuan", number=number, why=why, change=True)


def _copy_metric(metric: dict) -> dict:
    return {key: metric[key] for key in ("metric_id", "status", "value_decimal", "unit", "formula", "reason", "evidence_ids")} | {"is_change": False}


def calculate(snapshot: dict, tool_name: str) -> dict:
    if tool_name not in TOOLS:
        raise ProtocolError("UNSUPPORTED_TOOL", "Supplemental tool is not registered")
    basics = calculate_basics(snapshot)  # validates all current identity/scope/core fields
    with localcontext() as context:
        context.prec = 512
        if tool_name == "cashflow_analysis":
            refs = [("current", "operating_cash_flow"), ("current", "net_profit")]
            why = missing_reason(snapshot, refs)
            gap = None if why else decimal_text(value(snapshot, "current", "operating_cash_flow") - value(snapshot, "current", "net_profit"))
            metrics = {
                "operating_cash_flow_yoy": _copy_metric(basics["metrics"]["operating_cash_flow_yoy"]),
                "cashflow_profit_coverage": _copy_metric(basics["metrics"]["cashflow_profit_coverage"]),
                "operating_cash_flow_change_amount": _difference(snapshot, "operating_cash_flow", "operating_cash_flow_change_amount"),
                "cashflow_profit_gap": _metric("cashflow_profit_gap", [f"{a}.{b}" for a, b in refs], "operating_cash_flow - net_profit", "yuan", number=gap, why=why),
            }
            uncovered = [{"field_id": name, "reason_code": "OUTSIDE_FROZEN_FIELDS", "affects_quality": False}
                         for name in ("operating_cash_receipts", "operating_cash_payments")]
        else:
            previous_refs = [("previous", "total_liabilities"), ("previous", "total_assets")]
            why = comparable_reason(snapshot) or missing_reason(snapshot, previous_refs)
            p_liab, p_assets = value(snapshot, "previous", "total_liabilities"), value(snapshot, "previous", "total_assets")
            not_applicable = False
            if why is None and p_assets <= 0:
                why = reason("NON_POSITIVE_DENOMINATOR", "Prior-period total_assets must be positive")
                not_applicable = True
            prior = _metric("previous_debt_ratio", [f"{a}.{b}" for a, b in previous_refs], "previous.total_liabilities / previous.total_assets", "ratio",
                            number=None if why else ratio_text(p_liab, p_assets), why=why, not_applicable=not_applicable)
            current = _copy_metric(basics["metrics"]["debt_ratio"])
            change_why = current["reason"] or prior["reason"]
            delta = None if change_why else ratio_text(value(snapshot, "current", "total_liabilities") / value(snapshot, "current", "total_assets") - p_liab / p_assets, Decimal(1))
            metrics = {"debt_ratio": current, "previous_debt_ratio": prior,
                       "debt_ratio_change": _metric("debt_ratio_change", ["current.total_liabilities", "current.total_assets", "previous.total_liabilities", "previous.total_assets"], "current debt ratio - previous debt ratio", "ratio", number=delta, why=change_why,
                                                    not_applicable=change_why is not None and current["status"] != "unknown" and prior["status"] != "unknown", change=True)}
            uncovered = [{"field_id": name, "reason_code": "OUTSIDE_FROZEN_FIELDS", "affects_quality": True}
                         for name in ("short_term_borrowings", "long_term_borrowings", "monetary_funds")]
    limitations = [{"metric_id": key, "status": item["status"], "reason": item["reason"]}
                   for key, item in metrics.items() if item["status"] != "available"]
    return {"tool_version": TOOL_VERSION, "tool_name": tool_name,
            "snapshot_id": snapshot["snapshot_id"], "input_hash": snapshot_hash(snapshot),
            "source_mode": snapshot["source_mode"],
            "data_quality": "partial" if any(item["status"] == "unknown" for item in metrics.values()) or any(item["affects_quality"] for item in uncovered) else "complete",
            "metrics": metrics, "limitations": limitations, "uncovered_items": uncovered}
