"""Independent source/number/read-provenance audit of one offline report run."""
from __future__ import annotations

import argparse
from decimal import Decimal
import gzip
import hashlib
import json
from pathlib import Path
import re

from lxml import html

ROOT = Path(__file__).resolve().parents[1]


def load(path):
    return json.loads(path.read_text(encoding="utf8"))


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical_path(path):
    return "/".join(part if not part or part.endswith("]") else part + "[1]" for part in path.split("/"))


def text_without_instructions(node):
    parts = [node.text or ""]
    for child in node:
        if isinstance(child.tag, str) and child.tag.lower() not in {"script", "style", "noscript", "ix:hidden"}:
            parts.append(text_without_instructions(child))
        parts.append(child.tail or "")
    return "".join(parts)


def coverage_objects(value):
    found = []
    if isinstance(value, dict):
        if {"index_version", "tool_calls", "searches", "reads", "log"}.issubset(value):
            found.append(value)
        for item in value.values():
            found.extend(coverage_objects(item))
    elif isinstance(value, list):
        for item in value:
            found.extend(coverage_objects(item))
    return found


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("bundle", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    bundle = load(args.bundle)
    ticker = bundle["company"]["ticker"]
    assert ticker in {"AAPL", "MSFT"}
    corpus = load(ROOT / "docs/evaluation/financial-evidence-20261028/document-corpus.v1.json")
    sources = [row for row in corpus["items"] if row["ticker"] == ticker]
    by_hash, doms = {row["raw_sha256"]: row for row in sources}, {}
    for document in bundle["documents"]:
        frozen = by_hash[document["raw_sha256"]]
        assert all(document[key] == frozen[key] for key in ("cik", "accession", "report_period", "official_url"))
    assert {document["raw_sha256"] for document in bundle["documents"]} == set(by_hash)
    for source in sources:
        raw = (ROOT / source["raw_path"]).read_bytes()
        assert sha(raw) == source["raw_sha256"]
        assert sha((ROOT / source["manifest_path"]).read_bytes()) == source["manifest_sha256"]
        tree = html.fromstring(raw, parser=html.HTMLParser(encoding="utf8", no_network=True))
        doms[source["raw_sha256"]] = {canonical_path(tree.getroottree().getpath(node)): node
                                      for node in tree.iter() if isinstance(node.tag, str)}
    alignment = load(ROOT / f"artifacts/validation/financial-evidence-parser-20261028-r5/{ticker.lower()}-alignment-v3.json")
    selected = [row for row in alignment["filings"][-1]["results"] if row["status"] == "aligned"]
    fact_count = 0
    for fact in bundle["facts"].values():
        if fact.get("value_decimal", fact.get("value")) is None:
            continue
        expected = [row for row in selected if row["field"] == fact["field"] and row["period_end"] == fact["period_end"]]
        assert len(expected) == 1
        expected = expected[0]
        assert Decimal(str(fact.get("value_decimal", fact.get("value")))) == Decimal(expected["value_decimal"])
        assert fact["unit"] == expected["unit"] == "USD"
        assert fact["period_start"] == expected["period_start"]
        assert fact["document_sha256"] == expected["document_sha256"]
        assert fact["inline_matches"] == expected["inline_matches"]
        fact_count += 1
    assert fact_count == 6
    calculation_count = 0
    for calculation in bundle["calculations"].values():
        expected = alignment["metrics"][calculation["field"]]
        assert Decimal(str(calculation.get("value_decimal", calculation.get("value")))) == Decimal(expected["value_decimal"])
        assert calculation["formula_id"] == expected["formula_id"]
        calculation_count += 1
    assert calculation_count == 3
    coverage = coverage_objects(bundle["coverage"])
    assert coverage
    read = set()
    for item in coverage:
        assert item["searches"] <= 8 and item["reads"] <= 12 and item["tool_calls"] <= 32
        for operation in item["log"]:
            if operation.get("status") == "read":
                read.update((operation["document_sha256"], block_id) for block_id in operation["block_ids"])
    checked = 0
    for reference, item in bundle["evidence"].items():
        block = item["block"]
        key = (item["document_sha256"], block["block_id"])
        assert key in read
        assert key[0] == block["document_sha256"]
        assert reference == key[0] + ":" + key[1]
        assert sha(block["source_text"].encode("utf8")) == block["chunk_sha256"]
        node = doms[key[0]][block["dom_locator"]]
        assert re.sub(r"\s", "", text_without_instructions(node)) == re.sub(r"\s", "", block["source_text"])
        checked += 1
    available = set(bundle["checkpoint"]["state"]["available_evidence"])
    assert available.issubset(bundle["evidence"])
    claims = bundle["checkpoint"]["state"]["claims"]
    assert all(set(claim["evidence_refs"]).issubset(available) for claim in claims)
    ledger = bundle["checkpoint"]["ledger"]
    assert 0 <= ledger["sends"] <= 6 and 0 <= ledger["tools"] <= 32 and 0 <= ledger["active_seconds"] <= 600
    result = {"passed": True, "kind": "independent_real_source_numeric_and_read_provenance", "company": ticker,
              "facts_checked": fact_count, "existing_calculations_checked": calculation_count,
              "source_blocks_checked": checked, "claims": len(claims), "ledger": ledger,
              "bundle_sha256": sha(args.bundle.read_bytes()), "semantic_accuracy": None,
              "meaning": "No claim of live-model reasoning quality, complete semantic coverage or production acceptance."}
    with args.output.open("x", encoding="utf8") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
    print(json.dumps(result))


if __name__ == "__main__":
    main()
