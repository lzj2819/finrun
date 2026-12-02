"""Validate structured model claims and render only program-owned prose.

Model responses cannot carry a free-form narrative, causal assertion, source
URL, report status, or financial number without a matching frozen subject.
Publication remains a separate Go transaction after these candidate checks.
"""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime
from decimal import Decimal
import json
import re
from typing import Any
from urllib.parse import urlsplit

from finrun_tools.metrics import calculate as calculate_basics, valid_ytd_period
from finrun_tools.protocol import DECIMAL_PATTERN, snapshot_hash
from finrun_tools.supplemental import TOOLS, calculate as calculate_supplemental

REPORT_VERSION = "0.1.0"
HYPOTHESES = {
    "cashflow_timing_or_accrual": "假设：现金收付与利润确认的时点或应计项目差异可能有关；当前数据不能确认具体原因，需查阅附注及经营收支细项。",
    "debt_structure_requires_details": "待核实假设：负债期限与资金结构可能影响偿债安排；当前未取得借款明细和货币资金，不能判断短期偿债压力。",
    "profit_change_requires_detail": "假设：利润变化可能与收入、成本费用或其他损益变化有关；当前汇总报表不能确认具体原因，需补充明细和附注。",
}
LABELS = {
    "revenue": "营业收入", "parent_net_profit": "归母净利润", "net_profit": "合并净利润",
    "operating_cash_flow": "经营活动净现金流", "total_assets": "总资产", "total_liabilities": "总负债",
    "revenue_yoy": "营业收入同比", "parent_net_profit_yoy": "归母净利润同比", "operating_cash_flow_yoy": "经营现金流同比",
    "debt_ratio": "资产负债率", "net_margin": "合并净利率", "cashflow_profit_coverage": "现金流利润覆盖率",
    "operating_cash_flow_change_amount": "经营净现金流绝对变化", "cashflow_profit_gap": "经营净现金流与合并净利润差额",
    "previous_debt_ratio": "比较期资产负债率", "debt_ratio_change": "资产负债率变化（比例值）",
    "short_term_borrowings": "短期借款", "long_term_borrowings": "长期借款", "monetary_funds": "货币资金",
    "operating_cash_receipts": "经营现金流入明细", "operating_cash_payments": "经营现金流出明细",
}
STATES = {"available": "可计算", "not_applicable": "不适用", "unknown": "无法判断",
          "triggered": "触发", "not_triggered": "未触发"}
DIRECTIONS = {"positive": "为正", "negative": "为负", "zero": "为零", "increase": "增加", "decrease": "减少", "unchanged": "不变"}


class ReportValidationError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message


def _fail(code: str, message: str) -> None:
    raise ReportValidationError(code, message)


def _object(item: Any, keys: set[str], path: str) -> dict:
    if not isinstance(item, dict) or set(item) != keys:
        _fail("CLAIMS_SCHEMA_INVALID", f"{path}: unexpected fields or object type")
    return item


def _direction(number: str, change: bool = False) -> str:
    value = Decimal(number)
    return (("increase" if value > 0 else "decrease" if value < 0 else "unchanged") if change
            else ("positive" if value > 0 else "negative" if value < 0 else "zero"))


def _same_json(left: Any, right: Any) -> bool:
    # Python equality alone considers True == 1. Wire identity must also retain
    # JSON types, including supplemental uncovered-item quality flags.
    try:
        return json.dumps(left, sort_keys=True, ensure_ascii=True, allow_nan=False) == json.dumps(right, sort_keys=True, ensure_ascii=True, allow_nan=False)
    except (TypeError, ValueError):
        return False


def _validated_inputs(snapshot: dict, basics: dict, supplemental: dict | None) -> dict:
    expected = calculate_basics(snapshot)
    if not _same_json(basics, expected):
        _fail("BASICS_BINDING_MISMATCH", "Basic result must exactly match the supplied frozen snapshot")
    supplemental = {} if supplemental is None else supplemental
    if not isinstance(supplemental, dict) or set(supplemental) - set(TOOLS):
        _fail("SUPPLEMENTAL_TOOL_INVALID", "Only the two registered supplemental results are allowed")
    for name, result in supplemental.items():
        if not _same_json(result, calculate_supplemental(snapshot, name)):
            _fail("SUPPLEMENTAL_BINDING_MISMATCH", "Supplemental result does not match its tool and frozen snapshot")
    return supplemental


