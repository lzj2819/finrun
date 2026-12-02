"""Fixed 2.8 effects: independent envelope, finite repair feedback, no network."""
import json
import sys

from finrun_tools.history import strict_json
from finrun_tools.history_metrics import digest
from finrun_tools.research import REGISTRY, ResearchToolError, execute_request
from ..history_workflow import assistant_message
from ..model import AgentError, strict_object, canonical
from . import ROLES, WORKFLOW_VERSION, PROMPT_VERSION
from .tools import ResearchToolSession
from .validation import validate_node_output, ContractError
from .capacity import RESPONSE_BYTES, EFFECT_INPUT_BYTES, EFFECT_OUTPUT_BYTES

from .feedback import CODES as SAFE_REPAIR_CODES, feedback_page

def safe_feedback(value):
    # Go loads this from the trusted fixed-effect operation, never caller prose.
    if not isinstance(value,dict) or value.get('schema_version')!='research-feedback.2.8' or len(canonical(value))>16384:
        return None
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
    from .prompts import prompt_manifest
    from .catalog import catalog_for
    catalog=catalog_for(checked['planner'],session) if node=='analyst' else None
    if node=='reviewer':
        from .reviewer import review_contract_for
        catalog=review_contract_for(checked['analyst'],catalog_for(checked['planner'],session))
    if node=='interpreter':
        from .interpreter import interpretation_contract_for
        catalog=interpretation_contract_for(checked['analyst'])
    contract=prompt_manifest(node,context=session.context,catalog=catalog)
    provenance={**data['provenance'],'contract':{k:contract[k] for k in ('schema_hash','effective_schema_hash','schema_binding','schema_catalog_hash')}}
    # An invalid dispatch source is an infrastructure failure, never a paid content repair.
    if node in ('reviewer', 'interpreter'):
        source = data['review_source']
        context = source.get('context') if isinstance(source, dict) else None
        if (not isinstance(source, dict) or not isinstance(context, dict) or source.get('model_ref') != provenance.get('model_ref')
                or source.get('model_step') != provenance.get('model_step')
                or context.get('node_refs') != provenance.get('node_refs')
                or context.get('tool_refs') != provenance.get('tool_refs')):
            raise AgentError('RESEARCH_MODEL_CONTEXT_MISMATCH')
    try:
        if isinstance(data['response'], dict) and data['response'].get('finish_reason') == 'length':
            raise ContractError('RESEARCH_MODEL_TRUNCATED')
        message = assistant_message(data['response'])
        if data['response']['finish_reason'] != 'stop' or message.get('tool_calls'):
            raise AgentError('RESEARCH_MODEL_SHAPE')
        value = validate_node_output(node, strict_object(message.get('content'), max_bytes=RESPONSE_BYTES), session,
            plan=checked.get('planner'), findings=checked.get('analyst'), source=data.get('review_source'))
        if node == 'planner':
            session.prepare_requests(value)
        return {'accepted': True, 'document': value.model_dump(mode='json'), 'error_code': None,
                'repair_feedback': None, 'validation_report': None, 'repair_context':None, 'provenance': provenance}
    except (AgentError, ResearchToolError, ValueError, TypeError) as exc:
        code = getattr(exc, 'code', None)
        if code == 'RESEARCH_MODEL_CONTEXT_MISMATCH':
            raise
        context=getattr(exc,'repair_context',None)
        if context is not None:
            context={**context,'source_model_ref':data['provenance']['model_ref']}
        return {'accepted': False, 'document': None, 'repair_context':context,
            'error_code': code if code in SAFE_REPAIR_CODES else 'RESEARCH_NODE_REJECTED',
            'repair_feedback': safe_feedback(getattr(exc, 'feedback', None)), 'validation_report': getattr(exc,'validation_report',None), 'provenance': provenance}


def execute(name, request):
    keys = {'schema_version', 'tool_name', 'call_id', 'input_hash', 'analysis_input', 'report_input'}
    if (not isinstance(request, dict) or set(request) != keys or request['schema_version'] != 'research-effect.2.8'
            or request['tool_name'] != name or request['input_hash'] != digest(request['analysis_input'])):
        raise AgentError('RESEARCH_EFFECT_INPUT')
    data = request['report_input']
    binding = data['binding']
    if binding['input_hash'] != request['input_hash']:
        raise AgentError('RESEARCH_EFFECT_BINDING')
    session = ResearchToolSession.from_snapshot(request['analysis_input'], **binding)
    if name == 'research28_validate_node':
        expected = {'binding', 'node', 'response', 'documents', 'tool_results', 'provenance'}
        if data.get('node') in ('reviewer', 'interpreter'): expected.add('review_source')
        if set(data) != expected:
            raise AgentError('RESEARCH_EFFECT_INPUT')
        result = accept_node(session, data)
    elif name == 'research28_validate_candidate':
        if set(data) != {'binding', 'documents', 'tool_results', 'metadata'}:
            raise AgentError('RESEARCH_EFFECT_INPUT')
        from .reporting import candidate
        result = candidate(session, data)
    elif name.removeprefix('research28_') in REGISTRY:
        if set(data) != {'binding', 'plan', 'index'} or type(data['index']) is not int:
            raise AgentError('RESEARCH_EFFECT_INPUT')
        requests = session.prepare_requests(data['plan'])
        if not 0 <= data['index'] < len(requests):
            raise AgentError('RESEARCH_EFFECT_INDEX')
        inner = requests[data['index']]
        if name != 'research28_' + inner['tool_name']:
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
