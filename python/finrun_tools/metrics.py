"""PRD six metrics and four demonstration rules over normalized Decimals."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_EVEN, localcontext

from .protocol import FIELDS, ProtocolError, validate_snapshot

RATIO_DECIMAL_PLACES = 32
EXPECTED_PERIOD_ENDS = {"Q1": "03-31", "H1": "06-30", "Q3": "09-30", "FY": "12-31"}


def decimal_text(value: Decimal) -> str:
    if value == 0:
        return "0"
    text = format(value, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def ratio_text(numerator: Decimal, denominator: Decimal) -> str:
    quantum = Decimal(1).scaleb(-RATIO_DECIMAL_PLACES)
    return decimal_text((numerator / denominator).quantize(quantum, rounding=ROUND_HALF_EVEN))


def value(snapshot: dict, bundle: str, field: str) -> Decimal | None:
    text = snapshot[bundle]["fields"][field]["value_decimal"]
    return None if text is None else Decimal(text)


def reason(code: str, message: str) -> dict:
    return {"code": code, "message": message}


def valid_ytd_period(bundle: dict) -> bool:
    period = bundle["period"]
    year = period["end"][:4]
    return period["start"] == year + "-01-01" and period["end"][5:] == EXPECTED_PERIOD_ENDS[period["type"]]


def comparable_reason(snapshot: dict) -> dict | None:
    current, previous = snapshot["current"], snapshot["previous"]
    expected = {"currency": "CNY", "amount_unit": "yuan", "consolidation": "consolidated", "flow_basis": "year_to_date"}
    if any(previous[key] != expected_value for key, expected_value in expected.items()):
        return reason("COMPARISON_SCOPE_UNCONFIRMED", "Prior-period currency, unit, consolidation or cumulative basis is unconfirmed")
    current_period, prior_period = current["period"], previous["period"]
    if (
        not valid_ytd_period(previous)
        or prior_period["type"] != current_period["type"]
        or int(prior_period["end"][:4]) != int(current_period["end"][:4]) - 1
        or prior_period["end"][5:] != current_period["end"][5:]
    ):
        return reason("PERIOD_NOT_COMPARABLE", "Comparison must use the same prior-year cumulative period")
    return None


def missing_reason(snapshot: dict, refs: list[tuple[str, str]]) -> dict | None:
    missing = [f"{bundle}.{field}: {snapshot[bundle]['fields'][field]['missing_reason']}" for bundle, field in refs if value(snapshot, bundle, field) is None]
    return reason("FIELD_MISSING", "; ".join(missing)) if missing else None


def make_metric(metric_id: str, formula: str, refs: list[tuple[str, str]], *, status: str,
                value_decimal: str | None = None, why: dict | None = None,
                delta: str | None = None) -> dict:
    return {
        "metric_id": metric_id, "status": status, "value_decimal": value_decimal,
        "unit": "ratio", "formula": formula, "reason": why,
        "evidence_ids": [f"{bundle}.{field}" for bundle, field in refs],
        "absolute_change_decimal": delta,
    }


def yoy(snapshot: dict, metric_id: str, field: str, comparison: dict | None) -> dict:
    refs = [("current", field), ("previous", field)]
    formula = "(current - previous) / previous"
    why = comparison or missing_reason(snapshot, refs)
    if why:
        return make_metric(metric_id, formula, refs, status="unknown", why=why)
    current, previous = value(snapshot, "current", field), value(snapshot, "previous", field)
    assert current is not None and previous is not None
    delta = decimal_text(current - previous)
    if previous <= 0:
        return make_metric(metric_id, formula, refs, status="not_applicable", delta=delta,
                           why=reason("NON_POSITIVE_COMPARISON_BASE", "Prior-year base must be positive for a meaningful YoY ratio"))
    return make_metric(metric_id, formula, refs, status="available", delta=delta,
                       value_decimal=ratio_text(current - previous, previous))


def current_ratio(snapshot: dict, metric_id: str, numerator_field: str, denominator_field: str) -> dict:
    refs = [("current", numerator_field), ("current", denominator_field)]
    formula = f"{numerator_field} / {denominator_field}"
    why = missing_reason(snapshot, refs)
    if why:
        return make_metric(metric_id, formula, refs, status="unknown", why=why)
    numerator, denominator = value(snapshot, "current", numerator_field), value(snapshot, "current", denominator_field)
    assert numerator is not None and denominator is not None
    if denominator <= 0:
        return make_metric(metric_id, formula, refs, status="not_applicable",
                           why=reason("NON_POSITIVE_DENOMINATOR", f"{denominator_field} must be positive"))
    return make_metric(metric_id, formula, refs, status="available", value_decimal=ratio_text(numerator, denominator))


def make_rule(rule_id: str, condition: str, evidence_ids: list[str], *, triggered: bool | None,
              why: dict | None = None) -> dict:
    return {
        "rule_id": rule_id,
        "state": "unknown" if triggered is None else ("triggered" if triggered else "not_triggered"),
        "condition": condition, "evidence_ids": evidence_ids, "reason": why,
    }


def build_rules(snapshot: dict, metrics: dict) -> dict:
    revenue = metrics["revenue_yoy"]
    profit = metrics["parent_net_profit_yoy"]
    debt = metrics["debt_ratio"]
    c_revenue, p_revenue = value(snapshot, "current", "revenue"), value(snapshot, "previous", "revenue")
    c_profit, p_profit = value(snapshot, "current", "parent_net_profit"), value(snapshot, "previous", "parent_net_profit")
    # Cross multiplication uses source Decimal precision, never a displayed ratio.
    r1 = None if revenue["status"] != "available" else c_revenue - p_revenue <= p_revenue * Decimal("-0.10")
    r2 = None if profit["status"] != "available" else (c_profit - p_profit <= p_profit * Decimal("-0.20") or p_profit > 0 > c_profit)
    cash_refs = [("current", "net_profit"), ("current", "operating_cash_flow")]
    cash_why = missing_reason(snapshot, cash_refs)
    c_net_profit, c_cash = value(snapshot, "current", "net_profit"), value(snapshot, "current", "operating_cash_flow")
    r3 = None if cash_why else c_net_profit > 0 and c_cash < 0
    liabilities, assets = value(snapshot, "current", "total_liabilities"), value(snapshot, "current", "total_assets")
    r4 = None if debt["status"] != "available" else liabilities >= assets * Decimal("0.70")
    return {
        "R-01": make_rule("R-01", "Comparable revenue YoY <= -10%", revenue["evidence_ids"], triggered=r1, why=revenue["reason"] if r1 is None else None),
        "R-02": make_rule("R-02", "Comparable parent profit YoY <= -20%, or positive to negative parent profit", profit["evidence_ids"], triggered=r2, why=profit["reason"] if r2 is None else None),
        "R-03": make_rule("R-03", "Consolidated net profit > 0 and operating cash flow < 0", [f"{bundle}.{field}" for bundle, field in cash_refs], triggered=r3, why=cash_why),
        "R-04": make_rule("R-04", "Debt ratio >= 70%", debt["evidence_ids"], triggered=r4, why=debt["reason"] if r4 is None else None),
    }


def profit_transition(snapshot: dict, comparison: dict | None) -> dict:
    refs = [("current", "parent_net_profit"), ("previous", "parent_net_profit")]
    why = comparison or missing_reason(snapshot, refs)
    if why:
        return {"status": "unknown", "transition": None, "reason": why, "evidence_ids": [f"{bundle}.{field}" for bundle, field in refs]}
    current, previous = value(snapshot, "current", "parent_net_profit"), value(snapshot, "previous", "parent_net_profit")
    assert current is not None and previous is not None
    def sign(number: Decimal) -> str:
        return "positive" if number > 0 else ("negative" if number < 0 else "zero")
    before, after = sign(previous), sign(current)
    transition = "unchanged_profit_sign" if before == after else f"{before}_to_{after}"
    return {"status": "available", "transition": transition, "reason": None, "evidence_ids": [f"{bundle}.{field}" for bundle, field in refs]}


def calculate(snapshot: dict) -> dict:
    validate_snapshot(snapshot)
    expected = {"currency": "CNY", "amount_unit": "yuan", "consolidation": "consolidated", "flow_basis": "year_to_date"}
    if any(snapshot["current"][key] != expected_value for key, expected_value in expected.items()) or not valid_ytd_period(snapshot["current"]):
        raise ProtocolError("CURRENT_SCOPE_UNCONFIRMED", "Current snapshot must declare verified CNY/yuan/consolidated/year-to-date scope and a valid reporting period")
    core_missing = missing_reason(snapshot, [("current", "revenue"), ("current", "parent_net_profit")])
    if core_missing:
        raise ProtocolError("CURRENT_CORE_FIELDS_MISSING", "Current revenue and parent net profit are required for formal analysis")
    # Each decimal has at most 100 characters; 512 significant digits is enough
    # for exact subtraction/cross multiplication before ratio display rounding.
    with localcontext() as context:
        context.prec = 512
        comparison = comparable_reason(snapshot)
        metrics = {
            "revenue_yoy": yoy(snapshot, "revenue_yoy", "revenue", comparison),
            "parent_net_profit_yoy": yoy(snapshot, "parent_net_profit_yoy", "parent_net_profit", comparison),
            "operating_cash_flow_yoy": yoy(snapshot, "operating_cash_flow_yoy", "operating_cash_flow", comparison),
            "debt_ratio": current_ratio(snapshot, "debt_ratio", "total_liabilities", "total_assets"),
            "net_margin": current_ratio(snapshot, "net_margin", "net_profit", "revenue"),
            "cashflow_profit_coverage": current_ratio(snapshot, "cashflow_profit_coverage", "operating_cash_flow", "net_profit"),
        }
        rules = build_rules(snapshot, metrics)
        transition = profit_transition(snapshot, comparison)
    evidence = {}
    for bundle in ("current", "previous"):
        for field in FIELDS:
            entry = snapshot[bundle]["fields"][field]
            evidence[f"{bundle}.{field}"] = {
                "field_id": field, "value_decimal": entry["value_decimal"],
                "missing_reason": entry["missing_reason"], "source_ref": entry["source_ref"],
                "period": snapshot[bundle]["period"], "currency": snapshot[bundle]["currency"],
                "amount_unit": snapshot[bundle]["amount_unit"],
                "consolidation": snapshot[bundle]["consolidation"],
                "period_basis": "point_in_time" if field in ("total_assets", "total_liabilities") else snapshot[bundle]["flow_basis"],
                "attribution": "parent" if field == "parent_net_profit" else "consolidated",
            }
    limitations = []
    for metric in metrics.values():
        if metric["status"] != "available":
            limitations.append({"metric_id": metric["metric_id"], "status": metric["status"], "reason": metric["reason"]})
    return {
        "tool_version": "0.1.0", "rules_version": "demo-0.1.0",
        "snapshot_id": snapshot["snapshot_id"], "source_mode": snapshot["source_mode"],
        "ratio_decimal_places": str(RATIO_DECIMAL_PLACES), "ratio_rounding": "half_even",
        "data_quality": "partial" if any(metric["status"] == "unknown" for metric in metrics.values()) else "complete",
        "metrics": metrics, "rules": rules, "profit_transition": transition,
        "evidence": evidence, "limitations": limitations,
    }
