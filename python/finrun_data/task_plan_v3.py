"""Closed, bounded task-planner and evidence-operation contracts."""
from __future__ import annotations

import json
import re
from finrun_agent.evidence_research_experimental import validate_questions

VERSION = "task-plan.experimental.1"


def validate_operation(operation, document_periods):
    if not isinstance(operation, dict) or set(operation) != {"query", "document_sha256", "section"}:
        raise ValueError("INVALID_OPERATION")
    query = operation["query"]
    if (not isinstance(query, str) or not query.strip() or not re.fullmatch(r"[A-Za-z0-9 ,.-]{3,160}", query) or
            not isinstance(operation["document_sha256"], str) or not isinstance(operation["section"], str) or
            operation["document_sha256"] not in document_periods or operation["section"] not in ("Item 7", "Item 8")):
        raise ValueError("INVALID_OPERATION")
    return dict(operation)


def parse_operation(raw, document_periods):
    if not isinstance(raw, str) or len(raw.encode("utf8")) > 256:
        raise ValueError("INVALID_OPERATION")
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result: raise ValueError("DUPLICATE_OPERATION_KEY")
            result[key] = value
        return result
    try:
        decoded = json.loads(raw, object_pairs_hook=unique)
    except (TypeError, json.JSONDecodeError):
        raise ValueError("INVALID_OPERATION") from None
    return validate_operation(decoded, document_periods)


def validate_task_plan(reply, facts, document_periods):
    if not isinstance(reply, dict) or set(reply) != {"questions", "search_requests"}:
        raise ValueError("INVALID_TASK_PLAN")
    questions = validate_questions(reply["questions"], facts, document_periods)
    requests = reply["search_requests"]
    # Preserve two searches and at least two reads for gap investigation.
    if not isinstance(requests, list) or len(requests) > 6:
        raise ValueError("INVALID_TASK_PLAN")
    return {"questions": questions, "search_requests": [validate_operation(r, document_periods) for r in requests]}