def build_evidence(snapshot: dict, basics: dict, supplemental: dict | None = None) -> dict:
    supplemental = _validated_inputs(snapshot, basics, supplemental)
    subjects = {}
    for evidence_id, item in basics["evidence"].items():
        if (item["value_decimal"] is not None and item["currency"] == "CNY"
                and item["amount_unit"] == "yuan" and item["consolidation"] == "consolidated"
                and (item["period_basis"] == "point_in_time" or item["period_basis"] == "year_to_date"
                     and valid_ytd_period(snapshot[evidence_id.split(".")[0]]))):
            subjects[evidence_id] = {"subject_id": evidence_id, "value_decimal": item["value_decimal"],
                                     "direction": _direction(item["value_decimal"]), "unit": "yuan",
                                     "evidence_ids": [evidence_id]}
    for key, item in basics["metrics"].items():
        if item["status"] == "available":
            subjects[key] = {"subject_id": key, "value_decimal": item["value_decimal"],
                             "direction": _direction(item["value_decimal"], key.endswith("_yoy")),
                             "unit": item["unit"], "evidence_ids": item["evidence_ids"]}
        if item["absolute_change_decimal"] is not None:
            sid = key + ".absolute_change"
            subjects[sid] = {"subject_id": sid, "value_decimal": item["absolute_change_decimal"],
                             "direction": _direction(item["absolute_change_decimal"], True),
                             "unit": "yuan", "evidence_ids": item["evidence_ids"]}
    for name, result in supplemental.items():
        for key, item in result["metrics"].items():
            if item["status"] == "available":
                sid = name + "." + key
                subjects[sid] = {"subject_id": sid, "value_decimal": item["value_decimal"],
                                 "direction": _direction(item["value_decimal"], item["is_change"] or key.endswith("_yoy")),
                                 "unit": item["unit"], "evidence_ids": item["evidence_ids"]}
    options = {}
    if basics["rules"]["R-03"]["state"] == "triggered":
        options["cashflow_timing_or_accrual"] = {"text": HYPOTHESES["cashflow_timing_or_accrual"], "evidence_ids": ["current.net_profit", "current.operating_cash_flow"]}
    if basics["rules"]["R-04"]["state"] == "triggered":
        options["debt_structure_requires_details"] = {"text": HYPOTHESES["debt_structure_requires_details"], "evidence_ids": ["current.total_liabilities", "current.total_assets"]}
    if basics["metrics"]["parent_net_profit_yoy"]["absolute_change_decimal"] not in (None, "0"):
        options["profit_change_requires_detail"] = {"text": HYPOTHESES["profit_change_requires_detail"], "evidence_ids": ["current.parent_net_profit", "previous.parent_net_profit"]}
    return {"snapshot_id": snapshot["snapshot_id"], "input_hash": snapshot_hash(snapshot),
            "subjects": subjects, "hypothesis_options": options}


def _refs(actual: Any, expected: list[str]) -> bool:
    return (isinstance(actual, list) and all(isinstance(item, str) for item in actual)
            and len(actual) == len(set(actual)) and set(actual) == set(expected))


def validate_claims(claims: Any, evidence: dict) -> list[dict]:
    _object(claims, {"snapshot_id", "input_hash", "observations", "hypotheses"}, "claims")
    if claims["snapshot_id"] != evidence["snapshot_id"] or claims["input_hash"] != evidence["input_hash"]:
        _fail("CLAIMS_SNAPSHOT_MISMATCH", "Claims must bind the exact frozen snapshot")
    observations, hypotheses = claims["observations"], claims["hypotheses"]
    if not isinstance(observations, list) or not 1 <= len(observations) <= 12:
        _fail("CLAIMS_SCHEMA_INVALID", "One to twelve observations are required")
    if not isinstance(hypotheses, list) or len(hypotheses) > 3:
        _fail("CLAIMS_SCHEMA_INVALID", "At most three conditional hypotheses are allowed")
    seen, result = set(), []
    for observation in observations:
        _object(observation, {"subject_id", "value_decimal", "direction", "evidence_ids"}, "observation")
        sid = observation["subject_id"]
        if not isinstance(sid, str) or sid not in evidence["subjects"] or sid in seen:
            _fail("CLAIM_SUBJECT_INVALID", "Unknown or duplicate observation subject")
        subject = evidence["subjects"][sid]
        number = observation["value_decimal"]
        if not isinstance(number, str) or len(number) > 256 or re.fullmatch(DECIMAL_PATTERN, number) is None or Decimal(number) != Decimal(subject["value_decimal"]):
            _fail("CLAIM_VALUE_MISMATCH", "Claim number differs from the frozen subject")
        if observation["direction"] != subject["direction"]:
            _fail("CLAIM_DIRECTION_MISMATCH", "Claim direction differs from the frozen subject")
        if not _refs(observation["evidence_ids"], subject["evidence_ids"]):
            _fail("CLAIM_EVIDENCE_MISMATCH", "Claim evidence must exactly cover the frozen calculation")
        seen.add(sid)
        # Render the canonical program value rather than the model's formatting.
        result.append({"kind": "observation", **deepcopy(subject)})
    for hypothesis in hypotheses:
        _object(hypothesis, {"code", "evidence_ids"}, "hypothesis")
        code = hypothesis["code"]
        if not isinstance(code, str) or code not in evidence["hypothesis_options"] or code in seen:
            _fail("HYPOTHESIS_NOT_SUPPORTED", "Hypothesis is unknown, duplicated or not supported by the data")
        option = evidence["hypothesis_options"][code]
        if not _refs(hypothesis["evidence_ids"], option["evidence_ids"]):
            _fail("CLAIM_EVIDENCE_MISMATCH", "Hypothesis references do not match its condition")
        seen.add(code)
        result.append({"kind": "hypothesis", "code": code, **deepcopy(option)})
    return result


