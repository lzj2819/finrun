"""investigation-nodes.1.0：封闭选择、补查与审查请求。"""
from __future__ import annotations

import hashlib
from pathlib import Path

from ..investigation import AnalystResponse, PlanSelection, ReviewSelection
from ..model import AgentError, MAX_MODEL_REQUEST_BYTES, canonical
from ..research_validation import document_hash
from . import PROMPT_VERSION
from .cashflow import CashflowAnalystResponse, QUESTION_ID, QUESTION_TEXT, source_candidates

PROMPTS = Path(__file__).parent.parent / 'prompts' / 'investigation-v1'
MODELS = {'planner': PlanSelection, 'analyst': AnalystResponse, 'reviewer': ReviewSelection}
ANCHORED_INSTRUCTIONS = {
    'planner': '只规划 INPUT_DATA.bound_question 中的唯一固定问题，逐字复制其 question_id 和 text。'
               '复制此期间的全部 metric_refs。选择同一期冻结公告的一个 section locator，优先查现金流变动原因、现金流量表或附注。',
    'analyst': '只答唯一固定问题。从 candidate_spans 选择实际支持该方面的一条原文，逐字复制 quote 到 statement。'
               'evidence_refs 只填该选项的 ref，answered_aspect 复制 aspect，source_selection 复制 span_id、basis、scope、direction、bridge。'
               '不得改写、增补归因或跨期。cashflow_change 的同比变化不能充当 profit_divergence 的同期背离解释。'
               'company_causal 表示公司明确披露的经营解释，reconciliation 表示会计调节。'
               '没有对应原文时可请求一次补查，或输出空 claims；unresolved 草案的 source_selection 为 null。',
    'reviewer': '逐条核对 answered_aspect 与原文直接支持范围。现金流变动原因不能替代与同期合并净利润的背离解释。'
                '缺少明确归属、错用期间、错用合并范围或仅有表格数字时，拒绝或要求修改声称已有公司解释的草案。',
}


def prompt_text(node, *, anchored=False):
    base = '\n\n'.join((PROMPTS / (name + '.md')).read_text(encoding='utf-8').strip()
                       for name in ('base', node))
    return base + '\n\n' + ANCHORED_INSTRUCTIONS[node] if anchored else base


def node_schema(node, *, anchored=False):
    return (CashflowAnalystResponse if anchored and node == 'analyst' else MODELS[node]).model_json_schema()


def manifest(node, *, anchored=False):
    return {'prompt_version': PROMPT_VERSION, 'node': node,
            'prompt_hash': hashlib.sha256(prompt_text(node, anchored=anchored).encode('utf-8')).hexdigest(),
            'schema_hash': document_hash(node_schema(node, anchored=anchored))}


def build_request(state, model):
    node = state['phase']
    projection = state['input_projection']
    anchor = projection.get('report_anchor')
    contract = manifest(node, anchored=bool(anchor))
    data = {'node': node, 'input_hash': state['snapshot_hash'], 'contract': contract}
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
                'source_scope': state['retrieval']['source_scope'], 'contract': contract}
    else:
        raise ValueError('INVESTIGATION_MODEL_PHASE')
    if anchor:
        data['bound_question'] = {'question_id': QUESTION_ID, 'text': QUESTION_TEXT, 'report_period': anchor['report_period']}
        if node == 'planner':
            data['limits']['questions'] = 1
        else:
            comparison = projection.get('cashflow_comparison')
            data['candidate_spans'] = list(source_candidates(state['retrieval']['evidence'], comparison).values())
            if comparison is not None:
                data['cashflow_comparison'] = comparison
    request = {'model': model, 'messages': [
        {'role': 'system', 'content': prompt_text(node, anchored=bool(anchor))},
        {'role': 'user', 'content': 'INPUT_DATA\n' + canonical(data).decode('utf-8') +
         '\nOUTPUT_SCHEMA\n' + canonical(node_schema(node, anchored=bool(anchor))).decode('utf-8')}],
        'response_format': {'type': 'json_object'}, 'temperature': 0,
        'max_tokens': 8192 if node in ('analyst', 'reviewer') else 4096,
        'stream': False, 'extra_body': {'thinking': {'type': 'disabled'}}}
    if len(canonical(request)) > MAX_MODEL_REQUEST_BYTES:
        raise AgentError('INVESTIGATION_REQUEST_LIMIT')
    return request
