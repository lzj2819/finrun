"""Independent log/source/budget replay of frozen offline retrieval results."""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python"))
from finrun_data.candidate_locator import locate_source_block


def load(path):
    return json.loads(path.read_text(encoding="utf8"))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_keys(coverage):
    return {(entry["document_sha256"], block) for entry in coverage["log"]
            if entry.get("status") == "read" for block in entry["block_ids"]}


def check_budget(coverage, ledger):
    assert coverage["searches"] <= 8 and coverage["reads"] <= 12
    assert coverage["tool_calls"] == coverage["searches"] + coverage["reads"] <= 32
    assert ledger["tools"] == coverage["tool_calls"]
    assert ledger["sends"] == 0 and 0 <= ledger["active_seconds"] <= 600


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    freeze = load(args.directory / "strategy-freeze.json")
    for name, path in (
        ("strategy_sha256", "python/finrun_data/cross_document_evidence.py"),
        ("search_sha256", "python/finrun_data/sec_evidence_search.py"),
        ("runner_sha256", "scripts/run_cross_document_diagnostic.py"),
        ("corpus_sha256", "docs/evaluation/financial-evidence-20261028/document-corpus.v1.json"),
        ("questions_sha256", "docs/evaluation/financial-evidence-20261028/questions.source-acquired.2.json"),
    ):
        assert sha(ROOT / path) == freeze[name], name
    retrieval_path = args.directory / "retrieval-frozen.json"
    retrieval = load(retrieval_path)
    comparison = load(args.directory / "agent-reference-comparison.json")
    assert comparison["retrieval_sha256"] == sha(retrieval_path)
    reference_path = ROOT / "artifacts/validation/financial-evidence-candidates-20261028-r7/candidates.json"
    assert sha(reference_path) == comparison["candidate_sha256"]
    references = load(reference_path)["items"]
    index_dir = ROOT / "artifacts/validation/financial-evidence-parser-20261028-r5"
    blocks = {}
    for record in load(index_dir / "summary.json")["records"]:
        path = index_dir / record["index_file"]
        assert sha(path) == record["index_sha256"]
        with gzip.open(path, "rt", encoding="utf8") as stream:
            index = json.load(stream)
        for block in index["blocks"]:
            blocks[(index["document_sha256"], block["block_id"])] = block
    expected = {card["question_id"] for card in references}
    isolated = retrieval["isolated_question_runs"]
    baselines = {row["question_id"]: row["result"] for row in retrieval["baseline_full_sections"]}
    assert len(isolated) == 20 and {row["question_id"] for row in isolated} == expected == set(baselines)
    counts = {"B": 0, "C": 0}
    rows = []
    for row in isolated:
        check_budget(row["coverage"], row["ledger"])
        keys = {(block["document_sha256"], block["block_id"]) for block in row["read_blocks"]}
        assert keys == read_keys(row["coverage"])
        assert keys == {(ref["document_sha256"], ref["block_id"]) for ref in row["read_block_refs"]}
        for block in row["read_blocks"]:
            assert block == blocks[(block["document_sha256"], block["block_id"])]
        assert row["token_count"] is None
        baseline = baselines[row["question_id"]]
        check_budget(baseline["coverage"], baseline["ledger"])
        card = next(card for card in references if card["question_id"] == row["question_id"])
        verified_ids = {item["evidence_id"] for item in card["evidence"]}
        mapped = {item["evidence_id"]: locate_source_block(item, blocks, verified_ids) for item in card["evidence"]}
        assert all(item["status"] == "mapped_dom_and_text" for item in mapped.values())
        result = {"question_id": row["question_id"]}
        for scheme, read in (("B", read_keys(baseline["coverage"])), ("C", keys)):
            complete = any(all((mapped[ref]["document_sha256"], mapped[ref]["block_id"]) in read for ref in group)
                           for group in card["required_evidence_sets"])
            result[scheme + "_mapped_reference_set_read"] = complete
            counts[scheme] += int(complete)
        rows.append(result)
    shared = []
    for run in retrieval["same_company_shared_budget"]:
        prior = 0
        for attempt in run["attempted"]:
            check_budget(attempt["coverage"], attempt["ledger"])
            assert attempt["ledger"]["tools"] >= prior
            prior = attempt["ledger"]["tools"]
        ids = [item["question_id"] for item in run["attempted"]] + run["unattempted_question_ids"]
        assert len(ids) == len(set(ids)) == 10
        assert set(ids) == {qid for qid in expected if qid.startswith(run["cik"])}
        assert run["attempted"][-1]["stopped_budget_exhausted"]
        shared.append({"cik": run["cik"], "attempted": len(run["attempted"]),
                       "unattempted": len(run["unattempted_question_ids"]), "searches": run["searches"],
                       "reads": run["reads"], "ledger": run["ledger"]})
    output = {"passed": True, "kind": "independent_source_log_and_budget_audit", "questions": 20,
              "reference_origin": "agent_candidate", "human_evaluation_required": False,
              "mechanical_reference_sets_read": counts, "results": rows, "whole_company_budget": shared,
              "semantic_accuracy": None, "model_calls": 0, "network_calls": 0,
              "note": "Source/log integrity and mechanical coverage only; B/C here are evidence supply experiments without models."}
    with args.output.open("x", encoding="utf8") as stream:
        json.dump(output, stream, ensure_ascii=False, indent=2)
    print(json.dumps({key: output[key] for key in ("passed", "questions", "mechanical_reference_sets_read")}))


if __name__ == "__main__":
    main()
