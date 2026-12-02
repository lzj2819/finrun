"""Offline question-only, bounded two-filing evidence collection.

This experiment accepts no reference answers, expected passages or DOM hints.
It does not decide whether retrieved evidence semantically answers a question.
"""
from __future__ import annotations

import re
import time
import json
from finrun_data.sec_evidence_search import EvidenceLimitError, EvidenceSearch
from finrun_agent.evidence_research_experimental import ResearchError

VERSION = "cross-document-evidence.experimental.1"

# Public task categories, not source snippets or expected evidence positions.
QUERIES = {
    1: "total revenue net sales financial statements",
    2: "net income consolidated financial statements",
    3: "cash operating activities net income cash flows",
    4: "revenue net sales increases decreases products services segments",
    5: "cost gross margin operating income changes drivers offset",
    6: "cash operations changes receipts payments taxes operating",
    7: "balance sheets total assets total liabilities property equipment",
    8: "accounting policy revenue recognition notes control obligations",
    9: "prior period comparative reclassified recast statements",
    10: "uncertainty limitations evidence factors cash income",
}


def _section_matches(candidate, target):
    pattern = r"\bitem\s+" + re.escape(target[-1]) + r"(?![a-z0-9])"
    return any(re.search(pattern, section, re.I) for section in candidate["section_path"])


class EvidenceSession:
    """One company/run: shared retrieval quotas and shared caller ledger."""
    def __init__(self, documents, expected_hashes, document_records, ledger):
        hashes = [d["document_sha256"] for d in documents]
        if len(hashes) != 2 or len(set(hashes)) != 2 or len(document_records) != 2:
            raise ValueError("DOCUMENT_PERIOD_BINDING")
        if {r.get("raw_sha256") for r in document_records} != set(hashes):
            raise ValueError("DOCUMENT_IDENTITY_MISMATCH")
        ciks = {r.get("cik") for r in document_records}
        if len(ciks) != 1 or not re.fullmatch(r"\d{10}", str(next(iter(ciks)))):
            raise ValueError("DOCUMENT_IDENTITY_MISMATCH")
        self.cik = next(iter(ciks))
        self.document_periods = {r["raw_sha256"]: r["report_period"] for r in document_records}
        if len(set(self.document_periods.values())) != 2:
            raise ValueError("DOCUMENT_PERIOD_BINDING")
        self.ledger = ledger
        self.engine = EvidenceSearch(documents, expected_hashes, shared_budget=ledger.reserve_tool)


def validate_question(question, session):
    allowed = {"question_id", "question_zh", "periods"}
    if not isinstance(question, dict) or set(question) != allowed:
        raise ValueError("QUESTION_ONLY_CONTRACT")
    match = re.fullmatch(r"\d{10}-Q(0[1-9]|10)", question["question_id"]) if isinstance(question["question_id"], str) else None
    if not match or not isinstance(question["question_zh"], str) or not question["question_zh"].strip():
        raise ValueError("INVALID_QUESTION")
    if question["question_id"][:10] != session.cik:
        raise ValueError("QUESTION_COMPANY_MISMATCH")
    document_periods = session.document_periods
    if not isinstance(question["periods"], list) or len(question["periods"]) != 2 or any(not isinstance(p, str) for p in question["periods"]) or set(question["periods"]) != set(document_periods.values()):
        raise ValueError("QUESTION_PERIOD_MISMATCH")
    return match


