"""investigation-nodes.1.0：封闭选择、补查与审查请求。"""
from __future__ import annotations

import hashlib
from pathlib import Path

from ..investigation import AnalystResponse, PlanSelection, ReviewSelection
from ..model import canonical
from ..research_validation import document_hash
from . import PROMPT_VERSION

PROMPTS = Path(__file__).parent.parent / 'prompts' / 'investigation-v1'
MODELS = {'planner': PlanSelection, 'analyst': AnalystResponse, 'reviewer': ReviewSelection}


def prompt_text(node):
    return '\n\n'.join((PROMPTS / (name + '.md')).read_text(encoding='utf-8').strip()
                       for name in ('base', node))


def node_schema(node):
    return MODELS[node].model_json_schema()


def manifest(node):
    return {'prompt_version': PROMPT_VERSION, 'node': node,
            'prompt_hash': hashlib.sha256(prompt_text(node).encode('utf-8')).hexdigest(),
            'schema_hash': document_hash(node_schema(node))}


def build_request(state, model):
    node = state['phase']
    projection = state['input_projection']
    data = {'node': node, 'input_hash': state['snapshot_hash'], 'contract': manifest(node)}
    if node == 'planner':
        data.update(evidence_hash=projection['evidence_hash'], metric_refs=projection['metric_refs'],
                    documents=projection['manifests'], identity=projection['identity'],
                    provenance=projection['provenance'], limits={'questions': 2, 'max_sends': 5, 'active_seconds': 900})
    elif node == 'analyst':
        data.update(questions=state['documents']['planner']['questions'],
                    evidence=state['retrieval']['evidence'],
                    evidence_coverage=state['retrieval']['evidence_coverage'],
                    source_scope=state['retrieval']['source_scope'],
                    correction_state=state.get('correction_state') or 'initial')
        if state.get('revision_feedback'):
            data['revision_feedback'] = state['revision_feedback']
            data['previous_claims'] = state['claims']
    elif node == 'reviewer':
        data = {'node': node, 'claims': state['claims'], 'claims_hash': document_hash(state['claims']),
                'evidence': state['retrieval']['evidence'],
                'evidence_coverage': state['retrieval']['evidence_coverage'],
                'source_scope': state['retrieval']['source_scope'], 'contract': manifest(node)}
    else:
        raise ValueError('INVESTIGATION_MODEL_PHASE')
    request = {'model': model, 'messages': [
        {'role': 'system', 'content': prompt_text(node)},
        {'role': 'user', 'content': 'INPUT_DATA\n' + canonical(data).decode('utf-8') +
         '\nOUTPUT_SCHEMA\n' + canonical(node_schema(node)).decode('utf-8')}],
        'response_format': {'type': 'json_object'}, 'temperature': 0,
        'max_tokens': 8192 if node in ('analyst', 'reviewer') else 4096,
        'stream': False, 'extra_body': {'thinking': {'type': 'disabled'}}}
    if len(canonical(request)) > 12 << 20:
        raise ValueError('INVESTIGATION_REQUEST_LIMIT')
    return request
