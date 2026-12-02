"""Task-level evidence collection over one frozen company and two filings.

No source text, reference answer, expected DOM, or tool instruction is accepted
as an operation. Searches and reads use one existing EvidenceSession and ledger.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from finrun_data.sec_evidence_search import EvidenceLimitError
from finrun_agent.evidence_research_experimental import ResearchError

VERSION = "task-evidence.experimental.3"


class TaskEvidence:
    def __init__(self, session):
        self.session = session
        self.search_cache = {}
        self.read_cache = {}
        self.block_source_bundle = {}
        self.blocks = {}
        self.log = []
        self.read_payload_bytes = 0
        self.duplicate_reads_avoided = 0
        self.duplicate_searches_avoided = 0
        self.account_time = True

    def search(self, query, document_sha256, section):
        if (not isinstance(query, str) or not re.fullmatch(r"[A-Za-z0-9 ,.-]{3,160}", query) or
                not isinstance(section, str) or section not in ("Item 7", "Item 8") or
                document_sha256 not in self.session.document_periods):
            raise ValueError("INVALID_SEARCH_REQUEST")
        key = (query.casefold(), document_sha256, section)
        if key in self.search_cache:
            self.duplicate_searches_avoided += 1
            self.log.append({"operation": "search_cache_hit", "document_sha256": document_sha256, "section": section, "query": query})
            return self.search_cache[key]
        started = time.monotonic()
        try:
            result = self.session.engine.search_evidence(query, document_sha256=document_sha256, section=section)
        finally:
            if self.account_time:
                self.session.ledger.elapsed(started)
        self.search_cache[key] = result
        self.log.append({"operation": "search", "document_sha256": document_sha256, "section": section, "query": query,
                         "returned": [{"block_id": c["block_id"], "score": c["score"]} for c in result]})
        return result

    def read(self, document_sha256, block_id):
        if document_sha256 not in self.session.document_periods:
            raise ValueError("CROSS_VERSION_READ")
        key = (document_sha256, block_id)
        if key in self.block_source_bundle:
            self.duplicate_reads_avoided += 1
            self.log.append({"operation": "read_cache_hit", "document_sha256": document_sha256, "block_id": block_id,
                             "scope": "original_read_bundle_not_recentered"})
            return self.block_source_bundle[key]
        # Candidate metadata is produced by search; this does not inspect text.
        candidate = next((c for values in self.search_cache.values() for c in values if
                          (c["document_sha256"], c["block_id"]) == key), None)
        if candidate is None:
            raise ValueError("READ_NOT_SEARCHED")
        started = time.monotonic()
        try:
            if candidate["type"] == "table":
                payload = self.session.engine.get_table(*key)
                blocks = [payload["table"]] + payload["context"]
            else:
                payload = self.session.engine.read_context(*key)
                blocks = payload
        finally:
            if self.account_time:
                self.session.ledger.elapsed(started)
        self.read_payload_bytes += len(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf8"))
        for block in blocks:
            if block["document_sha256"] != document_sha256:
                raise ValueError("CROSS_VERSION_READ")
            if hashlib.sha256(block["source_text"].encode("utf8")).hexdigest() != block["chunk_sha256"]:
                raise ValueError("CHUNK_HASH_MISMATCH")
            block_key = (block["document_sha256"], block["block_id"], block["chunk_sha256"])
            self.blocks[block_key] = block
        self.read_cache[key] = blocks
        for block in blocks:
            self.block_source_bundle.setdefault((block["document_sha256"], block["block_id"]), blocks)
        self.log.append({"operation": "read", "document_sha256": document_sha256, "block_id": block_id,
                         "returned_block_ids": [b["block_id"] for b in blocks]})
        return blocks

    def execute_plan(self, requests):
        if not isinstance(requests, list) or len(requests) > 8:
            raise ValueError("INVALID_PLAN")
        failures = []
        # Leave two read slots for a later gap investigation.
        for position, request in enumerate(requests):
            if not isinstance(request, dict) or set(request) != {"query", "document_sha256", "section"}:
                raise ValueError("INVALID_PLAN")
            try:
                candidates = self.search(**request)
                if not candidates:
                    failures.append({"request": request, "code": "NO_CANDIDATES"})
                if candidates and self.session.engine.reads < 10:
                    candidate = next((c for c in candidates if c["type"] == "paragraph"), None)
                    if candidate is None:
                        failures.append({"request": request, "code": "NO_PARAGRAPH_CANDIDATE"})
                        continue
                    self.read(candidate["document_sha256"], candidate["block_id"])
                elif candidates:
                    failures.append({"request": request, "code": "READ_DEFERRED_BUDGET_RESERVE",
                                     "unread_candidate_ids": [c["block_id"] for c in candidates]})
            except (EvidenceLimitError, ResearchError, ValueError) as exc:
                failures.append({"request": request, "code": str(exc)})
                if str(exc) in ("TOOL_BUDGET_EXCEEDED", "BUDGET_EXHAUSTED"):
                    failures.extend({"request": pending, "code": "NOT_EXECUTED_BUDGET"} for pending in requests[position + 1:])
                    break
        return failures

    def catalog(self):
        return {doc + ":" + block_id: {"document_sha256": doc, "supported_periods": [self.session.document_periods[doc]], "block": block}
                for (doc, block_id, _), block in self.blocks.items()}

    def summary(self):
        return {"version": VERSION, "searches": self.session.engine.searches, "reads": self.session.engine.reads,
                "unique_blocks": len(self.blocks), "duplicate_reads_avoided": self.duplicate_reads_avoided,
                "duplicate_searches_avoided": self.duplicate_searches_avoided, "read_payload_bytes": self.read_payload_bytes,
                "token_count": None, "log": list(self.log), "remaining": self.session.engine.coverage(),
                "ledger": self.session.ledger.snapshot()}
