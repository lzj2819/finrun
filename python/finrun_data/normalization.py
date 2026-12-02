"""Versioned financial field mapping; no floats, inferred zeros or fallback periods."""
from __future__ import annotations

import datetime as dt
import hashlib
import re
from decimal import Decimal, InvalidOperation

from finrun_tools.protocol import canonical_snapshot_bytes, snapshot_hash, validate_snapshot

from .errors import DataError

MAPPING_VERSION = "eastmoney-consolidated-ytd-cny-yuan.1"
FIELD_MAP = {
    "revenue": ("income_statement", "OPERATE_INCOME"),
    "parent_net_profit": ("income_statement", "PARENT_NETPROFIT"),
    "net_profit": ("income_statement", "NETPROFIT"),
    "operating_cash_flow": ("cash_flow", "NETCASH_OPERATE"),
    "total_assets": ("balance_sheet", "TOTAL_ASSETS"),
    "total_liabilities": ("balance_sheet", "TOTAL_LIABILITIES"),
}
TYPE_NAMES = {"Q1": ("一季报", "第一季度报告"), "H1": ("中报", "半年报", "半年度报告"),
              "Q3": ("三季报", "第三季度报告"), "FY": ("年报", "年度报告")}


def decimal_value(value: object) -> tuple[str | None, str | None]:
    if value is None:
        return None, "source_null"
    if value in ("", "--", "-", "不适用"):
        return None, "source_placeholder"
    if isinstance(value, bool) or isinstance(value, float):
        raise DataError("DATA_PRECISION_UNCONFIRMED", "金额必须从原JSON十进制字面量解析，不能接受float/bool")
    if not isinstance(value, (str, int, Decimal)):
        raise DataError("SOURCE_FORMAT_CHANGED", "金额字段格式发生变化")
    try:
        number = Decimal(value)
    except (InvalidOperation, ValueError) as exc:
        raise DataError("SOURCE_FORMAT_CHANGED", "金额字段不是合法十进制数值") from exc
    if not number.is_finite():
        raise DataError("SOURCE_FORMAT_CHANGED", "金额字段不能为NaN或Infinity")
    if abs(number.adjusted()) > 80:
        raise DataError("SOURCE_FORMAT_CHANGED", "金额精度或指数超出受控范围")
    text = format(number, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    if number.is_zero():
        text = "0"
    if len(text) > 100 or not re.fullmatch(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?", text):
        raise DataError("SOURCE_FORMAT_CHANGED", "金额超出跨语言协议范围")
    return text, None


def comparison_period(period: dict) -> dict:
    year = int(period["end"][:4]) - 1
    return {"start": f"{year}-01-01", "end": f"{year}{period['end'][4:]}", "type": period["type"]}


def effective_projection(snapshot: dict) -> dict:
    result = {key: snapshot[key] for key in ("source_mode", "company")}
    for side in ("current", "previous"):
        bundle = snapshot[side]
        result[side] = {key: value for key, value in bundle.items() if key != "fields"}
        result[side]["fields"] = {key: {"value_decimal": value["value_decimal"], "missing_reason": value["missing_reason"]}
                                  for key, value in bundle["fields"].items()}
    return result


def effective_hash(snapshot: dict) -> str:
    return hashlib.sha256(canonical_snapshot_bytes(effective_projection(snapshot))).hexdigest()


def normalize_financials(company: dict, announcement: dict, statements: dict[str, tuple[list[dict], dict]],
                         snapshot_id: str) -> dict:
    if announcement.get("is_revision"):
        raise DataError("REVISION_DATA_UNCONFIRMED", "修订已发现，无法仅凭更新时间证明结构化数值已同步更正",
                        {"announcement": announcement})
    snapshot = {"snapshot_id": snapshot_id, "source_mode": "online",
                "company": {key: company[key] for key in ("code", "exchange", "name")}}
    evidence, updates = [], {}
    for side, period in (("current", announcement["period"]), ("previous", comparison_period(announcement["period"]))):
        fields = {}
        for field, (statement, raw_field) in FIELD_MAP.items():
            rows, response = statements.get(statement, ([], None))
            matching = []
            for row in rows:
                if not isinstance(row, dict):
                    raise DataError("SOURCE_FORMAT_CHANGED", "三表响应包含非对象记录")
                if row.get("SECURITY_CODE") != company["code"] or row.get("SECUCODE") != company["code"] + "." + company["exchange"]:
                    raise DataError("DATA_IDENTITY_MISMATCH", "三表证券身份与查询不一致")
                date = str(row.get("REPORT_DATE", ""))[:10]
                if date not in (announcement["period"]["end"], comparison_period(announcement["period"])["end"]):
                    raise DataError("DATA_PERIOD_MISMATCH", "来源返回了未请求报告期")
                if date == period["end"]:
                    matching.append(row)
            if len(matching) > 1:
                raise DataError("DATA_VERSION_AMBIGUOUS", "同一证券报告期存在多条无法唯一确认的数据版本")
            row = matching[0] if matching else None
            ref = f"source.{statement}.{side}.{field}"
            if row is None:
                fields[field] = {"value_decimal": None, "missing_reason": "source_period_or_statement_missing", "source_ref": None}
                continue
            if row.get("CURRENCY") != "CNY" or row.get("REPORT_TYPE") not in TYPE_NAMES[period["type"]]:
                raise DataError("DATA_SCOPE_UNCONFIRMED", "币种或报告类型与版本化累计合并报表映射不一致")
            # The endpoint and mapping version specify consolidated yuan/YTD. A
            # conflicting explicit upstream marker must not be overwritten.
            if row.get("AMOUNT_UNIT") not in (None, "元", "yuan") or row.get("CONSOLIDATION") not in (None, "合并", "consolidated"):
                raise DataError("DATA_SCOPE_UNCONFIRMED", "来源单位或合并范围与已验证协议冲突")
            if raw_field not in row:
                value, missing = None, "source_field_absent"
            else:
                value, missing = decimal_value(row[raw_field])
            fields[field] = {"value_decimal": value, "missing_reason": missing, "source_ref": ref}
            update = row.get("UPDATE_DATE")
            notice = row.get("NOTICE_DATE")
            for date_value in (update, notice):
                if date_value is not None:
                    try:
                        dt.datetime.fromisoformat(str(date_value))
                    except ValueError as exc:
                        raise DataError("SOURCE_FORMAT_CHANGED", "来源数据版本日期格式发生变化") from exc
            updates[f"{statement}.{side}"] = {"updated_at": update, "notice_at": notice}
            evidence.append({"id": ref, "raw_response_sha256": response["sha256"], "provider": "eastmoney_finance",
                             "statement": statement, "raw_field": raw_field, "report_date": period["end"],
                             "source_url": response["request"]["url"], "source_updated_at": update,
                             "value_decimal": value, "currency": "CNY", "amount_unit": "yuan",
                             "consolidation": "consolidated", "flow_basis": "point_in_time" if statement == "balance_sheet" else "year_to_date"})
        snapshot[side] = {"period": period, "currency": "CNY", "amount_unit": "yuan", "consolidation": "consolidated",
                          "flow_basis": "year_to_date", "fields": fields}
    for key in ("revenue", "parent_net_profit"):
        if snapshot["current"]["fields"][key]["value_decimal"] is None:
            raise DataError("LATEST_DATA_PENDING", "已发现最新报告，最新期营业收入或归母净利润尚不可用", {"announcement": announcement})
    validate_snapshot(snapshot)
    quality = "partial" if any(field["value_decimal"] is None for side in ("current", "previous") for field in snapshot[side]["fields"].values()) else "complete"
    return {"snapshot": snapshot, "input_hash": snapshot_hash(snapshot), "effective_hash": effective_hash(snapshot),
            "evidence": evidence, "quality": quality, "source_version": {"provider": "eastmoney_finance", "mapping_version": MAPPING_VERSION,
            "announcement_id": announcement["announcement_id"], "period_end": announcement["period"]["end"], "statement_updates": updates}}
