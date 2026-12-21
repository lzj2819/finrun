"""冻结证据调查的固定 effect；不访问网络，不接受调用方提供的秘密或路径。"""
from __future__ import annotations

import sys
import re

from finrun_tools.history import strict_json
from finrun_tools.history_metrics import digest
from ..history_workflow import assistant_message
from ..investigation import (AnalystResponse, EvidencePack, InvestigationError, PlanSelection,
                             ReviewSelection, _compile_claims, _filter_ocr_limitation_claims,
                             _validate_plan, parse_plan)
from ..model import AgentError, MAX_MODEL_RESPONSE_BYTES, canonical, strict_object
from ..research_validation import document_hash
from . import EFFECT_SCHEMA, INPUT_SCHEMA, PROMPT_VERSION, READING_VERSION, WORKFLOW_VERSION
from . import cashflow
from .report_scope import COVERAGE_REASON_LABELS, compact_pages, coverage_reasons, validate_prepared_pages

MAX_EFFECT_INPUT = 16 << 20
MAX_EFFECT_OUTPUT = 16 << 20
IDENTITY_KEYS = {'market', 'code', 'company', 'exchange', 'source_company_id'}
INPUT_KEYS = {'schema_version', 'snapshot', 'documents', 'manifests', 'identity', 'provenance'}


def fail(code):
    raise InvestigationError(code)


def pack_for(value):
    if (not isinstance(value, dict) or set(value) - {'report_anchor'} != INPUT_KEYS
            or value.get('schema_version') != INPUT_SCHEMA):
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
    for index, manifest in enumerate(manifests):
        if not isinstance(manifest, dict):
            fail('DOCUMENT_SET_INVALID')
        source = manifest.get('source') or {}
        if (manifest.get('market') != identity['market'] or manifest.get('code') != identity['code']
                or manifest.get('source_company_id') != identity['source_company_id']):
            fail('INVESTIGATION_IDENTITY_MISMATCH')
        if source.get('provenance', provenance['source_mode']) != provenance['source_mode']:
            fail('INVESTIGATION_PROVENANCE_MISMATCH')
        if index < len(documents) and isinstance(documents[index], dict):
            validate_prepared_pages(documents[index], manifest)
    pack = EvidencePack(snapshot, documents, manifests)
    periods = {manifest['report_period'] for manifest in manifests}
    snapshot_periods = {row.get('period_end') for row in snapshot.get('periods', []) if isinstance(row, dict)}
    if not snapshot_periods or not periods & snapshot_periods:
        fail('INVESTIGATION_PERIOD_MISMATCH')
    if cashflow.validate_anchor(value, snapshot_periods, periods):
        cashflow.cashflow_comparison(value)
    return pack


def projection(value):
    pack = pack_for(value)
    snapshot = value['snapshot']
    metric_refs = sorted({row['period_end'] + ':' + name
                          for row in snapshot.get('periods', []) for name in row.get('metrics', {})})
    if not metric_refs:
        fail('INVESTIGATION_METRIC_CATALOG_EMPTY')
    result = {'input_hash': document_hash(value), 'evidence_hash': pack.manifest_hash,
              'identity': value['identity'], 'provenance': value['provenance'],
              'snapshot': snapshot, 'manifests': value['manifests'], 'metric_refs': metric_refs}
    if 'report_anchor' in value:
        documents, metric_refs = cashflow.plan_context(value)
        result.update(report_anchor=value['report_anchor'], manifests=documents, metric_refs=sorted(metric_refs))
        comparison = cashflow.cashflow_comparison(value)
        if comparison is not None:
            result['cashflow_comparison'] = comparison
    return result


def response_value(response):
    if not isinstance(response, dict) or response.get('finish_reason') != 'stop':
        fail('MODEL_RESPONSE_INVALID')
    message = assistant_message(response)
    if message.get('tool_calls'):
        fail('MODEL_RESPONSE_INVALID')
    return strict_object(message.get('content'), max_bytes=MAX_MODEL_RESPONSE_BYTES)


