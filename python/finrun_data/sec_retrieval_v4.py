"""Bounded lexical tools with exact chapter filters and restorable provenance."""
from __future__ import annotations

import copy
from collections import Counter
import math
import re

from finrun_agent.evidence_research_experimental import canonical, digest
from .sec_evidence_v4 import PARSER_VERSION
from .sec_evidence_search import EvidenceLimitError, tokens

INDEX_VERSION = "sec-retrieval.4.experimental"


def item_number(text):
    match = re.match(r"^item\s+(\d{1,2})(?:\s*([a-z])(?=[.\s]|$))?(?=[.\s]|$)", text.strip(), re.I)
    return match.group(1) + (match.group(2) or "").lower() if match else None


class RetrievalSession:
    def __init__(self, documents, expected_hashes, document_periods, reserve=None, saved=None, minimum_counts=None, fiscal_years=None,
                 index_version=INDEX_VERSION, parser_versions=None, tokenizer=None):
        allowed_parsers = set(parser_versions or {PARSER_VERSION})
        if (not 1 <= len(documents) <= 2 or len(expected_hashes) != len(documents) or len({d["document_sha256"] for d in documents}) != len(documents) or
                any(digest(doc) != expected for doc, expected in zip(documents, expected_hashes)) or
                any(doc["parser_version"] not in allowed_parsers for doc in documents) or
                set(document_periods) != {doc["document_sha256"] for doc in documents}):
            raise ValueError("INDEX_VERSION_OR_HASH_MISMATCH")
        self.index_version = index_version
        self.tokenizer = tokenizer or tokens
        self.documents = {d["document_sha256"]: d for d in copy.deepcopy(documents)}
        self.periods, self.reserve = dict(document_periods), reserve
        self.fiscal_years = dict(fiscal_years or {})
        self.binding = digest({"version": self.index_version, "indices": expected_hashes, "periods": document_periods, "fiscal_years": self.fiscal_years})
        self.blocks = {(sha, block["block_id"]): block for sha, doc in self.documents.items() for block in doc["blocks"]}
        if len(self.blocks) != sum(len(doc["blocks"]) for doc in documents) or any(block["document_sha256"] != key[0] for key, block in self.blocks.items()):
            raise ValueError("BLOCK_VERSION_MISMATCH")
        import hashlib
        if any(hashlib.sha256(b["source_text"].encode()).hexdigest() != b["chunk_sha256"] for b in self.blocks.values()):
            raise ValueError("BLOCK_HASH_MISMATCH")
        self.words = {key: Counter(self.tokenizer(block["source_text"])) for key, block in self.blocks.items()}
        self.counts = {"tools": 0, "searches": 0, "reads": 0}
        self.log, self.read_ids, self.cache = [], set(), {}
        if saved:
            plain = {key: value for key, value in saved.items() if key != "sha256"}
            if saved.get("sha256") != digest(plain) or saved["binding"] != self.binding:
                raise ValueError("RETRIEVAL_CHECKPOINT_HASH_MISMATCH")
            if minimum_counts is None or saved["counts"] != minimum_counts:
                raise ValueError("RETRIEVAL_LEDGER_ROLLBACK_OR_INCOMPLETE")
            self.counts, self.log, self.cache = copy.deepcopy(saved["counts"]), copy.deepcopy(saved["log"]), copy.deepcopy(saved["cache"])
            derived = {(row["document_sha256"], block_id) for row in self.log if row.get("status") == "read" for block_id in row["block_ids"]}
            if derived != {tuple(key) for key in saved["read_ids"]} or not derived.issubset(self.blocks):
                raise ValueError("READ_PROVENANCE_MISMATCH")
            self.read_ids = derived
            if any(row["status"] == "reserved" for row in self.log):
                raise ValueError("RETRIEVAL_INCOMPLETE_EFFECT")
            for cached in self.cache.values():
                if "block_ids" in cached and not all((cached.get("document_sha256"), block) in derived for block in cached["block_ids"]):
                    raise ValueError("CACHE_READ_PROVENANCE_MISMATCH")
            for count, kind in (("searches", "search"), ("reads", "read"), ("tools", None)):
                if self.counts[count] != sum(kind is None or row["budget_kind"] == kind for row in self.log):
                    raise ValueError("RETRIEVAL_COUNTER_LOG_MISMATCH")
        if self.counts["tools"] > 32 or self.counts["searches"] > 8 or self.counts["reads"] > 12:
            raise ValueError("RETRIEVAL_COUNTER_LIMIT")

    def _reserve(self, kind, operation, params):
        count = "searches" if kind == "search" else "reads" if kind == "read" else None
        if self.counts["tools"] >= 32 or (count and self.counts[count] >= (8 if kind == "search" else 12)):
            raise EvidenceLimitError("TOOL_BUDGET_EXCEEDED")
        if self.reserve: self.reserve(kind)
        self.counts["tools"] += 1
        if count: self.counts[count] += 1
        row = {"operation": operation, "budget_kind": kind, **params, "status": "reserved"}
        self.log.append(row)
        return row

    def _section(self, doc, target):
        if target in {row["locator"] for row in doc["containers"]}:
            return next(row for row in doc["containers"] if row["locator"] == target)
        matches = [section for section in doc["sections"] if section["locator"] == target or section["heading"].casefold() == target.casefold()]
        if not matches and re.fullmatch(r"item\s+\d{1,2}\s*[a-z]?", target.strip(), re.I):
            matches = [section for section in doc["sections"] if item_number(section["heading"]) == item_number(target)]
        if len(matches) != 1: raise ValueError("SECTION_NOT_FOUND" if not matches else "SECTION_AMBIGUOUS")
        return matches[0]

    def search_evidence(self, query, document_sha256=None, section=None, limit=5):
        if not isinstance(query, str) or not 1 <= len(query.encode()) <= 256 or not self.tokenizer(query) or type(limit) is not int or not 1 <= limit <= 5:
            raise ValueError("INVALID_QUERY")
        if document_sha256 not in self.documents: raise ValueError("DOCUMENT_NOT_FOUND")
        params = {"query": query, "document_sha256": document_sha256, "section": section, "limit": limit}
        key = digest({"operation": "search", **params})
        if key in self.cache:
            self._reserve("cache", "search_cache_hit", params)["status"] = "cache_hit"
            return copy.deepcopy(self.cache[key]["candidates"])
        row = self._reserve("search", "search_evidence", params)
        try:
            candidates = [(key, block) for key, block in self.blocks.items() if key[0] == document_sha256]
            if section is not None:
                if re.fullmatch(r"item\s+\d{1,2}\s*[a-z]?", section.strip(), re.I):
                    candidates = [(key, block) for key, block in candidates if any(item_number(name) == item_number(section) for name in block["section_path"])]
                else:
                    selected = self._section(self.documents[document_sha256], section)
                    candidates = [(key, block) for key, block in candidates if selected["source_start"] <= block["source_start"] < selected["source_end"]]
            terms, size = set(self.tokenizer(query)), len(candidates)
            lengths = {key: sum(self.words[key].values()) for key, _ in candidates}
            average = sum(lengths.values())/size if size else 1
            df = {term: sum(bool(self.words[key][term]) for key, _ in candidates) for term in terms}
            ranked = []
            for key, block in candidates:
                score = sum(math.log(1+(size-df[term]+.5)/(df[term]+.5))*self.words[key][term]*2.2 /
                            (self.words[key][term]+1.2*(.25+.75*lengths[key]/max(average,1))) for term in terms if self.words[key][term])
                if score: ranked.append((score, key, block))
            ranked.sort(key=lambda item: (-item[0], item[1]))
            result = [{"document_sha256": key[0], "block_id": key[1], "type": block["type"], "section_path": block["section_path"],
                       "score": round(score, 8)} for score, key, block in ranked[:limit]]
            row.update(status="found", ranked_candidates=[{"document_sha256": key[0], "block_id": key[1], "score": round(score,8)} for score,key,_ in ranked])
            self.cache[digest({"operation": "search", **params})] = {"candidates": result}
            return copy.deepcopy(result)
        except Exception as exc:
            row.update(status="failed", error=str(exc)); raise

    def _read(self, operation, doc, target, max_bytes):
        params = {"document_sha256": doc, "target": target, "max_bytes": max_bytes}
        cache_key = digest({"operation": operation, **params})
        cached = self.cache.get(cache_key)
        if not cached and operation == "read_context" and (doc, target) in self.read_ids:
            cached = next((item for item in self.cache.values() if item.get("document_sha256") == doc and target in item.get("block_ids", [])), None)
        row = self._reserve("cache" if cached else "read", operation, params)
        try:
            if doc not in self.documents: raise ValueError("DOCUMENT_NOT_FOUND")
            if type(max_bytes) is not int or not 1 <= max_bytes <= 512*1024: raise ValueError("INVALID_READ_LIMIT")
            if cached:
                selected = [self.blocks[(doc, block)] for block in cached["block_ids"]]
                scope = {**cached["scope"], "reused_original_context": True}
            elif operation == "read_section":
                scope = self._section(self.documents[doc], target)
                if scope["source_end"] is None: raise ValueError("SECTION_RANGE_UNKNOWN")
                selected = [block for (sha,_),block in self.blocks.items() if sha == doc and scope["source_start"] <= block["source_start"] < scope["source_end"]]
            else:
                block = self.blocks.get((doc, target))
                if block is None: raise ValueError("BLOCK_NOT_FOUND")
                if operation == "get_table" and block["type"] != "table": raise ValueError("TABLE_NOT_FOUND")
                wanted = {target, *block["neighbor_ids"]}
                if operation == "get_table":
                    wanted.update((block.get("table_context") or {}).get("external_footnote_candidates", []))
                    wanted.update(unit["locator"] for unit in block.get("unit_context", []) if unit["association"] == "adjacent_candidate")
                for link in block.get("source_links", []):
                    location = link["target_locator"]
                    if location:
                        ancestors = [key[1] for key in self.blocks if key[0] == doc and (location == key[1] or location.startswith(key[1]+"/"))]
                        if ancestors: wanted.add(max(ancestors, key=len))
                selected = [value for (sha,key),value in self.blocks.items() if sha == doc and key in wanted]
                scope = {"center": target, "parent_locator": block["parent_locator"], "parent_fully_read": False,
                         "unresolved_links": [link for link in block.get("source_links", []) if link["status"] != "resolved"]}
            result = {"blocks": selected, "scope": scope, "unit_and_footnote_semantics": "only_explicit_associations_otherwise_unknown"}
            size = len(canonical(result))
            if size > max_bytes:
                row.update(status="coverage_insufficient", required_bytes=size)
                raise EvidenceLimitError("COVERAGE_INSUFFICIENT")
            if cached:
                row.update(status="cache_hit", block_ids=cached["block_ids"], original_context_not_recentered=True)
            else:
                self.read_ids.update((doc, block["block_id"]) for block in selected)
                row.update(status="read", block_ids=[block["block_id"] for block in selected], returned_bytes=size)
                self.cache[cache_key] = {"block_ids": row["block_ids"], "scope": scope, "document_sha256": doc}
            return copy.deepcopy(result)
        except Exception as exc:
            if row["status"] == "reserved": row.update(status="failed", error=str(exc))
            raise

    def read_context(self, document_sha256, block_id, max_bytes=512*1024):
        return self._read("read_context", document_sha256, block_id, max_bytes)
    def get_table(self, document_sha256, block_id, max_bytes=512*1024):
        return self._read("get_table", document_sha256, block_id, max_bytes)
    def read_section(self, document_sha256, section, max_bytes=512*1024):
        return self._read("read_section", document_sha256, section, max_bytes)
    def catalog(self):
        result = {}
        year_periods = {str(year): self.periods[sha] for sha,year in self.fiscal_years.items() if year is not None and sha in self.periods}
        for sha,key in sorted(self.read_ids):
            block = self.blocks[(sha,key)]
            years = re.findall(r"(?:during|for\s+(?:the\s+)?fiscal\s+year|fiscal\s+year|FY)\s*(20\d{2})\b", block["source_text"], re.I)
            supported = sorted({year_periods[year] for year in years if year in year_periods and year_periods[year] <= self.periods[sha]})
            result[sha+":"+key] = {"document_sha256": sha, "supported_periods": supported,
                "source_period_binding": "explicit_fiscal_year_text" if supported else "unknown_financial_period",
                "filing_period": self.periods[sha], "block": copy.deepcopy(block)}
        return result
    def snapshot(self):
        value = {"binding": self.binding, "version": self.index_version, "counts": self.counts, "log": self.log,
                 "cache": self.cache, "read_ids": [list(key) for key in sorted(self.read_ids)]}
        return copy.deepcopy({**value, "sha256": digest(value)})
    def coverage(self):
        sections = []
        for sha, doc in self.documents.items():
            for section in doc["sections"]:
                keys = {key for key,block in self.blocks.items() if key[0] == sha and section["source_start"] <= block["source_start"] < section["source_end"]}
                read = len(keys & self.read_ids)
                sections.append({"document_sha256": sha, "locator": section["locator"], "heading": section["heading"], "read_blocks": read,
                                 "total_blocks": len(keys), "status": "fully_read" if keys and read == len(keys) else "partial" if read else "unread"})
        return {"index_version": self.index_version, "tool_calls": self.counts["tools"], "searches": self.counts["searches"], "reads": self.counts["reads"],
                "sections": sections, "read_blocks": len(self.read_ids), "unread_blocks": len(self.blocks)-len(self.read_ids), "log": copy.deepcopy(self.log),
                "scope": "provided parsed source only; geometry and reading coverage are not semantic completeness"}
