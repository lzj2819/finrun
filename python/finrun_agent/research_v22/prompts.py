"""Bounded 2.2 request projections; every tool result is replayed before use."""
import hashlib
from pathlib import Path

from ..model import canonical, MAX_MODEL_JSON_BYTES
from ..research_validation import document_hash
from . import PROMPT_VERSION
from .contracts import NODE_MODELS
from .validation import reject, validate_plan, validate_findings, validate_review
from .semantics import semantic_catalog, comparisons
from .capacity import REQUEST_BYTES, MAX_OUTPUT_TOKENS, CONTEXT_TOKEN_ALLOWANCE

PROMPTS = Path(__file__).parent.parent / 'prompts/research-v2.2'


def selected_projection(session, refs):
    context = session.context
    cells = semantic_catalog(session._data, refs)
    dependencies, projected = {}, {}
    for ref, cell in cells.items():
        for key, value in cell['source_contexts'].items():
            if key in dependencies and dependencies[key] != value:
                reject('RESEARCH_SEMANTIC_BINDING_MISMATCH')
            dependencies[key] = value
        projected[ref] = {k: v for k, v in cell.items() if k != 'source_contexts'}
        projected[ref]['source_context_refs'] = sorted(cell['source_contexts'])
    return {'metric_catalog': {r: {'period_end': context.subjects[r].period_end,
        'value_decimal': context.subjects[r].value_decimal, 'state': context.subjects[r].state,
        'unit': context.subjects[r].unit, 'currency': context.subjects[r].currency,
        'reason': context.subjects[r].reason, 'evidence_refs': list(context.subjects[r].evidence_refs)} for r in sorted(refs)},
        'semantic_catalog': projected, 'dependency_catalog': dependencies,
        'comparison_groups': comparisons(session._data, refs)}


def encode_request(node, model, data, *, repair=False):
    request = {'model': model, 'messages': [
        {'role': 'system', 'content': prompt_text(node, repair=repair)},
        {'role': 'user', 'content': 'INPUT_DATA\n' + canonical(data).decode('utf-8')
            + '\nOUTPUT_SCHEMA\n' + canonical(NODE_MODELS[node].model_json_schema()).decode('utf-8')}],
        'response_format': {'type': 'json_object'}, 'temperature': 0, 'max_tokens': MAX_OUTPUT_TOKENS,
        'stream': False, 'extra_body': {'thinking': {'type': 'disabled'}}}
    # Bytes are a conservative admission allowance, not an exact tokenizer.
    # Context allowance includes the complete request plus reserved max output.
    if len(canonical(request)) > REQUEST_BYTES or len(canonical(request)) + MAX_OUTPUT_TOKENS > CONTEXT_TOKEN_ALLOWANCE:
        reject('RESEARCH_REQUEST_LIMIT', 'questions.required_metric_refs',
               [{'request_bytes': len(canonical(request)), 'max_request_bytes': REQUEST_BYTES}])
    return request


def analyst_capacity_check(plan, session):
    refs = {r for q in plan.questions for r in q.required_metric_refs}
    data = {'expected_binding': session.context.binding.model_dump(mode='json'),
        'expected_plan_hash': document_hash(plan), 'plan': {'questions': [q.model_dump(mode='json') for q in plan.questions]},
        **selected_projection(session, refs),
        'tool_receipts': [{'call_id': t.intent_id, 'tool_name': t.tool, 'tool_result_ref': '0' * 64} for t in plan.tool_intents]}
    request = encode_request('analyst', 'deepseek-flash', data)
    # Reserve bounded repair metadata and policy text before accepting a plan.
    if len(canonical(request)) + 20 * 1024 > REQUEST_BYTES:
        reject('RESEARCH_REQUEST_LIMIT', 'questions.required_metric_refs',
               [{'request_bytes': len(canonical(request)), 'repair_reserve_bytes': 20 * 1024,
                 'max_request_bytes': REQUEST_BYTES}])


