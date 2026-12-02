"""Offline diagnostic against independently frozen source snippets, not a gold set."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import re
import sys
import unicodedata

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python"))
from finrun_data.sec_evidence_search import EvidenceLimitError, EvidenceSearch


def normalize(text):
    text = re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text)).strip().casefold()
    return re.sub(r"\s*®", "®", text)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("index_directory", type=Path)
    parser.add_argument("reference", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    summary = json.loads((args.index_directory / "summary.json").read_text(encoding="utf-8"))
    records = {r["accession"]: r for r in summary["records"]}
    reference = json.loads(args.reference.read_text(encoding="utf-8"))
    results = []
    for item in reference["items"]:
        record = records[item["accession"]]
        path = args.index_directory / record["index_file"]
        if hashlib.sha256(path.read_bytes()).hexdigest() != record["index_sha256"]:
            raise ValueError("INDEX_HASH_MISMATCH")
        with gzip.open(path, "rt", encoding="utf-8") as file:
            document = json.load(file)
        if document["document_sha256"] != item["document_sha256"]:
            raise ValueError("DOCUMENT_HASH_MISMATCH")
        engine = EvidenceSearch([document], [record["index_content_sha256"]])
        candidates = engine.search_evidence(item["query"], document_sha256=item["document_sha256"])
        lookup = {b["block_id"]: b for b in document["blocks"]}
        expected = normalize(item["source_text"])
        candidate_hit = any(expected in normalize(lookup[c["block_id"]]["source_text"]) for c in candidates)
        expanded_hit = False
        failures = []
        for candidate in candidates:
            try:
                context = engine.read_context(item["document_sha256"], candidate["block_id"])
                expanded_hit |= expected in normalize(" ".join(b["source_text"] for b in context))
            except EvidenceLimitError as exc:
                failures.append(str(exc))
        results.append({"id": item["id"], "accession": item["accession"], "candidate_contains_complete_quote": candidate_hit,
                        "expanded_context_contains_complete_quote": expanded_hit, "read_failures": failures,
                        "coverage": engine.coverage()})
    output = {"reference_version": reference["version"], "human_review_status": "pending", "n": len(results),
              "candidate_complete_quote_hits": sum(r["candidate_contains_complete_quote"] for r in results),
              "expanded_complete_quote_hits": sum(r["expanded_context_contains_complete_quote"] for r in results),
              "note": "Source-snippet retrieval diagnostic only, not Recall@5 or research-quality acceptance. Whitespace before registered mark is ignored.", "results": results}
    with args.output.open("x", encoding="utf-8") as file:
        json.dump(output, file, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
