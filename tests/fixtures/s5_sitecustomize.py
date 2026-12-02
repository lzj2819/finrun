"""Explicit S5-only validation overlay: pure model double and three crash gaps.

This file is never copied into the production Agent image. The controlled-image
builder installs it as sitecustomize.py only in labelled validation derivatives.
"""
from __future__ import annotations

import asyncio
import json
import sys

from finrun_agent import model as _model
from finrun_agent import workflow as _workflow

PROFILE = "__FINRUN_PROFILE__"
CONTROLLED_MODEL = "controlled-s5-no-external-model"
_held = False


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
    # The validation process does not construct an SDK/client or inspect a key.
    self.model = config.model


async def _complete(self, request):
    evidence = _evidence(request)
    subjects = evidence["subjects"]
    selected = [subjects[key] for key in sorted(subjects)[:3]]
    if not selected:
        raise _model.AgentError("CONTROLLED_SUBJECTS_MISSING")
    if "tools" in request:
        content = {"decision": "stop", "reason_code": "sufficient_evidence", "evidence_ids": [item["subject_id"] for item in selected]}
    else:
        content = {"snapshot_id": evidence["snapshot_id"], "input_hash": evidence["input_hash"], "observations": [
            {key: item[key] for key in ("subject_id", "value_decimal", "direction", "evidence_ids")} for item in selected], "hypotheses": []}
    return {"model": CONTROLLED_MODEL, "message": {"role": "assistant", "content": json.dumps(content, ensure_ascii=False, separators=(",", ":"))},
            "finish_reason": "stop", "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}}


async def _close(self):
    pass


def _epoch(context):
    return getattr(getattr(context.client, "_bootstrap", None), "epoch", 0)


async def _hold(context, profile):
    global _held
    if PROFILE == profile and _epoch(context) == 1 and not _held:
        _held = True
        sys.stderr.write(json.dumps({"component": "controlled-agent", "event": "fault_window", "profile": PROFILE, "epoch": 1}) + "\n")
        sys.stderr.flush()
        await asyncio.sleep(60)


_original_model = _workflow.gated_model
async def _gated_model(state, context, step, hashed, request):
    result = await _original_model(state, context, step, hashed, request)
    if step == "decide_1":
        await _hold(context, "model_saved")
    return result


_original_action = _workflow.AttemptContext.action
async def _action(self, name, payload, step_id, input_hash):
    result = await _original_action(self, name, payload, step_id, input_hash)
    if name == "propose":
        await _hold(self, "candidate_saved")
    return result


_original_run = _workflow.run_workflow
async def _run(graph, context, run_id):
    result = await _original_run(graph, context, run_id)
    await _hold(context, "graph_done")
    return result


_model.DeepSeekModel.__init__ = _init
_model.DeepSeekModel.complete = _complete
_model.DeepSeekModel.close = _close
_workflow.gated_model = _gated_model
_workflow.AttemptContext.action = _action
_workflow.run_workflow = _run
