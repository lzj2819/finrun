"""Versioned local prompt loading and pure request construction; no SDK calls."""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .research_tools import ResearchToolSession

from .model import canonical, MAX_MODEL_JSON_BYTES
from .models.research import NODE_MODELS
from .research_validation import (
    ResearchContext, ResearchContractError, document_hash, reject,
    validate_plan, validate_findings, validate_review,
)

PROMPT_VERSION = 'research-nodes.2.0'
_PROMPTS = Path(__file__).parent / 'prompts' / 'research-v2.0'


def prompt_text(node: str, *, repair: bool = False) -> str:
    if node not in NODE_MODELS:
        reject('RESEARCH_NODE_UNKNOWN')
    names = ['base', node] + (['repair'] if repair else [])
    return '\n\n'.join((_PROMPTS / (name + '.md')).read_text(encoding='utf-8').strip() for name in names)


def prompt_manifest(node: str, *, repair: bool = False) -> dict:
    schema = NODE_MODELS[node].model_json_schema() if node in NODE_MODELS else None
    content = prompt_text(node, repair=repair)
    return {'prompt_version': PROMPT_VERSION, 'node': node, 'repair': repair,
            'prompt_hash': hashlib.sha256(content.encode('utf-8')).hexdigest(),
            'schema_hash': document_hash(schema)}


def catalog(context: ResearchContext, refs=None, *, include_evidence=True) -> dict:
    selected = sorted(context.subjects if refs is None else refs)
    result = {}
    for ref in selected:
        subject = context.subjects[ref]
        value = {key: getattr(subject, key) for key in ('period_end', 'value_decimal', 'unit', 'currency', 'state', 'reason')}
        if include_evidence:
            value['evidence_refs'] = list(subject.evidence_refs)
        result[ref] = value
    return result


def build_node_request(node: str, *, model: str, context: ResearchContext,
                       plan=None, findings=None, review=None,
                       repair_error: ResearchContractError | None = None,
                       tool_session: ResearchToolSession | None = None,
                       tool_results: list[dict] | None = None) -> dict:
    if node not in NODE_MODELS:
        reject('RESEARCH_NODE_UNKNOWN')
    if not isinstance(model, str) or not model.strip() or len(model) > 128:
        reject('RESEARCH_MODEL_INVALID')
    if repair_error is not None and (not isinstance(repair_error, ResearchContractError)
                                     or not repair_error.code.startswith('RESEARCH_')
                                     or len(repair_error.code) > 80
                                     or not all(c.isupper() or c == '_' for c in repair_error.code)):
        reject('RESEARCH_REPAIR_INVALID')
    data = {'expected_binding': context.binding.model_dump(mode='json')}
    if tool_session is not None:
        from .research_tools import ResearchToolSession
        if not isinstance(tool_session, ResearchToolSession) or context != tool_session.context:
            reject('RESEARCH_TOOL_CONTEXT_MISMATCH')
    elif tool_results is not None:
        reject('RESEARCH_TOOL_SESSION_REQUIRED')
    if node == 'writer' and tool_results is not None:
        reject('RESEARCH_TOOL_RESULTS_UNEXPECTED')
    if node == 'planner':
        if tool_results is not None:
            reject('RESEARCH_TOOL_RESULTS_UNEXPECTED')
        data['metric_catalog'] = catalog(context, include_evidence=False)
        if tool_session is not None:
            data['tool_registry'] = tool_session.registry_description()
    else:
        if plan is None:
            reject('RESEARCH_PLAN_REQUIRED')
        plan = validate_plan(plan, context)
        data['plan'] = plan.model_dump(mode='json')
        if node == 'analyst':
            data['expected_plan_hash'] = document_hash(plan)
            data['metric_catalog'] = catalog(context, {ref for q in plan.questions for ref in q.required_metric_refs})
            if repair_error is not None and repair_error.code == 'RESEARCH_REVIEW_REVISION':
                if findings is None or review is None:
                    reject('RESEARCH_REVISION_REQUIRED')
                old_findings = validate_findings(findings, context, plan)
                old_review = validate_review(review, context, plan, old_findings)
                if old_review.status != 'revise':
                    reject('RESEARCH_REVISION_REQUIRED')
                data['revision'] = {'findings': old_findings.model_dump(mode='json'),
                                    'review': old_review.model_dump(mode='json')}
        else:
            if findings is None:
                reject('RESEARCH_FINDINGS_REQUIRED')
            findings = validate_findings(findings, context, plan)
            data['findings'] = findings.model_dump(mode='json')
            data['expected_findings_hash'] = document_hash(findings)
            if node == 'reviewer':
                refs = {ref for f in findings.facts for ref in f.metric_refs}
                refs.update(ref for q in findings.verification_questions for ref in q.related_metric_refs)
                data['metric_catalog'] = catalog(context, refs)
            else:
                if review is None:
                    reject('RESEARCH_REVIEW_REQUIRED')
                review = validate_review(review, context, plan, findings)
                if review.status != 'pass':
                    reject('RESEARCH_REVIEW_NOT_PASSED')
                data['review'] = review.model_dump(mode='json')
                data['expected_review_hash'] = document_hash(review)
        if tool_session is not None and node in ('analyst', 'reviewer'):
            if tool_results is None and plan.tool_intents:
                reject('RESEARCH_TOOL_RESULTS_REQUIRED')
            checked = tool_session.validate_results(plan, [] if tool_results is None else tool_results)
            data['tool_results'] = {key: {name: item[name] for name in ('tool_name', 'tool_result_ref', 'result')}
                                    for key, item in checked.items()}
    repair = repair_error is not None
    if repair:
        data['REPAIR_DATA'] = {'node': node, 'error_code': repair_error.code}
    request = {'model': model, 'messages': [
        {'role': 'system', 'content': prompt_text(node, repair=repair)},
        {'role': 'user', 'content': 'INPUT_DATA\n' + canonical(data).decode('utf-8')
         + '\nOUTPUT_SCHEMA\n' + canonical(NODE_MODELS[node].model_json_schema()).decode('utf-8')}],
        'response_format': {'type': 'json_object'}, 'temperature': 0, 'max_tokens': 4096,
        'stream': False, 'extra_body': {'thinking': {'type': 'disabled'}}}
    if len(canonical(request)) > MAX_MODEL_JSON_BYTES:
        reject('RESEARCH_REQUEST_LIMIT')
    return request