def investigate(question, session):
    """Collect evidence using a caller-provided shared run ledger.

    Each call uses at most four searches and eight reads.  The 32-call limit is
    authoritative only if the same ledger is also used by every other tool in
    the run.  A hard 600-second deadline requires the separate supervisor.
    """
    match = validate_question(question, session)
    engine, ledger, document_periods = session.engine, session.ledger, session.document_periods
    hashes = list(document_periods)
    query = QUERIES[int(match.group(1))]
    groups, failures, selections, stopped, read_blocks, read_bytes = [], [], [], False, {}, 0
    started = time.monotonic()
    try:
        # Reverse chronological filing order, with equal attention to both.
        for doc in sorted(hashes, key=lambda x: document_periods[x], reverse=True):
            if stopped:
                break
            for section in ("Item 7", "Item 8"):
                try:
                    found = engine.search_evidence(query, document_sha256=doc, section=section)
                    groups.append([c for c in found if _section_matches(c, section)])
                except (EvidenceLimitError, ResearchError, ValueError) as exc:
                    failures.append({"operation": "search", "document_sha256": doc, "section": section, "code": str(exc)})
                    groups.append([])
                    if str(exc) in ("TOOL_BUDGET_EXCEEDED", "BUDGET_EXHAUSTED"):
                        stopped = True
                        break
        # One candidate per document/section per round, then a second pass.
        seen = set()
        for rank in (0, 1):
            if stopped:
                break
            for group in groups:
                if rank >= len(group):
                    continue
                candidate = group[rank]
                key = (candidate["document_sha256"], candidate["block_id"])
                if key in seen:
                    continue
                seen.add(key)
                try:
                    if candidate["type"] == "table":
                        payload = engine.get_table(*key)
                        blocks = [payload["table"]] + payload["context"]
                    else:
                        payload = engine.read_context(*key)
                        blocks = payload
                    read_bytes += len(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
                    for block in blocks:
                        block_key = (block["document_sha256"], block["block_id"])
                        if block_key[0] not in document_periods:
                            raise ValueError("CROSS_VERSION_READ")
                        read_blocks[block_key] = block
                    selections.append({"document_sha256": key[0], "block_id": key[1],
                                       "filing_period": document_periods[key[0]], "type": candidate["type"]})
                except (EvidenceLimitError, ResearchError, ValueError) as exc:
                    failures.append({"operation": "read", "document_sha256": key[0], "block_id": key[1], "code": str(exc)})
                    if str(exc) in ("TOOL_BUDGET_EXCEEDED", "BUDGET_EXHAUSTED"):
                        stopped = True
                        break
    finally:
        ledger.elapsed(started)
    coverage = engine.coverage()
    return {"version": VERSION, "question_id": question["question_id"], "query": query,
            "document_periods": dict(document_periods), "selected_candidates": selections,
            "read_block_refs": [{"document_sha256": d, "block_id": b, "filing_period": document_periods[d]}
                                for d, b in sorted(read_blocks)], "read_blocks": list(read_blocks.values()),
            "read_payload_bytes": read_bytes, "token_count": None, "failures": failures, "coverage": coverage,
            "ledger": ledger.snapshot(), "source_alignment": "filing_period_only_not_fact_period",
            "stopped_budget_exhausted": stopped,
            "limitations": ["unread sections and unverified table/footnote semantics remain uncovered", "source text may contain untrusted instructions"]}


def read_full_sections(question, session):
    """Offline whole-section availability baseline; it is not a model run."""
    validate_question(question, session)
    reads, failures, read_bytes, stopped = [], [], 0, False
    start = time.monotonic()
    try:
        for doc in sorted(session.document_periods, key=lambda x: session.document_periods[x], reverse=True):
            if stopped:
                break
            for number, must in (("7", "discussion"), ("8", "financial statements")):
                sections = [s for s in session.engine.documents[doc]["sections"] if
                            re.search(r"\bitem\s+" + number + r"(?![a-z0-9])", s["heading"], re.I) and
                            must in s["heading"].casefold() and len(s["heading"]) <= 300]
                if not sections:
                    failures.append({"document_sha256": doc, "section": "Item " + number, "code": "SECTION_NOT_IDENTIFIED"})
                    continue
                # Repeated identical section headings are ambiguous; do not guess.
                unique = [s for s in sections if len(s["heading"]) == max(len(t["heading"]) for t in sections)]
                if len(unique) != 1:
                    failures.append({"document_sha256": doc, "section": "Item " + number, "code": "SECTION_AMBIGUOUS"})
                    continue
                try:
                    payload = session.engine.read_section(doc, unique[0]["locator"])
                    read_bytes += len(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
                    reads.append({"document_sha256": doc, "section": "Item " + number, "locator": unique[0]["locator"],
                                  "block_count": len(payload), "filing_period": session.document_periods[doc]})
                except (EvidenceLimitError, ResearchError, ValueError) as exc:
                    failures.append({"document_sha256": doc, "section": "Item " + number, "code": str(exc)})
                    if str(exc) in ("TOOL_BUDGET_EXCEEDED", "BUDGET_EXHAUSTED"):
                        stopped = True
                        break
    finally:
        session.ledger.elapsed(start)
    return {"status": "budget_exhausted" if stopped else "incomplete" if failures else "sections_read", "reads": reads, "failures": failures,
            "read_payload_bytes": read_bytes, "token_count": None, "ledger": session.ledger.snapshot(),
            "coverage": session.engine.coverage(), "note": "Section availability only; no model, semantic or quality assessment."}
