"""Bounded, offline lexical retrieval over frozen evidence blocks."""
from __future__ import annotations

from collections import Counter
import hashlib
import json
import math
import re
from .sec_evidence import PARSER_VERSION

INDEX_VERSION = "sec-lexical.experimental.3"
TOKEN = re.compile(r"[a-z0-9]+")


class EvidenceLimitError(Exception):
    pass


def tokens(text):
    return TOKEN.findall(text.lower())


def content_hash(document):
    encoded = json.dumps(document, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def section_blocks(document, chosen):
    levels = {s["locator"]: s["level"] for s in document["sections"]}
    selected, started = [], False
    for block in document["blocks"]:
        if block["block_id"] == chosen["locator"]:
            started = True
        elif started and block["block_id"] in levels and levels[block["block_id"]] <= chosen["level"]:
            break
        if started:
            selected.append(block)
    return selected


class EvidenceSearch:
    def __init__(self, documents, expected_content_hashes, shared_budget=None):
        if not 1 <= len(documents) <= 2:
            raise ValueError("INVALID_DOCUMENT_SET")
        if len(documents) != len(expected_content_hashes) or any(content_hash(d) != expected for d, expected in zip(documents, expected_content_hashes)):
            raise ValueError("INDEX_HASH_MISMATCH")
        hashes = [d["document_sha256"] for d in documents]
        if len(set(hashes)) != len(hashes):
            raise ValueError("DUPLICATE_DOCUMENT")
        self.documents = {d["document_sha256"]: d for d in documents}
        self.shared_budget = shared_budget
        self.blocks = {}
        self.log = []
        self.searches = self.reads = self.calls = 0
        self.read_ids = set()
        for doc in documents:
            if doc.get("parser_version") != PARSER_VERSION:
                raise ValueError("PARSER_VERSION_MISMATCH")
            for block in doc["blocks"]:
                key = (doc["document_sha256"], block["block_id"])
                if (block["document_sha256"] != key[0] or key in self.blocks or
                        hashlib.sha256(block["source_text"].encode("utf-8")).hexdigest() != block["chunk_sha256"]):
                    raise ValueError("INVALID_BLOCK_SET")
                self.blocks[key] = block
        self.words = {key: Counter(tokens(b["source_text"])) for key, b in self.blocks.items()}

    def _reserve(self, operation):
        if self.calls >= 32 or (operation == "search" and self.searches >= 8) or (operation != "search" and self.reads >= 12):
            raise EvidenceLimitError("TOOL_BUDGET_EXCEEDED")
        if self.shared_budget is not None:
            self.shared_budget(operation)
        self.calls += 1
        if operation == "search":
            self.searches += 1
        else:
            self.reads += 1

    def search_evidence(self, query, document_sha256=None, section=None, limit=5):
        self._reserve("search")
        if not isinstance(query, str) or not 1 <= len(query) <= 256 or not 1 <= limit <= 5:
            raise ValueError("INVALID_QUERY")
        terms = tokens(query)
        if not terms or len(terms) > 32 or (document_sha256 is not None and document_sha256 not in self.documents):
            raise ValueError("INVALID_QUERY")
        candidates = [(key, b) for key, b in self.blocks.items() if
                      (document_sha256 is None or key[0] == document_sha256) and
                      (section is None or section.casefold() in " / ".join(b["section_path"]).casefold())]
        n = len(candidates)
        lengths = {key: sum(self.words[key].values()) for key, _ in candidates}
        avg = sum(lengths.values()) / n if n else 0
        df = {term: sum(1 for key, _ in candidates if self.words[key][term]) for term in set(terms)}
        ranked = []
        for key, block in candidates:
            score = 0.0
            for term in set(terms):
                count = self.words[key][term]
                if count:
                    idf = math.log(1 + (n - df[term] + 0.5) / (df[term] + 0.5))
                    score += idf * count * 2.2 / (count + 1.2 * (0.25 + 0.75 * lengths[key] / max(avg, 1)))
            if score:
                ranked.append((score, key, block))
        ranked.sort(key=lambda x: (-x[0], x[1]))
        result = [{"document_sha256": key[0], "block_id": key[1], "dom_locator": block["dom_locator"],
                   "section_path": block["section_path"], "type": block["type"], "score": round(score, 8)}
                  for score, key, block in ranked[:limit]]
        ranking = [{"document_sha256": key[0], "block_id": key[1], "score": round(score, 8)} for score, key, _ in ranked]
        self.log.append({"operation": "search_evidence", "query": query, "document_sha256": document_sha256,
                         "section": section, "ranked_candidates": ranking, "returned_count": len(result), "index_version": INDEX_VERSION})
        return result

    def _read(self, operation, selected, params, max_bytes, envelope=None):
        self._reserve("read")
        if not isinstance(max_bytes, int) or not 1 <= max_bytes <= 512 * 1024:
            raise ValueError("INVALID_READ_LIMIT")
        result = selected if envelope is None else envelope
        size = len(json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        if size > max_bytes:
            self.log.append({"operation": operation, **params, "status": "coverage_insufficient", "required_bytes": size})
            raise EvidenceLimitError("COVERAGE_INSUFFICIENT")
        for b in selected:
            self.read_ids.add((b["document_sha256"], b["block_id"]))
        self.log.append({"operation": operation, **params, "status": "read", "block_ids": [b["block_id"] for b in selected]})
        return result

    def read_section(self, document_sha256, section, max_bytes=512 * 1024):
        if document_sha256 not in self.documents or not isinstance(section, str) or not section:
            raise ValueError("INVALID_SECTION")
        matches = [s for s in self.documents[document_sha256]["sections"] if s["locator"] == section or s["heading"].casefold() == section.casefold()]
        if not matches:
            raise ValueError("SECTION_NOT_FOUND")
        if len(matches) > 1:
            raise ValueError("SECTION_AMBIGUOUS")
        selected = section_blocks(self.documents[document_sha256], matches[0])
        return self._read("read_section", selected, {"document_sha256": document_sha256, "section": section}, max_bytes)

    def get_table(self, document_sha256, block_id, max_bytes=512 * 1024):
        block = self.blocks.get((document_sha256, block_id))
        if block is None or block["type"] != "table":
            raise ValueError("TABLE_NOT_FOUND")
        items = self.documents[document_sha256]["blocks"]
        position = next(i for i, item in enumerate(items) if item["block_id"] == block_id)
        wanted = set((block.get("table_context") or {}).get("external_footnote_candidates", []))
        if position:
            wanted.add(items[position - 1]["block_id"])
        context = [item for item in items if item["block_id"] in wanted]
        bundle = {"table": block, "context": context, "unit_association": "unverified", "footnote_association": "unverified"}
        return self._read("get_table", [block] + context, {"document_sha256": document_sha256, "block_id": block_id}, max_bytes, bundle)

    def read_context(self, document_sha256, block_id, max_bytes=512 * 1024):
        block = self.blocks.get((document_sha256, block_id))
        if block is None:
            raise ValueError("BLOCK_NOT_FOUND")
        wanted = {block_id, *block["neighbor_ids"]}
        if block.get("parent_locator"):
            wanted.add(block["parent_locator"])
        selected = [item for item in self.documents[document_sha256]["blocks"] if item["block_id"] in wanted]
        return self._read("read_context", selected, {"document_sha256": document_sha256, "block_id": block_id}, max_bytes)

    def coverage(self):
        unread_tables = [{"document_sha256": key[0], "block_id": key[1]} for key, b in self.blocks.items()
                         if b["type"] == "table" and key not in self.read_ids]
        sections = []
        for doc_hash, doc in self.documents.items():
            for section in doc["sections"]:
                members = section_blocks(doc, section)
                count = sum((doc_hash, block["block_id"]) in self.read_ids for block in members)
                status = "unread" if count == 0 else "fully_read" if count == len(members) and members else "partial"
                sections.append({"document_sha256": doc_hash, "locator": section["locator"], "heading": section["heading"],
                                 "status": status, "read_blocks": count, "total_blocks": len(members)})
        unread_sections = [s for s in sections if s["status"] != "fully_read"]
        return {"index_version": INDEX_VERSION, "scope": "provided frozen documents only; unparsed material is not covered",
                "sections": sections, "unread_sections": unread_sections, "unread_tables": unread_tables,
                "total_blocks": len(self.blocks), "read_blocks": len(self.read_ids),
                "unread_blocks": len(self.blocks) - len(self.read_ids), "searches": self.searches,
                "reads": self.reads, "tool_calls": self.calls, "log": list(self.log)}
