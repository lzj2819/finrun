"""Diagnostic only: compare frozen candidates with frozen lexical indices."""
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
from finrun_data.sec_evidence_search import EvidenceSearch


QUERIES = {
    1: "annual total revenue net sales",
    2: "net income attributable shareholders consolidated",
    3: "cash generated operating activities net income",
    4: "revenue sales increase products services segment drivers",
    5: "gross margin operating expenses costs offset tax",
    6: "cash operations customers payments taxes cash flow",
    7: "consolidated balance sheets total assets liabilities property equipment",
    8: "revenue recognition accounting policy control performance obligations",
    9: "prior period recast reclassified restatement comparative segment information",
    10: "cash flow income taxes infrastructure margin unknown limitations",
}


def norm(text):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text)).strip().casefold()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("candidates", type=Path)
    p.add_argument("indices", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    raw = args.candidates.read_bytes()
    bundle = json.loads(raw)
    summary = json.loads((args.indices / "summary.json").read_text(encoding="utf8"))
    corpus = json.loads((ROOT / "docs/evaluation/financial-evidence-20261028/document-corpus.v1.json").read_text(encoding="utf8"))
    index_docs = {}
    for r in summary["records"]:
        path = args.indices / r["index_file"]
        if hashlib.sha256(path.read_bytes()).hexdigest() != r["index_sha256"]:
            raise ValueError("INDEX_HASH_MISMATCH")
        with gzip.open(path, "rt", encoding="utf8") as stream:
            index_docs[r["document_sha256"]] = (json.load(stream), r["index_content_sha256"])
    output = []
    for card in bundle["items"]:
        allowed = {item["raw_sha256"] for item in corpus["items"] if item["cik"] == card["cik"] and item["split"] == "development"}
        docs = [v for sha, v in index_docs.items() if sha in allowed]
        if len(docs) != 2:
            raise ValueError("DOCUMENT_SCOPE_ERROR")
        engine = EvidenceSearch([d[0] for d in docs], [d[1] for d in docs])
        query = QUERIES[int(card["question_id"][-2:])]
        candidates = engine.search_evidence(query)
        top_keys = {(x["document_sha256"], x["block_id"]) for x in candidates}
        mapping = []
        for ev in card["evidence"]:
            content = norm(ev["source_text_exact"])
            if len(content) < 25:
                mapping.append({"evidence_id": ev["evidence_id"], "status": "unresolved_short_text"})
                continue
            options = [(k, b) for k, b in engine.blocks.items() if k[0] == ev["raw_sha256"] and content in norm(b["source_text"])]
            if len(options) == 1:
                mapping.append({"evidence_id": ev["evidence_id"], "status": "mapped_unique_text", "hit_at_5": options[0][0] in top_keys,
                                "document_sha256": options[0][0][0], "block_id": options[0][0][1]})
            else:
                mapping.append({"evidence_id": ev["evidence_id"], "status": "unresolved_ambiguous" if options else "unresolved_no_text_match", "candidate_block_count": len(options)})
        output.append({"question_id": card["question_id"], "query": query, "mapping": mapping,
                       "mapped_count": sum(x["status"] == "mapped_unique_text" for x in mapping),
                       "mapped_hits_at_5": sum(x.get("hit_at_5", False) for x in mapping),
                       "unresolved_count": sum(x["status"] != "mapped_unique_text" for x in mapping),
                       "search_log": engine.coverage()["log"]})
    result = {"status": "diagnostic_not_scored", "candidate_sha256": hashlib.sha256(raw).hexdigest(),
              "human_review": "pending", "question_count": len(output),
              "note": "Exact unique text mapping only; unresolved references are not assumed hits or misses. Not Recall@5, not human gold.",
              "results": output}
    with args.output.open("x", encoding="utf8") as file:
        json.dump(result, file, ensure_ascii=False, indent=2)


if __name__ == "__main__": main()
