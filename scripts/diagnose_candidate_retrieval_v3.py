"""Frozen-candidate diagnostic using conservative DOM mapping and real reads."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python"))
sys.path.insert(0, str(ROOT / "scripts"))
from diagnose_candidate_retrieval import QUERIES
from finrun_data.candidate_locator import locate_source_block
from finrun_data.candidate_annotations import validate_candidates
from finrun_data.sec_evidence_search import EvidenceSearch, EvidenceLimitError


def complete_set_status(groups, mapped, read_keys):
    states = []
    for group in groups:
        refs = [mapped.get(ref, {"status": "unresolved_missing"}) for ref in group]
        if any(ref["status"] != "mapped_dom_and_text" for ref in refs):
            states.append("unresolved")
        else:
            states.append("all_mapped_blocks_read" if all((ref["document_sha256"], ref["block_id"]) in read_keys for ref in refs) else "incomplete")
    return states


def main():
    p = argparse.ArgumentParser()
    p.add_argument("candidates", type=Path); p.add_argument("indices", type=Path); p.add_argument("output", type=Path)
    args = p.parse_args()
    raw = args.candidates.read_bytes(); cards = json.loads(raw)["items"]
    summary = json.loads((args.indices / "summary.json").read_text(encoding="utf8"))
    corpus = json.loads((ROOT / "docs/evaluation/financial-evidence-20261028/document-corpus.v1.json").read_text(encoding="utf8"))
    import jsonschema
    schema = json.loads((ROOT / "contracts/schemas/evidence-candidate-annotations.experimental.schema.json").read_text(encoding="utf8"))
    schema_errors = list(jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker()).iter_errors(json.loads(raw)))
    expected_ids = {f"{item['cik']}-Q{number:02}" for item in corpus["items"] if item["ticker"] in ("AAPL", "MSFT") for number in range(1, 11)}
    source_errors = validate_candidates(json.loads(raw), corpus, ROOT, expected_ids)
    if schema_errors or source_errors:
        raise ValueError("CANDIDATE_SOURCE_VALIDATION_FAILED")
    frozen = {}
    for record in summary["records"]:
        path = args.indices / record["index_file"]
        if hashlib.sha256(path.read_bytes()).hexdigest() != record["index_sha256"]:
            raise ValueError("INDEX_HASH_MISMATCH")
        with gzip.open(path, "rt", encoding="utf8") as file:
            frozen[record["document_sha256"]] = (json.load(file), record["index_content_sha256"])
    results = []
    for card in cards:
        allow = {x["raw_sha256"] for x in corpus["items"] if x["cik"] == card["cik"] and x["split"] == "development"}
        docs = [value for sha, value in frozen.items() if sha in allow]
        if len(docs) != 2:
            raise ValueError("DOCUMENT_SCOPE_ERROR")
        engine = EvidenceSearch([x[0] for x in docs], [x[1] for x in docs])
        verified_ids = {e["evidence_id"] for e in card["evidence"]}
        mapped = {e["evidence_id"]: locate_source_block(e, engine.blocks, verified_ids) for e in card["evidence"]}
        query = QUERIES[int(card["question_id"][-2:])]
        candidates = engine.search_evidence(query)
        failures = []
        for candidate in candidates:
            try:
                if candidate["type"] == "table":
                    engine.get_table(candidate["document_sha256"], candidate["block_id"])
                else:
                    engine.read_context(candidate["document_sha256"], candidate["block_id"])
            except (EvidenceLimitError, ValueError) as exc:
                failures.append({"block_id": candidate["block_id"], "code": str(exc)})
        coverage = engine.coverage()
        statuses = complete_set_status(card["required_evidence_sets"], mapped, engine.read_ids)
        results.append({"question_id": card["question_id"], "query": query, "mapping": mapped,
                        "required_set_status": statuses, "read_failures": failures,
                        "table_unit_and_footnote_semantics": "unverified", "coverage": coverage})
    result = {"status": "diagnostic_not_scored", "candidate_sha256": hashlib.sha256(raw).hexdigest(),
              "human_review": "pending", "question_count": len(results), "budget_scope": "one independent search-and-read session per question",
              "note": "Mapped blocks read is not semantic completeness, human gold, formal Recall@5, or research accuracy.", "results": results}
    with args.output.open("x", encoding="utf8") as file:
        json.dump(result, file, ensure_ascii=False, indent=2)


if __name__ == "__main__": main()