def checked_plan(value, plan, pack):
    if 'report_anchor' in value:
        documents, metric_refs = cashflow.plan_context(value)
        checked = _validate_plan(plan, document_hash(value), pack.manifest_hash, metric_refs, documents)
        if len(checked.questions) != 1:
            fail('INVESTIGATION_REPORT_QUESTION_MISMATCH')
        cashflow.validate_question(checked.questions[0], documents, metric_refs)
        return checked
    metric_refs = {row['period_end'] + ':' + name
                   for row in value['snapshot'].get('periods', []) for name in row.get('metrics', {})}
    return _validate_plan(plan, document_hash(value), pack.manifest_hash, metric_refs, value['manifests'])


def retrieval(value, plan, analyst=None, previous=None):
    pack = pack_for(value)
    anchored = 'report_anchor' in value
    checked = checked_plan(value, plan, pack) if anchored else parse_plan(plan)
    question_read_refs = {}
    for question in checked.questions:
        if anchored:
            question_read_refs[question.question_id] = cashflow.question_reads(pack, question)
        else:
            pack.collect(question)
    initial_refs = sorted(pack.read_refs())
    if analyst is not None:
        response_model = cashflow.CashflowAnalystResponse if anchored else AnalystResponse
        response = response_model.model_validate(analyst)
        if response.action != 'search_more' or response.search is None or response.claims:
            fail('FOLLOWUP_SEARCH_INVALID')
        questions = {question.question_id: question for question in checked.questions}
        if response.search.question_id not in questions:
            fail('FOLLOWUP_SEARCH_INVALID')
        question = questions[response.search.question_id]
        if anchored:
            if response.input_hash != document_hash(value) or previous is None or previous.get('read_refs') != initial_refs:
                fail('RETRIEVAL_CHAIN_INVALID')
            cashflow.validate_followup(question, response.search, cashflow.plan_context(value)[0])
            question_read_refs[question.question_id].update(cashflow.question_reads(pack, response.search, question.document_sha256))
        else:
            pack.collect(response.search, question.document_sha256)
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
    if anchored:
        result['question_read_refs'] = {key: sorted(refs) for key, refs in question_read_refs.items()}
    return result


