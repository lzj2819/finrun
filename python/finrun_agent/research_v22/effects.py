"""Fixed 2.2 effects: independent envelope, finite repair feedback, no network."""
import json
import sys

from finrun_tools.history import strict_json
from finrun_tools.history_metrics import digest
from finrun_tools.research import REGISTRY, ResearchToolError, execute_request
from ..history_workflow import assistant_message
from ..model import AgentError, strict_object, canonical
from ..research_effects import SAFE_REPAIR_CODES as OLD_CODES
from . import ROLES, WORKFLOW_VERSION, PROMPT_VERSION
from .tools import ResearchToolSession
from .validation import validate_node_output, ContractError
from .capacity import RESPONSE_BYTES, EFFECT_INPUT_BYTES, EFFECT_OUTPUT_BYTES

SAFE_REPAIR_CODES = OLD_CODES | frozenset({
    'RESEARCH_REQUEST_LIMIT', 'RESEARCH_MODEL_TRUNCATED', 'RESEARCH_MODEL_SHAPE',
    'RESEARCH_METRIC_UNKNOWN', 'RESEARCH_QUESTION_UNKNOWN', 'RESEARCH_TOOL_REFERENCE_LIMIT',
    'RESEARCH_TOOL_METRIC_SCOPE', 'RESEARCH_SEMANTIC_BINDING_MISMATCH',
    'RESEARCH_INTERPRETATION_USAGE', 'RESEARCH_FORMULA_PROSE_FORBIDDEN',
    'RESEARCH_INTERPRETATION_TEXT_REQUIRED', 'RESEARCH_SINGLE_PERIOD_SCOPE',
    'RESEARCH_COMPARISON_INCOMPARABLE', 'RESEARCH_REVIEW_CHECKS_INCOMPLETE',
    'RESEARCH_REVIEW_BINDING_MISMATCH', 'RESEARCH_REVIEW_COMPARABILITY_SCOPE',
    'RESEARCH_REVIEW_CHECK_CONTRADICTION', 'RESEARCH_REVIEW_REVISION',
})
FEEDBACK_PATHS = frozenset({'document', 'schema_version', 'binding', 'questions', 'tool_choices',
    'stop_conditions', 'plan_hash', 'facts', 'interpretations', 'verification_questions', 'findings_hash',
    'status', 'issues', 'accepted_claim_ids', 'accepted_interpretation_ids', 'accepted_question_ids',
    'interpretation_checks', 'questions.required_metric_refs', 'tool_choices.question_ids',
    'tool_choices.tool', 'interpretations.metric_bindings', 'interpretations.usage',
    'interpretations.text', 'interpretations.limitations', 'interpretations.supports_claim_ids',
    'interpretation_checks.metric_bindings', 'interpretation_checks.comparability'})


def safe_feedback(value):
    if (not isinstance(value, dict) or set(value) != {'path', 'allowed'}
            or value['path'] not in FEEDBACK_PATHS or not isinstance(value['allowed'], list)
            or len(value['allowed']) > 312 or len(canonical(value)) > 16384):
        return {'path': 'document', 'allowed': []}
    # Callers can only pass the fixed effect result, loaded by Go from its ledger.
    return value


def validated_documents(session, documents):
    if not isinstance(documents, dict) or set(documents) - set(ROLES):
        raise AgentError('RESEARCH_PARENTS_INVALID')
    checked = {}
    for node in ROLES:
        if node in documents:
            checked[node] = validate_node_output(node, documents[node], session,
                plan=checked.get('planner'), findings=checked.get('analyst'), compiled=True)
    return checked


