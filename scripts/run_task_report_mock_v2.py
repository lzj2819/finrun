"""One-company supervised offline task candidate; fixture model only."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python"))
from finrun_agent.evidence_research_experimental import ExperimentalRun, Ledger, digest
from finrun_data.cross_document_evidence import EvidenceSession
from finrun_data.task_evidence_v2 import TaskEvidence, VERSION


def sha(raw): return hashlib.sha256(raw).hexdigest()


def write_new(path, value):
    with path.open("x", encoding="utf8") as file:
        json.dump(value, file, ensure_ascii=False, indent=2)


def facts_from_alignment(alignment, documents):
    latest = alignment["filings"][-1]
    periods = sorted(d["report_period"] for d in documents)
    facts, calculations = {}, {}
    for field in ("revenue", "parent_net_profit", "operating_cash_flow"):
        for period in periods:
            rows = [r for r in latest["results"] if r["field"] == field and r.get("period_end") == period and r["status"] == "aligned"]
            if len(rows) != 1:
                continue
            row = rows[0]
            key = field + "_" + period.replace("-", "")
            facts[key] = {"field": field, "value": row["value_decimal"], "unit": row["unit"],
                          "periods": [period], "period_start": row["period_start"], "period_end": period,
                          "alignment": "aligned", "validated": True, "document_sha256": row["document_sha256"],
                          "inline_matches": row["inline_matches"], "source_row_sha256": row["source_row_sha256"],
                          "provenance": "experimental_program_alignment_not_go_verified"}
        metric = alignment["metrics"][field]
        if metric["state"] == "available":
            calculations[field + "_yoy"] = {"field": field, "value_decimal": metric["value_decimal"], "periods": periods,
                                           "formula_id": metric["formula_id"], "validated": True, "dependencies": metric["dependencies"]}
    return facts, calculations


def claim(cid, text, kind, question, periods, facts=(), calculations=(), evidence=(), limitations=(), scope="filing"):
    return {"claim_id": cid, "text_zh": text, "type": kind, "fact_refs": list(facts), "calculation_refs": list(calculations),
            "evidence_refs": list(evidence), "question_refs": [question], "periods": periods, "limitations": list(limitations),
            "conflicts": [], "scope": scope}


def fixture_claims(facts, calculations, catalog, documents, extra):
    periods = sorted(d["report_period"] for d in documents)
    current_sha = max(documents, key=lambda d: d["report_period"])["raw_sha256"]
    claims = []
    for field, label in (("revenue", "营业收入"), ("parent_net_profit", "归母净利润"), ("operating_cash_flow", "经营活动现金流")):
        refs = [field + "_" + p.replace("-", "") for p in periods]; calc = field + "_yoy"
        if all(ref in facts for ref in refs) and calc in calculations:
            claims.append(claim("numeric_" + field, label + "由{{fact:" + refs[0] + "}}变为{{fact:" + refs[1] + "}}，同比{{calculation:" + calc + "}}。",
                                "numeric_fact", "base_" + field, periods, refs, [calc]))
        else:
            claims.append(claim("missing_" + field, label + "的可比变化尚不能确认。", "unverified", "base_" + field,
                                periods, limitations=["可比数值或计算未完成对齐"], scope="unknown"))
    # Text selection is only over blocks actually read in this task. These are
    # narrow fixture interpretations, not model semantics or causal guarantees.
    used = set()
    seen_partial = set()
    for key, item in catalog.items():
        if item["document_sha256"] != current_sha:
            continue
        text = item["block"]["source_text"].lower()
        if "revenue" not in used and "revenue increased" in text and "growth across each of our segments" in text:
            claims.append(claim("disclosure_revenue", "公司披露收入增长涉及各业务分部，并列举云服务、游戏及搜索广告等驱动。", "company_explanation",
                                "base_revenue", [periods[-1]], evidence=[key], limitations=["属于公司披露转述，未覆盖全部可能因素"]))
            used.add("revenue")
        elif "revenue" not in used and "services net sales increased" in text and "advertising" in text and "cloud services" in text:
            claims.append(claim("disclosure_revenue", "公司披露服务销售增长主要来自广告、应用商店及云服务；该解释仅适用于服务业务。", "company_explanation",
                                "base_revenue", [periods[-1]], evidence=[key], limitations=["不能将服务业务解释当作总收入变化的完整解释"]))
            used.add("revenue")
        if "server_revenue" not in seen_partial and "server products and cloud services revenue increased" in text and "azure" in text:
            claims.append(claim("disclosure_server_revenue", "公司披露服务器产品和云服务收入增长由Azure及其他云服务带动；该解释只覆盖相关业务。", "company_explanation",
                                "base_revenue", [periods[-1]], evidence=[key], limitations=["不能代表全部公司收入变化的解释"]))
            seen_partial.add("server_revenue")
        if "product_margin" not in seen_partial and "products gross margin increased" in text and "favorable costs" in text and "tariff costs" in text:
            claims.append(claim("disclosure_product_margin", "公司披露产品毛利额增长主要与成本有利变化和产品组合有关，关税成本部分抵消。", "company_explanation",
                                "base_parent_net_profit", [periods[-1]], evidence=[key], limitations=["产品毛利不等于归母净利润，不能作为其完整原因"]))
            seen_partial.add("product_margin")
        if "cash" not in used and "cash from operations increased" in text and "customers" in text and "offset in part" in text:
            claims.append(claim("disclosure_cash", "公司披露经营现金流增长主要来自客户收款增加，供应商及员工付款和所得税支付增加部分抵消。", "company_explanation",
                                "base_operating_cash_flow", [periods[-1]], evidence=[key], limitations=["适用公司披露范围"]))
            used.add("cash")
    for field in ("revenue", "parent_net_profit", "operating_cash_flow"):
        if (field == "revenue" and "revenue" in used) or (field == "operating_cash_flow" and "cash" in used):
            continue
        claims.append(claim("gap_" + field, "该项变化的公司解释尚未在已读证据中充分确认。", "unverified", "base_" + field,
                            periods, limitations=["未覆盖全部相关章节和附注"], scope="unknown"))
    for question in extra:
        claims.append(claim("gap_" + question["question_id"], "补充问题尚缺少充分依据。", "unverified", question["question_id"],
                            question["periods"], limitations=["需要进一步取证"], scope="unknown"))
    return claims


def worker(ticker, output, extra_path=None):
    milestone = json.loads((ROOT / "docs/evidence/financial-evidence-milestone-20261028.json").read_text(encoding="utf8"))
    def verified_raw(path):
        relative = path.relative_to(ROOT).as_posix()
        def walk(value):
            if isinstance(value, dict):
                if value.get("path", "").replace("\\", "/") == relative and "sha256" in value:
                    yield value
                for child in value.values(): yield from walk(child)
            elif isinstance(value, list):
                for child in value: yield from walk(child)
        matched = list(walk(milestone)); raw = path.read_bytes()
        if len(matched) != 1 or sha(raw) != matched[0]["sha256"] or len(raw) != matched[0]["bytes"]:
            raise ValueError("MILESTONE_INPUT_INTEGRITY")
        return raw
    corpus = json.loads(verified_raw(ROOT / "docs/evaluation/financial-evidence-20261028/document-corpus.v1.json"))
    documents = sorted([x for x in corpus["items"] if x["ticker"] == ticker and x["split"] == "development"], key=lambda x: x["report_period"])
    if len(documents) != 2 or ticker not in ("AAPL", "MSFT"):
        raise ValueError("UNSUPPORTED_DEVELOPMENT_COMPANY")
    summary = json.loads((ROOT / "artifacts/validation/financial-evidence-parser-20261028-r5/summary.json").read_text(encoding="utf8"))
    records = {x["document_sha256"]: x for x in summary["records"]}
    indices, expected = [], []
    for doc in documents:
        rec = records[doc["raw_sha256"]]
        path = ROOT / "artifacts/validation/financial-evidence-parser-20261028-r5" / rec["index_file"]
        if sha(path.read_bytes()) != rec["index_sha256"]:
            raise ValueError("INDEX_HASH_MISMATCH")
        with gzip.open(path, "rt", encoding="utf8") as file: indices.append(json.load(file))
        expected.append(rec["index_content_sha256"])
    alignment_path = ROOT / ("artifacts/validation/financial-evidence-parser-20261028-r5/" + ticker.lower() + "-alignment-v3.json")
    alignment_raw = verified_raw(alignment_path); alignment = json.loads(alignment_raw)
    if [f["manifest_accession"] for f in alignment["filings"]] != [d["accession"] for d in documents]:
        raise ValueError("ALIGNMENT_DOCUMENT_MISMATCH")
    facts, calculations = facts_from_alignment(alignment, documents)
    ledger = Ledger()
    session = EvidenceSession(indices, expected, documents, ledger)
    task = TaskEvidence(session)
    # Three task-level topics for both filing versions; no test question IDs.
    topics = ("revenue sales growth products services", "gross margin costs income tax", "cash operations customers payments")
    plan = [{"query": topic, "document_sha256": d["raw_sha256"], "section": "Item 7"} for topic in topics for d in reversed(documents)]
    failures = task.execute_plan(plan)
    catalog = task.catalog()
    frozen = {"documents": [d["raw_sha256"] for d in documents], "document_periods": session.document_periods,
              "parser_version": indices[0]["parser_version"], "index_version": VERSION, "index_hashes": expected,
              "fact_snapshot_hash": digest(facts), "prompt_version": "task-fixture.experimental.2",
              "schema_version": "evidence-research.experimental.2", "model_version": "agent-authored-fixture.1"}
    extra = json.loads(extra_path.read_text(encoding="utf8")) if extra_path else []
    run = ExperimentalRun(frozen, facts, calculations, catalog, lambda text: len(text.split()), "mock")
    run.ledger = ledger
    calls = []
    proposed = fixture_claims(facts, calculations, catalog, documents, extra)
    def model(role, request):
        reply = {"questions": extra} if role == "planner" else {"action": "submit", "claims": proposed} if role == "analyst" else {"decision": "pass", "claim_ids": [c["claim_id"] for c in proposed]}
        calls.append({"role": role, "request": request, "request_sha256": digest(request), "reply": reply, "reply_sha256": digest(reply),
                      "token_count": None, "counter_kind": "mock_not_live"})
        return reply
    run.step(model, None)
    # The only available catalog entries are from completed controlled reads.
    run.state["available_evidence"] = sorted(catalog)
    run.step(model, None)
    run.step(model, None)
    if not run.verify_review():
        raise ValueError("EXPERIMENTAL_REVIEW_BINDING_FAILED")
    bundle = {"company": {"ticker": ticker, "cik": documents[0]["cik"], "name": "Apple" if ticker == "AAPL" else "Microsoft"},
              "documents": documents, "frozen": frozen, "facts": facts, "calculations": calculations, "evidence": catalog,
              "checkpoint": run.snapshot(), "provenance": {"model_mode": "mock", "text_origin": "agent_authored_fixture",
              "model_calls": 0, "fixture_sends": ledger.sends, "alignment_sha256": sha(alignment_raw),
              "semantic_review": "mock_not_independent_truth", "token_count": None},
              "coverage": {"task": task.summary(), "plan_failures": failures, "whole_filing_reviewed": False,
                           "uncovered": ["未读取章节与表外脚注", "公司解释可能不完整", "模型质量与真实token容量未验证"]},
              "model_trace": calls}
    write_new(output / "run-bundle.json", bundle)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("ticker", choices=("AAPL", "MSFT")); parser.add_argument("output", type=Path)
    parser.add_argument("--extra-questions", type=Path); parser.add_argument("--timeout", type=float, default=600)
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        worker(args.ticker, args.output, args.extra_questions)
        return 0
    if not 0 < args.timeout <= 600:
        raise ValueError("INVALID_TIMEOUT")
    args.output.mkdir(parents=True, exist_ok=False)
    write_new(args.output / "attempt-start.json", {"ticker": args.ticker, "status": "started", "network": False, "model_mode": "mock", "timeout_seconds": args.timeout})
    command = [sys.executable, str(Path(__file__).resolve()), args.ticker, str(args.output), "--worker"]
    if args.extra_questions: command.extend(["--extra-questions", str(args.extra_questions)])
    start = time.monotonic()
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        stdout, stderr = process.communicate(timeout=args.timeout)
    except subprocess.TimeoutExpired:
        process.kill(); process.communicate()
        write_new(args.output / "attempt-result.json", {"status": "timeout", "elapsed_wall_seconds": time.monotonic()-start,
                                                         "process_exit_code": process.returncode, "automatic_retry": False,
                                                         "pending_operation": "unknown", "ledger_status": "unknown_after_kill"})
        return 1
    status = "pass" if process.returncode == 0 and (args.output / "run-bundle.json").exists() else "failed"
    write_new(args.output / "attempt-result.json", {"status": status, "elapsed_wall_seconds": time.monotonic()-start,
              "process_exit_code": process.returncode, "stdout": stdout.decode("utf8", errors="replace")[-4000:],
              "stderr": stderr.decode("utf8", errors="replace")[-4000:], "automatic_retry": False})
    return 0 if status == "pass" else 1


if __name__ == "__main__": raise SystemExit(main())