def accept_node(value, data):
    node = data['node']
    response = response_value(data['response'])
    input_hash = document_hash(value)
    anchor = value.get('report_anchor')
    if node == 'planner':
        document = checked_plan(value, response, pack_for(value)).model_dump(mode='json')
    elif node == 'analyst':
        pack = pack_for(value)
        plan = checked_plan(value, data['plan'], pack) if anchor else parse_plan(data['plan'])
        current = data['retrieval']
        response_model = cashflow.CashflowAnalystResponse if anchor else AnalystResponse
        checked = response_model.model_validate(response)
        if checked.input_hash != input_hash:
            fail('ANALYST_BINDING_MISMATCH')
        if checked.action == 'search_more':
            if data.get('correction_state') != 'initial' or checked.claims or checked.search is None:
                fail('FOLLOWUP_SEARCH_INVALID')
            if checked.search.question_id not in {question.question_id for question in plan.questions}:
                fail('FOLLOWUP_SEARCH_INVALID')
            if anchor:
                cashflow.validate_followup(plan.questions[0], checked.search, cashflow.plan_context(value)[0])
            claims = []
        else:
            if checked.action != 'final' or checked.search is not None:
                fail('ANALYST_FINAL_REQUIRED')
            if anchor:
                drafts = [claim.model_dump(mode='json') for claim in checked.claims]
                cashflow.validate_claim_scope(drafts, plan.questions[0], current, anchor['report_period'])
                claims = cashflow.compile_cashflow_claims(checked, pack.periods)
            else:
                claims = _compile_claims(checked, input_hash, {q.question_id: q for q in plan.questions},
                                         set(current['read_refs']), pack.periods)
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
    pack = pack_for(value)
    anchor = value.get('report_anchor')
    plan = checked_plan(value, data['plan'], pack) if anchor else parse_plan(data['plan'])
    claims = data['claims']
    decisions = data['decisions']
    retrieval_result = data['retrieval']
    metadata = data['metadata']
    if metadata.get('workflow_version') != WORKFLOW_VERSION or metadata.get('prompt_version') != PROMPT_VERSION:
        fail('INVESTIGATION_VERSION_MISMATCH')
    if metadata.get('input_hash') != document_hash(value):
        fail('INVESTIGATION_INPUT_MISMATCH')
    if anchor:
        mode = metadata.get('model_mode')
        if mode not in ('mock', 'live') or mode == 'live' and value['provenance']['source_mode'] != 'online':
            fail('INVESTIGATION_REPORT_MODEL_PROVENANCE')
        cashflow.validate_claim_scope(claims, plan.questions[0], retrieval_result, anchor['report_period'])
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
    if anchor:
        comparison = cashflow.cashflow_comparison(value)
        kept, rejected = cashflow.filter_cashflow_explanations(kept, retrieval_result['evidence'], comparison)
        program_rejections += rejected
    answered = {claim['question_id'] for claim in kept}
    questions = [{'question_id': question.question_id, 'text': question.text,
                  'status': 'answered' if question.question_id in answered else 'unresolved'}
                 for question in plan.questions]
    unresolved = [{'question_id': question.question_id, 'text': question.text,
                   'reason': 'no_accepted_evidence_supported_answer'}
                  for question in plan.questions if question.question_id not in answered]
    report = {'schema_version': 'investigation-report.1', 'model_mode': metadata['model_mode'],
              'input_hash': metadata['input_hash'], 'evidence_manifest_hash': pack.manifest_hash,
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
    if anchor:
        coverage = cashflow.coverage(kept)
        source_scope = cashflow.source_scope(plan.questions[0], value['manifests'], retrieval_result['tool_ledger'],
                                             retrieval_result['evidence'], kept)
        answers = sum(coverage.values())
        question = questions[0]
        question.update(coverage=coverage, status=('answered' if answers == len(coverage) else
                                                  'partially_answered' if answers else 'unresolved'),
                        coverage_reasons=coverage_reasons(coverage, sum(scope['read_block_count'] for scope in source_scope),
                                                          claims, decisions, program_rejections))
        if question['status'] != 'answered':
            unresolved[:] = [{'question_id': question['question_id'], 'text': question['text'],
                              'reason': 'no_accepted_evidence_supported_answer'}]
        report.update(schema_version=cashflow.REPORT_VERSION, reading={'schema_version': cashflow.READING_VERSION},
                      report_anchor=anchor, cashflow_facts=cashflow.financial_facts(value),
                      evidence_index=cashflow.evidence_index(value['manifests'], retrieval_result['evidence'], kept),
                      source_scope=source_scope,
                      status='succeeded' if answers else 'unresolved')
        if comparison is not None:
            report['cashflow_comparison'] = comparison
    report['content_hash'] = document_hash(report)
    lines = ['# 冻结证据调查报告', '', f"公司：{value['identity']['company']}",
             f"状态：{'形成有证据支持的发现' if report['status'] == 'succeeded' else '未形成可接受结论'}",
             f"模型发送：{metadata['model_calls']} / 5", '', '## 调查问题']
    status_labels = {'answered': '已回答', 'partially_answered': '部分回答', 'unresolved': '未解决'}
    lines += [f"- {row['text']}（{status_labels[row['status']]}）" for row in questions]
    if anchor:
        aspect_labels = {'cashflow_change': '经营活动净现金流的变化', 'profit_divergence': '与同期合并净利润的背离'}
        lines += [f"  - {aspect_labels[aspect]}：{'已有披露解释' if covered else '未找到足够解释'}"
                  for aspect, covered in questions[0]['coverage'].items()]
        lines += ['', '## 母报告财务事实', '']
        metric_labels = {'net_profit': '合并净利润', 'operating_cash_flow': '经营活动净现金流'}
        for key, fact in report['cashflow_facts'].items():
            amount = '无法确认' if fact['value_decimal'] is None else f"{fact['value_decimal']} {fact['currency']}（原币金额）"
            interval = f"{fact['period_start']} 至 {fact['period_end']}" if fact['period_start'] else fact['period_end']
            lines.append(f"- {metric_labels[key]}：{amount}，期间 {interval}。")
        if comparison is not None:
            previous = comparison['previous']
            lines.append(f"- 可比上年同期经营活动净现金流：{previous['value_decimal']} {previous['currency']}，"
                         f"期间 {previous['period_start']} 至 {previous['period_end']}。")
            lines.append(f"- 经营活动净现金流同比变动（程序计算）：{comparison['delta_decimal']} {previous['currency']}。")
    lines += ['', '## 已接受发现']
    if kept:
        for claim in kept:
            statement = markdown_text(claim['statement']) if anchor else claim['statement']
            lines.append(f"- {statement}")
            if anchor:
                for ref in claim['evidence_refs']:
                    card = report['evidence_index'][ref]
                    label = markdown_text(card['label'])
                    lines.append(f"  - 证据：{markdown_text(card['document_title'])} · {label}" +
                                 (f" <{card['official_url']}>" if card['official_url'] else ''))
                    lines.extend('    > ' + markdown_text(line) for line in card['source_text'].splitlines())
            else:
                lines.append(f"  - 证据：{', '.join(claim['evidence_refs'])}")
            lines += [f"  - 边界：{item}" for item in claim['limitations']]
    else:
        lines.append('- 无。未解决不补写为事实。')
    if anchor:
        if unresolved:
            lines += ['', '## 未解决项']
            lines += [f"- {aspect_labels[aspect]}：{COVERAGE_REASON_LABELS[reason]}。"
                      for aspect, reason in questions[0]['coverage_reasons'].items() if reason != 'supported']
    else:
        lines += ['', '## 未解决项'] + [f"- {row['text']}：{row['reason']}" for row in unresolved]
    lines += ['', '## 证据与运行边界']
    if anchor:
        for scope in report['source_scope']:
            sections = '、'.join(markdown_text(section['label']) for section in scope['sections'])
            pages = ''
            if 'prepared_pages' in scope:
                pages = f"，冻结原文第 {compact_pages(scope['prepared_pages'])} 页"
            elif scope['page_start'] is not None:
                page_range = (str(scope['page_start']) if scope['page_start'] == scope['page_end']
                              else f"{scope['page_start']}–{scope['page_end']}")
                pages = f"，冻结原文第 {page_range} 页"
            lines.append(f"- {markdown_text(scope['document_title'])}，检索章节：{sections or '无'}{pages}。{scope['scope']}")
            read_pages = '、'.join(map(str, scope['read_pages']))
            read_locations = f"，位于第 {read_pages} 页" if read_pages else ''
            lines.append(f"  - 实读 {scope['read_block_count']} 个原文块{read_locations}。")
            if scope['cited_pages']:
                cited_pages = '、'.join(map(str, scope['cited_pages']))
                lines.append(f"  - 结论引用第 {cited_pages} 页。")
            if scope['excluded_low_confidence_blocks']:
                lines.append(f"  - 已排除 {scope['excluded_low_confidence_blocks']} 个低置信原文块。")
    lines += [f"- 证据 manifest：{report['evidence_manifest_hash']}",
              f"- 报告内容 hash：{report['content_hash']}",
              '- 本报告仅使用冻结公告与程序实读证据，不构成投资建议。']
    return {'report': report, 'markdown': '\n'.join(lines) + '\n'}


def markdown_text(value):
    return re.sub(r'([\\`*_[\]<>!])', r'\\\1', value)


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
