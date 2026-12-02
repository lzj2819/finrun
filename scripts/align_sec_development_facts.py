"""Offline alignment of acquired HTML with existing SDK companyfacts evidence."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python"))
from finrun_data.sec_fact_alignment import align_filing
from finrun_tools.history_metrics import Engine


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("sdk_result", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    sdk = json.loads(args.sdk_result.read_text(encoding="utf-8"))
    records = [r for r in sdk["data"]["records"] if r["kind"] == "companyfacts"]
    if len(records) != 1:
        raise ValueError("COMPANYFACTS_RECORD_COUNT")
    record = records[0]
    raw_facts = base64.b64decode(record["body_base64"], validate=True)
    if len(raw_facts) != record["bytes"] or hashlib.sha256(raw_facts).hexdigest() != record["sha256"]:
        raise ValueError("SDK_RECORD_INTEGRITY")
    corpus_raw = (ROOT / "docs/evaluation/financial-evidence-20261028/document-corpus.v1.json").read_bytes()
    corpus = json.loads(corpus_raw)
    approved = {item["accession"]: item for item in corpus["items"] if item["split"] == "development"}
    manifests = []
    for path in sorted(args.source.glob("*.html")):
        manifest_raw = path.with_suffix(".json").read_bytes()
        manifest = json.loads(manifest_raw)
        item = approved.get(manifest["accession"])
        if not item or hashlib.sha256(manifest_raw).hexdigest() != item["manifest_sha256"] or manifest["raw_sha256"] != item["raw_sha256"]:
            raise ValueError("CORPUS_BINDING_MISMATCH")
        doc_raw = path.read_bytes()
        if len(doc_raw) != manifest["bytes"]:
            raise ValueError("DOCUMENT_SIZE_MISMATCH")
        manifests.append((manifest, doc_raw, item))
    if len(manifests) != 2:
        raise ValueError("TWO_FILINGS_REQUIRED")
    manifests.sort(key=lambda x: x[0]["report_period"])
    aligned = [align_filing(m, raw, raw_facts, record["sha256"]) for m, raw, _ in manifests]
    latest = aligned[-1]["results"]
    periods = []
    for position, (manifest, _, item) in enumerate(manifests):
        fiscal_year = item["fiscal_year"]
        end = manifest["report_period"]
        fields, plans = {}, {}
        for name in ("revenue", "parent_net_profit", "operating_cash_flow"):
            candidates = [r for r in latest if r["field"] == name and r.get("period_end") == end and r["status"] == "aligned"]
            previous = [r for r in aligned[0]["results"] if r["field"] == name and r.get("period_end") == end and r["status"] == "aligned"]
            value = candidates[0] if len(candidates) == 1 else None
            comparison_keys = ("tag", "period_start", "period_end", "unit", "value_decimal")
            if position == 0 and (len(previous) != 1 or value is None or any(previous[0].get(k) != value.get(k) for k in comparison_keys)):
                value = None
            fields[name] = {"value_decimal": value["value_decimal"] if value else None, "currency": "USD", "amount_unit": "unit",
                            "period_start": value["period_start"] if value else None, "missing_reason": None if value else "alignment_or_restatement_unresolved"}
            plans[name] = {"state": "verified" if value else "unknown", "reason": None if value else "alignment_or_restatement_unresolved",
                           "evidence_id": "alignment:" + hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest(),
                           "scope": "consolidated", "standard": "US-GAAP", "calendar": "issuer_fiscal_calendar",
                           "definition": value["tag"] if value else name, "basis": "year_to_date", "fiscal_year": fiscal_year, "stage": "FY"}
        periods.append({"period_end": end, "fields": fields, "plans": plans})
    engine = Engine({"schema_version": "history-analysis.1.0", "plan_version": "source-fiscal-plan.1", "periods": periods, "display_periods": [p["period_end"] for p in periods]})
    metrics = {field: engine.yoy(periods[-1]["period_end"], field) for field in ("revenue", "parent_net_profit", "operating_cash_flow")}
    output = {"status": "experimental", "source_facts_sha256": record["sha256"], "source_facts_bytes": record["bytes"],
              "source_sdk_record_id": record["id"], "corpus_sha256": hashlib.sha256(corpus_raw).hexdigest(), "filings": aligned,
              "calculation_source": "finrun_tools.history_metrics.Engine", "metrics": metrics,
              "note": "No new formulas; net_profit remains unknown if ProfitLoss absent. Not a model report or production output."}
    with args.output.open("x", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)


if __name__ == "__main__": main()
