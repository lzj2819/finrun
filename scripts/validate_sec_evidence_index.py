"""Validate frozen experimental indices against schema and recorded hashes."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python"))
from finrun_data.sec_evidence_search import EvidenceSearch, content_hash


def main():
    import jsonschema
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    summary = json.loads((args.directory / "summary.json").read_text(encoding="utf-8"))
    schema = json.loads((ROOT / "contracts/schemas/evidence-research-evidence-block.draft.schema.json").read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator(schema)
    results = []
    for record in summary["records"]:
        path = args.directory / record["index_file"]
        compressed_hash = hashlib.sha256(path.read_bytes()).hexdigest()
        with gzip.open(path, "rt", encoding="utf-8") as file:
            doc = json.load(file)
        errors = []
        for block in doc["blocks"]:
            errors.extend({"block_id": block["block_id"], "error": e.message} for e in validator.iter_errors(block))
        EvidenceSearch([doc], [record["index_content_sha256"]])
        passed = compressed_hash == record["index_sha256"] and content_hash(doc) == record["index_content_sha256"] and not errors
        results.append({"accession": record["accession"], "blocks": len(doc["blocks"]), "errors": errors, "pass": passed})
    args.output.write_text(json.dumps({"results": results, "pass": all(r["pass"] for r in results)}, indent=2) + "\n", encoding="utf-8")
    if not all(r["pass"] for r in results):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
