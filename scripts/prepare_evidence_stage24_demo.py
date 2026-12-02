"""Prepare two frozen real-source inputs with explicitly scripted model replies."""
import argparse
import gzip
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/"python"), str(ROOT/"scripts")]
from finrun_agent.evidence_research_experimental import canonical, digest
from finrun_data.evidence_comparability_v4 import compare_filings
from run_task_report_mock_v2 import facts_from_alignment


def main():
    from finrun_data.sec_evidence_v4 import parse_document
    parser = argparse.ArgumentParser(); parser.add_argument("output", type=Path); parser.add_argument("--indices", type=Path); args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    corpus = json.loads((ROOT/"docs/evaluation/financial-evidence-20261028/document-corpus.v1.json").read_text(encoding="utf8"))
    prebuilt = {row["accession"]: row for row in json.loads((args.indices/"summary.json").read_text(encoding="utf8"))["records"]} if args.indices else {}
    for ticker in ("AAPL", "MSFT"):
        directory = args.output/ticker; directory.mkdir()
        documents = sorted([row for row in corpus["items"] if row["ticker"] == ticker], key=lambda row: row["report_period"])
        index_refs = []
        for document in documents:
            if args.indices:
                record = prebuilt[document["accession"]]
                with gzip.open(args.indices/record["index_file"], "rt", encoding="utf8") as stream: index = json.load(stream)
                if digest(index) != record["index_content_sha256"] or index["document_sha256"] != document["raw_sha256"]:
                    raise ValueError("PREBUILT_INDEX_MISMATCH")
            else:
                index = parse_document((ROOT/document["raw_path"]).read_bytes(), document["raw_sha256"])
            path = directory/(document["accession"]+".json.gz")
            with gzip.open(path, "wb") as stream: stream.write(canonical(index))
            index_refs.append({"path": str(path.resolve()), "content_sha256": digest(index)})
        alignment = json.loads((ROOT/f"artifacts/validation/financial-evidence-parser-20261028-r5/{ticker.lower()}-alignment-v3.json").read_text(encoding="utf8"))
        facts, calculations = facts_from_alignment(alignment, documents)
        current, previous = documents[-1]["raw_sha256"], documents[0]["raw_sha256"]
        def search(doc, query, section, count):
            return {"operation": "search", "document_sha256": doc, "query": query, "section": section, "read_top": count}
        plan = [search(current, query, "Item 7", 2) for query in (
            "revenue net sales growth", "gross margin costs income tax", "cash operations customers payments")]
        plan.append(search(previous, "comparative reclassified recast", "Item 8", 1))
        replies = [{"role": "planner", "reply": {"questions": [], "operations": plan}},
                   {"role": "analyst", "reply": {"action": "request_evidence", "operations": [search(current, "net sales products services change", "Item 7", 2)]}},
                   {"role": "analyst", "derive_from_read_payload": True},
                   {"role": "reviewer", "review_current_claims": True}]
        spec = {"company": {"ticker": ticker, "cik": documents[0]["cik"], "name": "Apple" if ticker == "AAPL" else "Microsoft"},
                "documents": documents, "indices": index_refs, "facts": facts, "calculations": calculations,
                "comparability": compare_filings(alignment, documents), "replies": replies,
                "scope": "real frozen SEC input; deterministic mock transport, not autonomous live-model analysis"}
        with (directory/"spec.json").open("xb") as stream: stream.write(canonical(spec))


if __name__ == "__main__": main()