def prompt_text(node, *, repair=False):
    if node not in NODE_MODELS:
        reject('RESEARCH_NODE_UNKNOWN')
    return '\n\n'.join((PROMPTS / (name + '.md')).read_text(encoding='utf-8').strip()
        for name in ['base', node] + (['repair'] if repair else []))


def prompt_manifest(node, *, repair=False):
    return {'prompt_version': PROMPT_VERSION, 'node': node, 'repair': repair,
        'prompt_hash': hashlib.sha256(prompt_text(node, repair=repair).encode('utf-8')).hexdigest(),
        'schema_hash': document_hash(NODE_MODELS[node].model_json_schema())}


def build_node_request(node, *, model, context, tool_session, plan=None, findings=None,
                       review=None, repair_error=None, repair_feedback=None, tool_results=None):
    if node not in NODE_MODELS or context != tool_session.context:
        reject('RESEARCH_TOOL_CONTEXT_MISMATCH')
    if not isinstance(model, str) or not 1 <= len(model) <= 128:
        reject('RESEARCH_MODEL_INVALID')
    data = {'expected_binding': context.binding.model_dump(mode='json')}
    if node == 'planner':
        if tool_results is not None:
            reject('RESEARCH_TOOL_RESULTS_UNEXPECTED')
        # The period is already in the key; omit repeated units/evidence/definitions.
        data['metric_catalog'] = {ref: {'state': s.state, 'value_decimal': s.value_decimal}
                                  for ref, s in sorted(context.subjects.items())}
        data['snapshot_context'] = {key: tool_session._data.analysis_input[key]
                                   for key in ('company', 'mapping_version', 'source_quality')}
        data['tool_registry'] = [{key: item[key] for key in ('name', 'description', 'metric_names')}
                                for item in tool_session.registry_description()]
        data['budget'] = {'max_sends': 6, 'max_active_seconds': 600,
                          'normal_sends': 3, 'writer': 'deterministic', 'planner_retries_max': 1}
    else:
        plan = validate_plan(plan, tool_session)
        # Replay all executed results even when only a subset enters a request.
        checked = tool_session.validate_results(plan, tool_results or [])
        data['plan'] = {'questions': [q.model_dump(mode='json') for q in plan.questions]}
        if node == 'analyst':
            refs = {r for q in plan.questions for r in q.required_metric_refs}
            data['expected_plan_hash'] = document_hash(plan)
            if repair_error and repair_error.code == 'RESEARCH_REVIEW_REVISION':
                prior = validate_findings(findings, tool_session, plan)
                checked_review = validate_review(review, tool_session, plan, prior)
                if checked_review.status != 'revise':
                    reject('RESEARCH_REVISION_REQUIRED')
                data['revision'] = {'findings': prior.model_dump(mode='json'),
                                    'review': checked_review.model_dump(mode='json')}
        else:
            findings = validate_findings(findings, tool_session, plan)
            data['findings'] = findings.model_dump(mode='json')
            data['expected_findings_hash'] = document_hash(findings)
            refs = {r for f in findings.facts for r in f.metric_refs}
            refs.update(r for q in findings.verification_questions for r in q.related_metric_refs)
        data.update(selected_projection(tool_session, refs))
        # Include result identities for traceability; selected semantic cells contain
        # actual dependency contexts, avoiding repeated full tool response payloads.
        data['tool_receipts'] = [{'call_id': key, 'tool_name': item['tool_name'], 'tool_result_ref': item['tool_result_ref']}
                                 for key, item in sorted(checked.items())]
    if repair_error:
        # Only fixed effects supply this bounded program-owned feedback.
        from .effects import SAFE_REPAIR_CODES, safe_feedback
        code = repair_error.code if repair_error.code in SAFE_REPAIR_CODES else 'RESEARCH_NODE_REJECTED'
        data['REPAIR_DATA'] = {'node': node, 'error_code': code,
            'feedback': safe_feedback(repair_feedback)}
    return encode_request(node, model, data, repair=repair_error is not None)
