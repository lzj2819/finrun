"""Frozen real-source structural checks, with development/held-out separation."""
import gzip
import hashlib
import json
from pathlib import Path
import re
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"python"))
from finrun_data.sec_evidence_v4 import parse_document
from finrun_data.sec_evidence import decode_html
from finrun_agent.evidence_research_experimental import canonical, digest


def main():
    import argparse
    parser = argparse.ArgumentParser(); parser.add_argument("output", type=Path); args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    corpus_path = ROOT/"docs/evaluation/financial-evidence-20261028/document-corpus.v1.json"
    corpus = json.loads(corpus_path.read_text(encoding="utf8"))
    paths = ["python/finrun_data/sec_evidence_v4.py", "python/finrun_data/sec_retrieval_v4.py", "python/finrun_data/sec_evidence.py"]
    frozen = {name: hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in paths}
    (args.output/"freeze-before-evaluation.json").write_bytes(canonical({"sources": frozen, "corpus_sha256": hashlib.sha256(corpus_path.read_bytes()).hexdigest(),
          "scope": "structural checks only; no held-out query or reference tuning"}))
    rows = []
    for item in sorted(corpus["items"], key=lambda item: (item["split"] != "development", item["ticker"], item["report_period"])):
        start = time.monotonic(); raw = (ROOT/item["raw_path"]).read_bytes()
        index = parse_document(raw, item["raw_sha256"]); source, _ = decode_html(raw)
        assert len({block["block_id"] for block in index["blocks"]}) == len(index["blocks"])
        for block in index["blocks"]:
            assert hashlib.sha256(block["source_text"].encode()).hexdigest() == block["chunk_sha256"]
            assert 0 <= block["source_start"] < len(source)
            assert source[block["source_start"]] == "<"
            if block["source_end"] is not None: assert block["source_start"] < block["source_end"] <= len(source)
        tables = [block for block in index["blocks"] if block["type"] == "table"]
        target = args.output/(item["accession"]+".json.gz")
        with gzip.open(target, "wb") as stream: stream.write(canonical(index))
        rows.append({"ticker": item["ticker"], "accession": item["accession"], "split": item["split"],
                     "document_sha256": item["raw_sha256"], "index_file": target.name, "index_content_sha256": digest(index),
                     "source_bytes": len(raw), "blocks": len(index["blocks"]), "sections": len(index["sections"]),
                     "tables": len(tables), "geometry_partial": sum(bool(block["table_structure"]["errors"]) for block in tables),
                     "explicit_headers_present": sum(block["table_structure"]["header_status"] != "unknown" for block in tables),
                     "resolved_links": sum(link["status"] == "resolved" for block in index["blocks"] for link in block["source_links"]),
                     "elapsed_seconds": time.monotonic()-start, "semantic_completeness": "not_established", "passed": True})
        assert all(hashlib.sha256((ROOT/name).read_bytes()).hexdigest() == expected for name, expected in frozen.items())
    (args.output/"summary.json").write_bytes(canonical({"passed": True, "records": rows,
        "development_documents": sum(row["split"] == "development" for row in rows),
        "held_out_documents": sum(row["split"] != "development" for row in rows), "financial_accuracy": None}))
    print(json.dumps({"documents": len(rows), "tables": sum(row["tables"] for row in rows), "passed": True}))


if __name__ == "__main__": main()
