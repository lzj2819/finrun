"""冻结证据调查的固定 effect；不访问网络，不接受调用方提供的秘密或路径。"""
from __future__ import annotations

import sys

from finrun_tools.history import strict_json
from finrun_tools.history_metrics import digest
from ..history_workflow import assistant_message
from ..investigation import (AnalystResponse, EvidencePack, InvestigationError, PlanSelection,
                             ReviewSelection, _compile_claims, _filter_ocr_limitation_claims,
                             _validate_plan, parse_plan)
from ..model import AgentError, canonical, strict_object
from ..research_validation import document_hash
from . import EFFECT_SCHEMA, INPUT_SCHEMA, PROMPT_VERSION, READING_VERSION, WORKFLOW_VERSION

MAX_EFFECT_INPUT = 16 << 20
MAX_EFFECT_OUTPUT = 16 << 20
IDENTITY_KEYS = {'market', 'code', 'company', 'exchange', 'source_company_id'}
INPUT_KEYS = {'schema_version', 'snapshot', 'documents', 'manifests', 'identity', 'provenance'}


def fail(code):
    raise InvestigationError(code)


def pack_for(value):
    if not isinstance(value, dict) or set(value) != INPUT_KEYS or value.get('schema_version') != INPUT_SCHEMA:
        fail('INVESTIGATION_INPUT_CONTRACT')
    identity = value.get('identity')
    provenance = value.get('provenance')
    snapshot = value.get('snapshot')
    if (not isinstance(identity, dict) or set(identity) != IDENTITY_KEYS
            or identity.get('market') not in ('CN', 'HK', 'US')
            or any(not isinstance(identity.get(key), str) or not identity[key].strip() or len(identity[key]) > 160
                   for key in IDENTITY_KEYS - {'exchange'} )
            or not isinstance(identity.get('exchange'), str) or len(identity['exchange']) > 32):
        fail('INVESTIGATION_IDENTITY_INVALID')
    if not isinstance(provenance, dict) or provenance.get('source_mode') not in ('sample', 'online'):
        fail('INVESTIGATION_PROVENANCE_INVALID')
    if set(provenance) - {'source_mode', 'source_registry'}:
        fail('INVESTIGATION_PROVENANCE_INVALID')
    registry = provenance.get('source_registry', [])
    if not isinstance(registry, list) or len(registry) > 16:
        fail('INVESTIGATION_PROVENANCE_INVALID')
    # 来源注册表只含公开定位元数据；请求头、Cookie、授权与响应正文禁止进入。
    forbidden = {'headers', 'request_headers', 'cookie', 'cookies', 'authorization', 'response_body', 'raw_response',
                 'api_key', 'access_token', 'token', 'secret'}
    def check_registry(item):
        if isinstance(item, dict):
            if set(item) & forbidden:
                fail('INVESTIGATION_SOURCE_REGISTRY_FORBIDDEN')
            for nested in item.values():
                check_registry(nested)
        elif isinstance(item, list):
            for nested in item:
                check_registry(nested)
    check_registry(registry)
    if not isinstance(snapshot, dict):
        fail('INVESTIGATION_INPUT_CONTRACT')
    company = snapshot.get('company', {})
    if (company.get('name') != identity['company']
            or company.get('market') != identity['market'] or company.get('code') != identity['code']
            or company.get('source_company_id') != identity['source_company_id']):
        fail('INVESTIGATION_IDENTITY_MISMATCH')
    documents, manifests = value.get('documents'), value.get('manifests')
    if not isinstance(documents, list) or not isinstance(manifests, list):
        fail('DOCUMENT_SET_INVALID')
    for manifest in manifests:
        if not isinstance(manifest, dict):
            fail('DOCUMENT_SET_INVALID')
        source = manifest.get('source') or {}
        if (manifest.get('market') != identity['market'] or manifest.get('code') != identity['code']
                or manifest.get('source_company_id') != identity['source_company_id']):
            fail('INVESTIGATION_IDENTITY_MISMATCH')
        if source.get('provenance', provenance['source_mode']) != provenance['source_mode']:
            fail('INVESTIGATION_PROVENANCE_MISMATCH')
    pack = EvidencePack(snapshot, documents, manifests)
    periods = {manifest['report_period'] for manifest in manifests}
    snapshot_periods = {row.get('period_end') for row in snapshot.get('periods', []) if isinstance(row, dict)}
    if not snapshot_periods or not periods & snapshot_periods:
        fail('INVESTIGATION_PERIOD_MISMATCH')
    return pack


