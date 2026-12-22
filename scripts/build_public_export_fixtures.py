"""Rebuild the small Python/Go compatibility vectors from synthetic constants only.

No archived reports, model clients, local settings or financial data are inputs.
These projections exercise the export protocol, not full financial reports.
"""
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python"))

from finrun_agent.research_validation import document_hash
from finrun_agent.research_v28.markdown import reading_markdown

OUTPUT = ROOT / "internal/runtimeapp/testdata/public-exports.json"
MARKETS = {
    "CN": ("000000", "示例甲 & 乙", "CNY"),
    "HK": ("00000", "測試企業 <甲>", "HKD"),
    "US": ("SYNTH", "Synthetic Co.", "USD"),
}
PERIOD = "2024-06-30"


def canary(market):
    code, name, currency = MARKETS[market]
    document = {
        "identity": {"market": market, "code": code, "company": name},
        "provenance": {"source_mode": "sample"},
        "snapshot": {"period": PERIOD, "currency": currency, "value_decimal": "123.40"},
        "documents": [{"page": 2, "text": "测试\n第二行", "verified": False, "link": None}],
    }
    return {"document": document, "digest": document_hash(document)}


def export(market, version):
    code, name, currency = MARKETS[market]
    source = canary(market)
    observed = "2024-08-01T00:00:00Z"
    text = f"合成示例金额 123.40 {currency}"
    analyst = {"statements": [{"statement_id": "s1", "text": text}]}
    report = {
        "schema_version": "history-report.2.8", "formal_report": False, "status": "validated_candidate",
        "source_mode": "sample", "metadata": {"model_mode": "mock"}, "input_hash": source["digest"],
        "company": {"market": market, "name": name, "code": code}, "observed_at": observed,
        "quality": "controlled", "research": {"analyst": analyst}, "periods": [], "rules": [],
    }
    svg = '<svg xmlns="http://www.w3.org/2000/svg"><text x="0" y="15">' + currency + ' 123.40</text></svg>'
    checksum = sha256(svg.encode()).hexdigest()
    key = "chart_" + checksum[:16]
    chart = {"chart_id": key, "label": "合成金额", "note": "仅供导出测试。", "rows": [],
             "asset_name": f"charts/{key}.svg", "svg": svg, "svg_sha256": checksum,
             "omitted_periods": [], "unknown_periods": []}
    reading = {
        "schema_version": f"research-reading.{version}.0", "policy_version": f"reading-policy.{version}.0",
        "latest_period_end": PERIOD, "snapshot_hash": report["input_hash"], "scope_note": "合成测试。",
        "source_report_hash": document_hash(report), "findings_hash": document_hash(analyst),
        "blocks": [{"block_id": "b1", "text": text, "topic": "profitability_growth",
                    "source_statement_ids": ["s1"], "question_ids": []}],
        "highlights": ["b1"], "charts": [chart], "key_metrics": [], "rule_flags": [],
        "coverage_map": {"s1": "b1"}, "evidence_index": {}, "question_results": [],
        "limitations": [], "verification_groups": [],
    }
    if version == 3:
        chart.update(mobile_asset_name=f"charts/{key}-mobile.svg", mobile_svg=svg, mobile_svg_sha256=checksum)
        reading["reader"] = {
            "title": name, "period": PERIOD, "observed_at": observed, "charts": [chart],
            "summary": [{"text": text, "evidence_anchors": []}],
            "sections": [{"title": "测试图表", "claims": [], "chart_ids": [key]}],
            "notes": "合成数据。", "historical": [], "verification": [], "questions": [],
            "evidence": [], "report_info": "仅供导出测试。",
        }
    reading["content_hash"] = document_hash(reading)
    report["reading"] = reading
    return {"report": report, "markdown": reading_markdown(report, reading)}


def fixture_bytes():
    vectors = {
        "canary": {m: canary(m) for m in MARKETS},
        "reader1": {m: export(m, 1) for m in MARKETS},
        "reader3": export("CN", 3),
    }
    return (json.dumps(vectors, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()


if __name__ == "__main__":
    OUTPUT.parent.mkdir(exist_ok=True)
    OUTPUT.write_bytes(fixture_bytes())
