"""Freeze a question-only strategy, collect once, then compare agent references."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python"))
from finrun_agent.evidence_research_experimental import Ledger
from finrun_data.cross_document_evidence import EvidenceSession, investigate, read_full_sections, QUERIES, VERSION
from finrun_data.candidate_annotations import validate_candidates
from finrun_data.candidate_locator import locate_source_block


def sha(raw): return hashlib.sha256(raw).hexdigest()


def write_new(path, obj):
    with path.open("x", encoding="utf8") as file:
        json.dump(obj, file, ensure_ascii=False, indent=2)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("output", type=Path)
    args = p.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    corpus_path = ROOT / "docs/evaluation/financial-evidence-20261028/document-corpus.v1.json"
    questions_path = ROOT / "docs/evaluation/financial-evidence-20261028/questions.source-acquired.2.json"
    index_dir = ROOT / "artifacts/validation/financial-evidence-parser-20261028-r5"
    corpus_raw, questions_raw = corpus_path.read_bytes(), questions_path.read_bytes()
    corpus, questions = json.loads(corpus_raw), json.loads(questions_raw)["items"]
    records = [r for r in corpus["items"] if r["ticker"] in ("AAPL", "MSFT") and r["split"] == "development"]
    allowed = {r["cik"] for r in records}
    selected = [{"question_id": q["id"], "question_zh": q["question"], "periods": q["report_periods"]} for q in questions if q["cik"] in allowed]
    if len(records) != 4 or len(selected) != 20:
        raise ValueError("DEVELOPMENT_SCOPE_MISMATCH")
    source = (ROOT / "python/finrun_data/cross_document_evidence.py").read_bytes()
    search_source = (ROOT / "python/finrun_data/sec_evidence_search.py").read_bytes()
    write_new(args.output / "strategy-freeze.json", {"version": VERSION, "strategy_sha256": sha(source), "search_sha256": sha(search_source),
              "runner_sha256": sha(Path(__file__).read_bytes()), "corpus_sha256": sha(corpus_raw), "questions_sha256": sha(questions_raw),
              "queries": QUERIES, "scope": "AAPL/MSFT development; question-only; no candidate references", "budget": {"search": 8, "read": 12, "tools": 32, "sends": 6, "active_seconds": 600}})
    index_summary = json.loads((index_dir / "summary.json").read_text(encoding="utf8"))
    loaded = {}
    for r in index_summary["records"]:
        path = index_dir / r["index_file"]
        if sha(path.read_bytes()) != r["index_sha256"]:
            raise ValueError("INDEX_HASH_MISMATCH")
        with gzip.open(path, "rt", encoding="utf8") as file:
            loaded[r["document_sha256"]] = (json.load(file), r["index_content_sha256"])

    def session_for(cik):
        relevant = [r for r in records if r["cik"] == cik]
        docs = [loaded[r["raw_sha256"]] for r in relevant]
        return EvidenceSession([x[0] for x in docs], [x[1] for x in docs], relevant, Ledger())

    started = time.monotonic()
    isolated, baseline = [], []
    for q in selected:
        isolated.append(investigate(q, session_for(q["question_id"][:10])))
        baseline.append({"question_id": q["question_id"], "result": read_full_sections(q, session_for(q["question_id"][:10]))})
    multi = []
    for cik in sorted(allowed):
        session = session_for(cik)
        attempted = []
        for q in [q for q in selected if q["question_id"].startswith(cik)]:
            result = investigate(q, session)
            attempted.append(result)
            if result["stopped_budget_exhausted"]:
                break
        multi.append({"cik": cik, "attempted": attempted, "ledger": session.ledger.snapshot(),
                      "searches": session.engine.searches, "reads": session.engine.reads,
                      "unattempted_question_ids": [q["question_id"] for q in selected if q["question_id"].startswith(cik)][len(attempted):]})
    frozen_retrieval = {"status": "retrieval_frozen", "isolated_question_runs": isolated, "same_company_shared_budget": multi,
                        "baseline_full_sections": baseline, "elapsed_wall_seconds": time.monotonic() - started,
                        "model_calls": 0, "network_calls": 0, "token_count": None,
                        "note": "One isolated budget per question is diagnostic only; whole-company shared budget separately recorded. No hard supervisor used."}
    retrieval_path = args.output / "retrieval-frozen.json"
    write_new(retrieval_path, frozen_retrieval)

    # Agent references are opened only after all retrieval and baseline results
    # have been frozen; no answer, evidence ID or path is passed to the strategy.
    reference_path = ROOT / "artifacts/validation/financial-evidence-candidates-20261028-r7/candidates.json"
    reference_raw = reference_path.read_bytes(); reference = json.loads(reference_raw)
    errors = validate_candidates(reference, corpus, ROOT, [q["question_id"] for q in selected])
    if errors:
        raise ValueError("AGENT_REFERENCE_INVALID")
    by_id = {r["question_id"]: r for r in isolated}
    comparisons = []
    for card in reference["items"]:
        result = by_id[card["question_id"]]
        relevant = [r for r in records if r["cik"] == card["cik"]]
        docs = [loaded[r["raw_sha256"]] for r in relevant]
        engine = EvidenceSession([x[0] for x in docs], [x[1] for x in docs], relevant, Ledger()).engine
        verified = {e["evidence_id"] for e in card["evidence"]}
        mapped = {e["evidence_id"]: locate_source_block(e, engine.blocks, verified) for e in card["evidence"]}
        read = {(x["document_sha256"], x["block_id"]) for x in result["read_block_refs"]}
        states = []
        for group in card["required_evidence_sets"]:
            refs = [mapped.get(ref, {"status": "unresolved"}) for ref in group]
            if any(ref["status"] != "mapped_dom_and_text" for ref in refs): states.append("unresolved")
            else: states.append("all_mapped_blocks_read" if all((ref["document_sha256"], ref["block_id"]) in read for ref in refs) else "incomplete")
        comparisons.append({"question_id": card["question_id"], "required_set_status": states,
                            "mapped": sum(x["status"] == "mapped_dom_and_text" for x in mapped.values()), "reference_count": len(mapped)})
    write_new(args.output / "agent-reference-comparison.json", {"status": "automated_diagnostic_not_gold", "candidate_sha256": sha(reference_raw),
              "retrieval_sha256": sha(retrieval_path.read_bytes()), "comparisons": comparisons,
              "note": "Agent source references are mechanical targets, not human gold; read blocks do not prove semantic support or table completeness."})


if __name__ == "__main__": main()