def validate_monitor_context_refs(value: object) -> dict:
    """Only reproducibility IDs enter report metadata, never a whole baseline."""
    keys = {"monitor_id", "version_id", "comparison_baseline_report_id"}
    if not isinstance(value, dict) or set(value) != keys:
        _fail("REPORT_METADATA_INVALID", "Monitor context requires exactly three reproducibility references")
    for key in ("monitor_id", "version_id", "comparison_baseline_report_id"):
        item = value[key]
        if key == "comparison_baseline_report_id" and item in (None, ""):
            continue
        if not isinstance(item, str) or re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}", item) is None:
            _fail("REPORT_METADATA_INVALID", "Monitor context references must be bounded safe identifiers")
    return deepcopy(value)


def build_report(snapshot: dict, basics: dict, supplemental: dict | None, claims: dict, metadata: dict) -> dict:
    supplemental = _validated_inputs(snapshot, basics, supplemental)
    evidence = build_evidence(snapshot, basics, supplemental)
    validated = validate_claims(claims, evidence)
    metadata_keys = {"run_id", "model", "model_mode", "model_calls", "generated_at", "source", "workflow_version", "prompt_version", "tool_decisions", "monitor_context"}
    if not isinstance(metadata, dict) or set(metadata) - metadata_keys or not isinstance(metadata.get("model"), str) or not 1 <= len(metadata["model"]) <= 128:
        _fail("REPORT_METADATA_INVALID", "An actual model name is required")
    if not isinstance(metadata.get("run_id"), str) or re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}", metadata["run_id"]) is None:
        _fail("REPORT_METADATA_INVALID", "A bounded run ID is required")
    generated_at = metadata.get("generated_at")
    try:
        if not isinstance(generated_at, str) or datetime.fromisoformat(generated_at.replace("Z", "+00:00")).tzinfo is None:
            raise ValueError
    except ValueError:
        _fail("REPORT_METADATA_INVALID", "generated_at requires an ISO timestamp with timezone")
    if metadata.get("model_mode") not in ("live", "mock"):
        _fail("REPORT_METADATA_INVALID", "Model mode must explicitly be live or mock")
    count = metadata.get("model_calls")
    if type(count) is not int or not 0 <= count <= 6 or metadata["model_mode"] == "live" and count == 0:
        _fail("REPORT_METADATA_INVALID", "A successful live report requires one to six model calls")
    for key in ("workflow_version", "prompt_version"):
        if key in metadata and (not isinstance(metadata[key], str) or not 1 <= len(metadata[key]) <= 256):
            _fail("REPORT_METADATA_INVALID", "Version metadata must be bounded strings")
    source = metadata.get("source", {})
    source_keys = {"disclosed_at", "queried_at", "financial_fetched_at", "latest_status", "announcement_url"}
    if not isinstance(source, dict) or set(source) - source_keys or any(item is not None and (not isinstance(item, str) or len(item) > 2048) for item in source.values()):
        _fail("REPORT_METADATA_INVALID", "Source metadata has invalid fields or types")
    decisions = metadata.get("tool_decisions", [])
    if not isinstance(decisions, list) or len(decisions) > 3 or not all(isinstance(item, dict) for item in decisions):
        _fail("REPORT_METADATA_INVALID", "At most three trace entries from two decision rounds are allowed")
    if "monitor_context" in metadata:
        validate_monitor_context_refs(metadata["monitor_context"])
    try:
        json.dumps(metadata, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (UnicodeError, TypeError, ValueError):
        _fail("REPORT_METADATA_INVALID", "Metadata must be finite UTF-8 JSON")
    # An API/model failure is never encoded as a partial report: it must never
    # reach this function with a success-shaped placeholder model response.
    quality = "partial" if basics["data_quality"] == "partial" or any(item["data_quality"] == "partial" for item in supplemental.values()) else "complete"
    return {"report_version": REPORT_VERSION, "status": "validated_candidate", "formal_report": False,
            "snapshot_id": snapshot["snapshot_id"], "input_hash": snapshot_hash(snapshot),
            "source_mode": snapshot["source_mode"], "quality": quality,
            "company": deepcopy(snapshot["company"]), "current_period": deepcopy(snapshot["current"]["period"]),
            "comparison_period": deepcopy(snapshot["previous"]["period"]),
            "metrics": deepcopy(basics["metrics"]), "rules": deepcopy(basics["rules"]),
            "evidence": deepcopy(basics["evidence"]), "supplemental": deepcopy(supplemental),
            "claims": validated, "limitations": deepcopy(basics["limitations"]),
            "metadata": deepcopy(metadata), "rules_version": basics["rules_version"],
            "scope_notice": "基于结构化合并报表；未自动阅读全部公告附注，不提供买卖建议、综合风险评分或违约概率。"}


def _safe(value: Any) -> str:
    # All source/model strings are text, never executable Markdown/HTML.
    text = str(value).replace("\r", " ").replace("\n", " ")
    return re.sub(r"([\\`*_{}\[\]()<>#!|])", r"\\\1", text)


def _label(subject_id: str) -> str:
    bits = subject_id.split(".")
    if bits[0] in ("current", "previous"):
        return ("本期" if bits[0] == "current" else "比较期") + LABELS.get(bits[1], bits[1])
    return LABELS.get(bits[-1], subject_id)


def _source_ref(value: Any) -> str:
    if not isinstance(value, str):
        return "未取得"
    try:
        parsed = urlsplit(value)
        valid = parsed.scheme == "https" and bool(parsed.hostname) and parsed.username is None and parsed.password is None and not any(ch.isspace() or ch in "<>\\" for ch in value)
    except ValueError:
        valid = False
    return f"[来源]({value.replace('(', '%28').replace(')', '%29').replace('|', '%7C')})" if valid else _safe(value)


def render_markdown(report: dict) -> str:
    company = report["company"]
    metadata = report["metadata"]
    lines = [f"# {_safe(company['name'])}（{_safe(company['code'])}）财报研究", "",
             f"报告期：{_safe(report['current_period']['end'])}；比较期：{_safe(report['comparison_period']['end'])}。",
             f"数据模式：{'真实联网' if report['source_mode'] == 'online' else '合成样例（非真实证券）'}；模型：{_safe(metadata['model'])}（{'真实调用' if metadata['model_mode'] == 'live' else '模拟输出，不能计入真实验收'}）；数据质量：{'部分数据' if report['quality'] == 'partial' else '本次分析范围内完整'}。",
             f"生成时间：{_safe(metadata['generated_at'])}。", "", report["scope_notice"], "",
             "## 数据时点与公告", ""]
    source = metadata.get("source", {})
    if not isinstance(source, dict):
        source = {}
    for label, key in (("公告披露时间", "disclosed_at"), ("公告查询时间", "queried_at"), ("财务数据取数时间", "financial_fetched_at"), ("最新确认状态", "latest_status")):
        lines.append(f"- {label}：{_safe(source.get(key) or '未提供；不能据此声明最新性')}")
    lines.extend([f"- 公告/原文：{_source_ref(source.get('announcement_url'))}", "", "## 分析摘要", ""])
    for claim in report["claims"]:
        if claim["kind"] == "observation":
            lines.append(f"- {_safe(_label(claim['subject_id']))}：{_safe(claim['value_decimal'])}（{_safe(claim['unit'])}），{DIRECTIONS[claim['direction']]}；证据：{_safe(', '.join(claim['evidence_ids']))}。")
        else:
            lines.append(f"- {claim['text']} 证据：{_safe(', '.join(claim['evidence_ids']))}。")
    lines.extend(["", "## 六项基础指标", "", "| 指标 | 比例值 | 原始输入（单位见证据） | 绝对变化（元） | 状态 | 公式 | 证据 |", "| --- | --- | --- | --- | --- | --- | --- |"])
    for key, metric in report["metrics"].items():
        inputs = "; ".join(f"{eid}={report['evidence'][eid]['value_decimal'] if report['evidence'][eid]['value_decimal'] is not None else '缺失'}" for eid in metric["evidence_ids"])
        lines.append(f"| {_safe(LABELS[key])} | {_safe(metric['value_decimal'] if metric['value_decimal'] is not None else '—')} | {_safe(inputs)} | {_safe(metric['absolute_change_decimal'] if metric['absolute_change_decimal'] is not None else '—')} | {STATES[metric['status']]} | {_safe(metric['formula'])} | {_safe(', '.join(metric['evidence_ids']))} |")
    lines.extend(["", "比例值以小数表示，0.1 对应 10%；规则按原始 Decimal 数值判定。", "", "## 财务关注信号", ""])
    for key, rule in report["rules"].items():
        lines.append(f"- {key}：{STATES[rule['state']]}；{_safe(rule['condition'])}；证据：{_safe(', '.join(rule['evidence_ids']))}。")
    lines.extend(["", "规则阈值为本项目演示规则，不是行业标准或投资评级。", "", "## Agent 补充分析", ""])
    decisions = metadata.get("tool_decisions", [])
    for decision in decisions if isinstance(decisions, list) else []:
        if isinstance(decision, dict):
            lines.append("- 工具决策记录：" + _safe(json.dumps(decision, ensure_ascii=False, separators=(",", ":"))))
    if not report["supplemental"]:
        lines.append("本次未选择补充工具；选择依据见任务中的模型决策记录。")
    for name, result in report["supplemental"].items():
        lines.extend(["", f"### {'现金流质量分析' if name == 'cashflow_analysis' else '负债结构分析'}", ""])
        for key, item in result["metrics"].items():
            lines.append(f"- {_safe(LABELS.get(key, key))}：{_safe(item['value_decimal'] if item['value_decimal'] is not None else '无法计算')}（{_safe(item['unit'])}）；{STATES[item['status']]}；证据：{_safe(', '.join(item['evidence_ids']))}。")
        for item in result["uncovered_items"]:
            lines.append(f"- 未覆盖：{LABELS[item['field_id']]}（冻结快照无该字段，未估算、未填零）。")
    lines.extend(["", "## 数据不足与适用性", ""])
    limitations = list(report["limitations"]) + [item for result in report["supplemental"].values() for item in result["limitations"]]
    if not limitations:
        lines.append("已计算指标没有字段缺失；补充工具未覆盖的项目见上文。")
    for item in limitations:
        lines.append(f"- {_safe(item['metric_id'])}：{STATES[item['status']]}；{_safe(item['reason']['code'])}：{_safe(item['reason']['message'])}。")
    lines.extend(["", "## 数值证据与来源", "", "| 证据 ID | 数值 | 币种/金额单位 | 期间/日期 | 口径 | 来源 |", "| --- | --- | --- | --- | --- | --- |"])
    for key, item in report["evidence"].items():
        period = item["period"]["end"] if item["period_basis"] == "point_in_time" else item["period"]["start"] + " 至 " + item["period"]["end"]
        lines.append(f"| {_safe(key)} | {_safe(item['value_decimal'] if item['value_decimal'] is not None else '缺失：' + item['missing_reason'])} | {_safe(item['currency'])}/{_safe(item['amount_unit'])} | {_safe(period)} | {_safe(item['period_basis'])} / {_safe(item['attribution'])} | {_source_ref(item['source_ref'])} |")
    lines.extend(["", "## 复现信息", "", f"- 快照：{_safe(report['snapshot_id'])}", f"- 输入 SHA-256：{report['input_hash']}",
                  f"- 规则版本：{_safe(report['rules_version'])}；报告版本：{report['report_version']}",
                  f"- 工作流版本：{_safe(metadata.get('workflow_version', '未提供'))}；提示词版本：{_safe(metadata.get('prompt_version', '未提供'))}", ""])
    monitor = metadata.get("monitor_context")
    if monitor is not None:
        lines[-1:] = [f"- 监测：{_safe(monitor['monitor_id'])}；数据版本：{_safe(monitor['version_id'])}",
                      f"- 生成时比较基准报告：{_safe(monitor['comparison_baseline_report_id'] or '无；本次为初始基准')}",
                      "- 上述基准为生成时记录；规则变化事件由发布时基准单独判定，不能仅据此认定事件已发布。", ""]
    return "\n".join(lines)