def projection(value):
    pack = pack_for(value)
    snapshot = value['snapshot']
    metric_refs = sorted({row['period_end'] + ':' + name
                          for row in snapshot.get('periods', []) for name in row.get('metrics', {})})
    if not metric_refs:
        fail('INVESTIGATION_METRIC_CATALOG_EMPTY')
    return {'input_hash': document_hash(value), 'evidence_hash': pack.manifest_hash,
            'identity': value['identity'], 'provenance': value['provenance'],
            'snapshot': snapshot, 'manifests': value['manifests'], 'metric_refs': metric_refs}


def response_value(response):
    if not isinstance(response, dict) or response.get('finish_reason') != 'stop':
        fail('MODEL_RESPONSE_INVALID')
    message = assistant_message(response)
    if message.get('tool_calls'):
        fail('MODEL_RESPONSE_INVALID')
    return strict_object(message.get('content'), max_bytes=2 << 20)


def retrieval(value, plan, analyst=None, previous=None):
    pack = pack_for(value)
    checked = parse_plan(plan)
    for question in checked.questions:
        pack.collect(question)
    if analyst is not None:
        response = AnalystResponse.model_validate(analyst)
        if response.action != 'search_more' or response.search is None or response.claims:
            fail('FOLLOWUP_SEARCH_INVALID')
        questions = {question.question_id: question for question in checked.questions}
        if response.search.question_id not in questions:
            fail('FOLLOWUP_SEARCH_INVALID')
        pack.collect(response.search, questions[response.search.question_id].document_sha256)
    result = {'read_refs': sorted(pack.read_refs()), 'evidence': pack.view(),
              'tool_ledger': pack.ledger(), 'evidence_coverage': pack.coverage(),
              'source_scope': [manifest.get('coverage', {}) for manifest in value['manifests']],
              'followup': analyst is not None}
    if previous is not None:
        if previous.get('followup') is not False or not set(previous.get('read_refs', [])) <= set(result['read_refs']):
            fail('RETRIEVAL_CHAIN_INVALID')
        result['initial_read_refs'] = list(previous['read_refs'])
    else:
        result['initial_read_refs'] = list(result['read_refs'])
    return result


def accept_node(value, data):
    node = data['node']
    response = response_value(data['response'])
    input_hash = document_hash(value)
    if node == 'planner':
        pack = pack_for(value)
        metric_refs = {row['period_end'] + ':' + name
                       for row in value['snapshot'].get('periods', []) for name in row.get('metrics', {})}
        document = _validate_plan(response, input_hash, pack.manifest_hash, metric_refs,
                                  value['manifests']).model_dump(mode='json')
    elif node == 'analyst':
        plan = parse_plan(data['plan'])
        current = data['retrieval']
        checked = AnalystResponse.model_validate(response)
        if checked.input_hash != input_hash:
            fail('ANALYST_BINDING_MISMATCH')
        if checked.action == 'search_more':
            if data.get('correction_state') != 'initial' or checked.claims or checked.search is None:
                fail('FOLLOWUP_SEARCH_INVALID')
            if checked.search.question_id not in {question.question_id for question in plan.questions}:
                fail('FOLLOWUP_SEARCH_INVALID')
            claims = []
        else:
            if checked.action != 'final' or checked.search is not None:
                fail('ANALYST_FINAL_REQUIRED')
            claims = _compile_claims(checked, input_hash, {q.question_id: q for q in plan.questions},
                                     set(current['read_refs']), pack_for(value).periods)
        document = {'response': checked.model_dump(mode='json'), 'claims': claims}
    elif node == 'reviewer':
        claims = data['claims']
        checked = ReviewSelection.model_validate(response)
        claims_hash = document_hash(claims)
        if checked.claims_hash != claims_hash:
            fail('REVIEW_BINDING_MISMATCH')
        ids = [decision.claim_id for decision in checked.decisions]
        if len(ids) != len(set(ids)) or set(ids) != {claim['claim_id'] for claim in claims}:
            fail('REVIEW_COVERAGE_INVALID')
        document = {'claims_hash': claims_hash,
                    'decisions': [decision.model_dump(mode='json') for decision in checked.decisions]}
    else:
        fail('INVESTIGATION_NODE_UNKNOWN')
    return {'accepted': True, 'document': document, 'provenance': data['provenance']}


