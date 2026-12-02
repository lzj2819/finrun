"""Render an auditable, non-publishable Apple evidence demonstration."""
import argparse
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json
from pathlib import Path


def money(value):
    return str((Decimal(value) / Decimal(100000000)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def pct(value):
    return str((Decimal(value) * 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("alignment", type=Path)
    parser.add_argument("references", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--reading-json", type=Path, required=True)
    args = parser.parse_args()
    raw = args.alignment.read_bytes()
    report = json.loads(raw)
    latest = report["filings"][-1]
    if latest["manifest_accession"] != "0000320193-25-000079":
        raise ValueError("UNEXPECTED_DEMO_FILING")
    source_refs = json.loads(args.references.read_text(encoding="utf-8"))
    ref = next(r for r in source_refs["items"] if r["id"] == "dev-source-02")
    tax_ref = next(r for r in source_refs["items"] if r["id"] == "dev-source-04")
    if ref["document_sha256"] != next(r["document_sha256"] for r in latest["results"] if r.get("document_sha256")):
        raise ValueError("REFERENCE_DOCUMENT_MISMATCH")
    if tax_ref["document_sha256"] != ref["document_sha256"]:
        raise ValueError("REFERENCE_DOCUMENT_MISMATCH")
    labels = {"revenue": "营业收入", "parent_net_profit": "归母净利润", "operating_cash_flow": "经营活动现金流"}
    official = "https://www.sec.gov/Archives/edgar/data/320193/000032019325000079/aapl-20250927.htm"
    reading = {"version": "evidence-demo-reading.experimental.1", "status": "not_publishable", "company": "Apple",
               "document_url": official, "document_sha256": ref["document_sha256"],
               "alignment_sha256": hashlib.sha256(raw).hexdigest(), "metrics": [],
               "disclosures": [{"reference": ref, "text_zh": "公司披露，服务净销售额增长主要来自广告、App Store和云服务销售额增长；这是服务业务的解释，不能直接当作总收入变化的完整解释。"},
                               {"reference": tax_ref, "text_zh": "公司披露，有效税率下降与State Aid事项相关所得税费用同比减少及未确认税收利益变化有关，部分被估值备抵变化和海外收益有效税率上升抵消；这只是税率解释，不能视为利润变化的完整原因。"}],
               "uncovered": ["完整章节、表外脚注与财务附注尚未全面核查", "营业收入和经营现金流变化原因尚未完整确认", "人工双审与真实模型质量评测未完成"]}
    for field, label in labels.items():
        current = next(r for r in latest["results"] if r["field"] == field and r.get("period_end") == "2025-09-27" and r["status"] == "aligned")
        previous = next(r for r in latest["results"] if r["field"] == field and r.get("period_end") == "2024-09-28" and r["status"] == "aligned")
        metric = report["metrics"][field]
        if metric["state"] != "available": raise ValueError("METRIC_UNAVAILABLE")
        direction = "增长" if Decimal(metric["value_decimal"]) >= 0 else "下降"
        reading["metrics"].append({"field": field, "label": label, "previous": previous, "current": current, "metric": metric,
                                   "direction": direction, "previous_yi": money(previous["value_decimal"]),
                                   "current_yi": money(current["value_decimal"]), "percent": pct(abs(Decimal(metric["value_decimal"])))})
    with args.reading_json.open("x", encoding="utf-8") as file:
        json.dump(reading, file, ensure_ascii=False, indent=2)
    lines = ["# Apple 2025 财报变化：离线证据演示候选", "", "**实验结果；不是模型报告或正式发布内容。人工财务复核和质量评测未完成。**", "", "数值单位为亿美元。两年度指标均来自2025年10-K比较列；这三个字段的2024年比较值、期间、单位和标签与2024年10-K匹配。"]
    for item in reading["metrics"]:
        previous, current, metric = item["previous"], item["current"], item["metric"]
        p_id, c_id = previous["inline_matches"][0]["id"], current["inline_matches"][0]["id"]
        lines.append(f"- {item['label']}：{item['previous_yi']} → {item['current_yi']}，{item['direction']}{item['percent']}%。")
        lines.append(f"  期间分别为 {previous['period_start']} 至 {previous['period_end']}、{current['period_start']} 至 {current['period_end']}；原文数值：[前期]({official}#{p_id})、[本期]({official}#{c_id})。计算版本：{metric['formula_id']}。")
    for disclosure in reading["disclosures"]:
        lines += ["", f"{disclosure['text_zh']}[查看SEC原文]({official})，DOM：`{disclosure['reference']['lxml_xpath']}`。"]
    lines += [
              "", "归母净利润上升而经营现金流下降；目前不从这两个数字推断原因。`net_profit` 所用 ProfitLoss 字段在本次来源中缺失，保持未知，不与归母净利润混用。", "",
              f"原文：SEC Apple 2025 10-K；事实对齐与公式见同目录 `{args.alignment.name}`。该演示引用的结构化对齐及来源片段均仍待人工复核。",
              "", "尚未完成：完整章节、表外脚注与财务附注覆盖；收入和经营现金流变化原因核查；人工双审与真实模型质量评测。",
              "", f"对齐文件 SHA-256：`{hashlib.sha256(raw).hexdigest()}`；原文 SHA-256：`{ref['document_sha256']}`。", ""]
    with args.output.open("x", encoding="utf-8", newline="\n") as file:
        file.write("\n".join(lines))


if __name__ == "__main__": main()
