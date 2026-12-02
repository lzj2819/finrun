"""S6 validation-only pure model double: no SDK, key reads, delays or fault hooks.

Installed only in finrun-agent:s6-controlled. Production Agent source and tags
remain unchanged. Every observation copies a current validated evidence slot.
"""
from __future__ import annotations

import json

from finrun_agent import model as _model

CONTROLLED_MODEL = "controlled-s6-no-external-model"
_SUBJECTS = ("revenue_yoy", "parent_net_profit_yoy", "debt_ratio")


def _evidence(request):
    decoder = json.JSONDecoder()
    for message in reversed(request["messages"]):
        text = message.get("content")
        if message.get("role") != "user" or not isinstance(text, str):
            continue
        position = text.find("{")
        while position >= 0:
            try:
                value, consumed = decoder.raw_decode(text[position:])
            except ValueError:
                position = text.find("{", position + 1)
                continue
            if not text[position + consumed:].strip() and isinstance(value, dict):
                candidate = value.get("evidence", value)
                if isinstance(candidate, dict) and {"snapshot_id", "input_hash", "subjects"} <= set(candidate):
                    return candidate
            position = text.find("{", position + 1)
    raise _model.AgentError("CONTROLLED_EVIDENCE_MISSING")


def _init(self, config):
    self.model = config.model


async def _complete(self, request):
    evidence = _evidence(request)
    subjects = evidence["subjects"]
    selected = [subjects[key] for key in _SUBJECTS if key in subjects]
    if len(selected) != 3:
        raise _model.AgentError("CONTROLLED_SUBJECTS_MISSING")
    if "tools" in request:
        content = {"decision": "stop", "reason_code": "sufficient_evidence", "evidence_ids": [item["subject_id"] for item in selected]}
    else:
        content = {"snapshot_id": evidence["snapshot_id"], "input_hash": evidence["input_hash"], "observations": [
            {key: item[key] for key in ("subject_id", "value_decimal", "direction", "evidence_ids")} for item in selected], "hypotheses": []}
    return {"model": CONTROLLED_MODEL,
            "message": {"role": "assistant", "content": json.dumps(content, ensure_ascii=False, separators=(",", ":"))},
            "finish_reason": "stop", "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}}


async def _close(self):
    pass


_model.DeepSeekModel.__init__ = _init
_model.DeepSeekModel.complete = _complete
_model.DeepSeekModel.close = _close