def candidate(value, data):
    """仅从 Go 取回的节点文档、检索结果与 operation 元数据生成报告。"""
    plan = parse_plan(data['plan'])
    claims = data['claims']
    decisions = data['decisions']
    retrieval_result = data['retrieval']
    metadata = data['metadata']
    if metadata.get('workflow_version') != WORKFLOW_VERSION or metadata.get('prompt_version') != PROMPT_VERSION:
        fail('INVESTIGATION_VERSION_MISMATCH')
    if metadata.get('input_hash') != document_hash(value):
        fail('INVESTIGATION_INPUT_MISMATCH')
    review_fallbacks = []
    if data.get('revision_budget_exhausted'):
        fallback_ids = {row['claim_id'] for row in decisions if row['decision'] == 'revise'}
        decisions = [dict(row, decision='reject', reason_code='unsupported_or_incomplete')
                     if row['claim_id'] in fallback_ids else row for row in decisions]
        review_fallbacks = [{'claim_id': claim_id, 'reason': 'revision_budget_exhausted_reject'}
                            for claim_id in sorted(fallback_ids)]
    if any(row['decision'] == 'revise' for row in decisions):
        fail('REVIEW_EXHAUSTED')
    accepted = {row['claim_id'] for row in decisions if row['decision'] == 'accept'}
    kept, program_rejections = _filter_ocr_limitation_claims(claims, retrieval_result['evidence'], 'live_evaluation')
    kept = [claim for claim in kept if claim['claim_id'] in accepted and claim['claim_type'] != 'unresolved']
    answered = {claim['question_id'] for claim in kept}
    questions = [{'question_id': question.question_id, 'text': question.text,
                  'status': 'answered' if question.question_id in answered else 'unresolved'}
                 for question in plan.questions]
    unresolved = [{'question_id': question.question_id, 'text': question.text,
                   'reason': 'no_accepted_evidence_supported_answer'}
                  for question in plan.questions if question.question_id not in answered]
    report = {'schema_version': 'investigation-report.1', 'model_mode': metadata['model_mode'],
              'input_hash': metadata['input_hash'], 'evidence_manifest_hash': pack_for(value).manifest_hash,
              'status': 'succeeded' if kept else 'unresolved', 'questions': questions,
              'claims': kept, 'unresolved': unresolved,
              'evidence_coverage': retrieval_result['evidence_coverage'],
              'tool_ledger': retrieval_result['tool_ledger'], 'model_steps': metadata['model_steps'],
              'model_calls': metadata['model_calls'], 'identity': value['identity'],
              'provenance': value['provenance'], 'workflow_version': WORKFLOW_VERSION,
              'prompt_version': PROMPT_VERSION, 'reading': {'schema_version': READING_VERSION},
              'node_refs': metadata['node_refs'], 'retrieval_refs': metadata['retrieval_refs'],
              'review_fallbacks': review_fallbacks, 'program_rejections': program_rejections,
              'metadata': metadata}
    report['content_hash'] = document_hash(report)
    lines = ['# 冻结证据调查报告', '', f"公司：{value['identity']['company']}",
             f"状态：{'形成有证据支持的发现' if kept else '未形成可接受结论'}",
             f"模型发送：{metadata['model_calls']} / 5", '', '## 调查问题']
    lines += [f"- {row['text']}（{'已回答' if row['status'] == 'answered' else '未解决'}）" for row in questions]
    lines += ['', '## 已接受发现']
    if kept:
        for claim in kept:
            lines += [f"- {claim['statement']}", f"  - 证据：{', '.join(claim['evidence_refs'])}"]
            lines += [f"  - 边界：{item}" for item in claim['limitations']]
    else:
        lines.append('- 无。未解决不补写为事实。')
    lines += ['', '## 未解决项'] + [f"- {row['text']}：{row['reason']}" for row in unresolved]
    lines += ['', '## 证据与运行边界', f"- 证据 manifest：{report['evidence_manifest_hash']}",
              f"- 报告内容 hash：{report['content_hash']}",
              '- 本报告仅使用冻结公告与程序实读证据，不构成投资建议。']
    return {'report': report, 'markdown': '\n'.join(lines) + '\n'}