def accept_node(session, data):
    node = data['node']
    required = set(ROLES[:ROLES.index(node)]) if node in ROLES else None
    if required is None or set(data['documents']) != required:
        raise AgentError('RESEARCH_PARENTS_INVALID')
    checked = validated_documents(session, data['documents'])
    if node in ('analyst', 'reviewer'):
        session.validate_results(checked['planner'], data['tool_results'])
    try:
        if isinstance(data['response'], dict) and data['response'].get('finish_reason') == 'length':
            raise ContractError('RESEARCH_MODEL_TRUNCATED')
        message = assistant_message(data['response'])
        if data['response']['finish_reason'] != 'stop' or message.get('tool_calls'):
            raise AgentError('RESEARCH_MODEL_SHAPE')
        value = validate_node_output(node, strict_object(message.get('content'), max_bytes=RESPONSE_BYTES), session,
            plan=checked.get('planner'), findings=checked.get('analyst'))
        if node == 'planner':
            session.prepare_requests(value)
        return {'accepted': True, 'document': value.model_dump(mode='json'), 'error_code': None,
                'repair_feedback': None, 'provenance': data['provenance']}
    except (AgentError, ResearchToolError, ValueError, TypeError) as exc:
        code = getattr(exc, 'code', None)
        return {'accepted': False, 'document': None,
            'error_code': code if code in SAFE_REPAIR_CODES else 'RESEARCH_NODE_REJECTED',
            'repair_feedback': safe_feedback(getattr(exc, 'feedback', None)), 'provenance': data['provenance']}


def execute(name, request):
    keys = {'schema_version', 'tool_name', 'call_id', 'input_hash', 'analysis_input', 'report_input'}
    if (not isinstance(request, dict) or set(request) != keys or request['schema_version'] != 'research-effect.2.2'
            or request['tool_name'] != name or request['input_hash'] != digest(request['analysis_input'])):
        raise AgentError('RESEARCH_EFFECT_INPUT')
    data = request['report_input']
    binding = data['binding']
    if binding['input_hash'] != request['input_hash']:
        raise AgentError('RESEARCH_EFFECT_BINDING')
    session = ResearchToolSession.from_snapshot(request['analysis_input'], **binding)
    if name == 'research22_validate_node':
        if set(data) != {'binding', 'node', 'response', 'documents', 'tool_results', 'provenance'}:
            raise AgentError('RESEARCH_EFFECT_INPUT')
        result = accept_node(session, data)
    elif name == 'research22_validate_candidate':
        if set(data) != {'binding', 'documents', 'tool_results', 'metadata'}:
            raise AgentError('RESEARCH_EFFECT_INPUT')
        from .reporting import candidate
        result = candidate(session, data)
    elif name.removeprefix('research22_') in REGISTRY:
        if set(data) != {'binding', 'plan', 'index'} or type(data['index']) is not int:
            raise AgentError('RESEARCH_EFFECT_INPUT')
        requests = session.prepare_requests(data['plan'])
        if not 0 <= data['index'] < len(requests):
            raise AgentError('RESEARCH_EFFECT_INDEX')
        inner = requests[data['index']]
        if name != 'research22_' + inner['tool_name']:
            raise AgentError('RESEARCH_EFFECT_TOOL')
        result = execute_request(inner['tool_name'], inner)
    else:
        raise AgentError('RESEARCH_EFFECT_UNKNOWN')
    return {key: request[key] for key in ('schema_version', 'tool_name', 'call_id', 'input_hash')} | {'status': 'ok', 'result': result}


def main():
    try:
        raw = sys.stdin.buffer.readline(EFFECT_INPUT_BYTES + 1)
        if len(raw) > EFFECT_INPUT_BYTES or not raw.endswith(b'\n'):
            raise AgentError('RESEARCH_EFFECT_INPUT')
        encoded = canonical(execute(sys.argv[1], strict_json(raw))) + b'\n'
        if len(encoded) > EFFECT_OUTPUT_BYTES:
            raise AgentError('RESEARCH_EFFECT_LIMIT')
        sys.stdout.buffer.write(encoded)
        return 0
    except Exception:
        sys.stdout.write('{"status":"error","error":{"code":"RESEARCH_EFFECT_REJECTED","message":"Fixed research validation failed"}}\n')
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
