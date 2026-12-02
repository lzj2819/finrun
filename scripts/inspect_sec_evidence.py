"""Inspect already acquired SEC HTML without network or model calls."""
import argparse
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python"))
from finrun_data.sec_evidence import parse_html, resolve_locator
from finrun_data.sec_evidence_search import content_hash


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--company", help="Restrict to one source directory; never traverse held-out companies during development")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    records = []
    for raw_path in sorted(args.source.glob("*/*.html")):
        if args.company and raw_path.parent.name != args.company:
            continue
        manifest = json.loads(raw_path.with_suffix(".json").read_text(encoding="utf-8"))
        raw = raw_path.read_bytes()
        result = parse_html(raw, manifest["raw_sha256"])
        source = raw.decode(result["encoding"])
        tables = [b for b in result["blocks"] if b["type"] == "table"]
        exact_tables = sum(1 for b in tables if b["source_end"] is not None and
                           source[b["source_start"]:b["source_end"]] == b["table_context"]["raw_html"])
        samples = []
        for kind in ("heading", "paragraph", "table"):
            block = next((b for b in result["blocks"] if b["type"] == kind and b["source_end"] is not None), None)
            if block:
                replay = resolve_locator(raw, manifest["raw_sha256"], block["dom_locator"])
                samples.append({"type": kind, "locator": block["dom_locator"],
                                "match": replay["source_start"] == block["source_start"] and
                                         replay["source_end"] == block["source_end"] and
                                         replay["source_text"] == block["source_text"]})
        serialized = json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        target = args.output / (raw_path.stem + ".json.gz")
        with target.open("xb") as raw_file:
            with gzip.GzipFile(fileobj=raw_file, mode="wb", filename="", mtime=0) as compressed:
                compressed.write(serialized)
        record = {"accession": manifest["accession"], "document_sha256": manifest["raw_sha256"],
                  "index_file": target.name, "index_sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
                  "index_content_sha256": content_hash(result),
                  "blocks": len(result["blocks"]), "types": dict(Counter(b["type"] for b in result["blocks"])),
                  "tables": len(tables), "exact_raw_tables": exact_tables,
                  "partial_tables": sum(b["parse_status"] == "partial" for b in tables),
                  "sections": len(result["sections"]), "locator_samples": samples, "alignment": result["alignment"]}
        records.append(record)
        print(json.dumps(record), flush=True)
    summary = {"status": "observed", "records": records, "note": "Counts and raw-table slicing are not semantic or recall validation."}
    (args.output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