def execute(name, request):
    keys = {'schema_version', 'tool_name', 'call_id', 'input_hash', 'analysis_input', 'report_input'}
    if (not isinstance(request, dict) or set(request) != keys or request.get('schema_version') != EFFECT_SCHEMA
            or request.get('tool_name') != name or request.get('input_hash') != document_hash(request.get('analysis_input'))):
        raise AgentError('INVESTIGATION_EFFECT_INPUT')
    value, data = request['analysis_input'], request['report_input']
    if not isinstance(data, dict):
        raise AgentError('INVESTIGATION_EFFECT_INPUT')
    if name == 'investigation_validate_input':
        if data:
            raise AgentError('INVESTIGATION_EFFECT_INPUT')
        result = projection(value)
    elif name == 'investigation_retrieve':
        result = retrieval(value, data['plan'], data.get('analyst'), data.get('previous'))
    elif name == 'investigation_validate_node':
        result = accept_node(value, data)
    elif name == 'investigation_validate_candidate':
        result = candidate(value, data)
    else:
        raise AgentError('INVESTIGATION_EFFECT_UNKNOWN')
    return {key: request[key] for key in ('schema_version', 'tool_name', 'call_id', 'input_hash')} | {'status': 'ok', 'result': result}


def main():
    try:
        raw = sys.stdin.buffer.readline(MAX_EFFECT_INPUT + 1)
        if len(raw) > MAX_EFFECT_INPUT or not raw.endswith(b'\n'):
            raise AgentError('INVESTIGATION_EFFECT_INPUT')
        encoded = canonical(execute(sys.argv[1], strict_json(raw))) + b'\n'
        if len(encoded) > MAX_EFFECT_OUTPUT:
            raise AgentError('INVESTIGATION_EFFECT_LIMIT')
        sys.stdout.buffer.write(encoded)
        return 0
    except Exception as exc:
        code = getattr(exc, 'code', 'INVESTIGATION_' + type(exc).__name__.upper())
        if isinstance(exc, KeyError) and exc.args and isinstance(exc.args[0], str):
            code = 'INVESTIGATION_MISSING_' + exc.args[0].upper()
        if not isinstance(code, str) or not code or len(code) > 64 or any(c not in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_' for c in code):
            code = 'INVESTIGATION_EFFECT_REJECTED'
        sys.stderr.write(canonical({'component': 'investigation-effect', 'error_code': code}).decode('utf-8') + '\n')
        sys.stdout.write(canonical({'status': 'error', 'error': {'code': code, 'message': 'Fixed investigation validation failed'}}).decode('utf-8') + '\n')
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
