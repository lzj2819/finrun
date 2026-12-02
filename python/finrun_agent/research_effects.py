"""Fixed, network-disabled research effects. Go supplies every input artifact.

The versioned effect envelope preserves sandbox identity and size checks;
the inner task-tool response retains its independent research-tool protocol.
"""
from __future__ import annotations

import json
import sys

from finrun_tools.history import strict_json
from finrun_tools.history_metrics import calculate, digest
from finrun_tools.research import REGISTRY, ResearchToolError, execute_request
from .history_workflow import assistant_message
from .model import AgentError, strict_object
from .research_tools import ResearchToolSession
from .research_validation import ResearchContractError, validate_node_output, document_hash

WORKFLOW_VERSION = 'finrun-research-agent.2.0'
PROMPT_VERSION = 'research-nodes.2.0'
ROLES = ('planner', 'analyst', 'reviewer', 'writer')
SAFE_REPAIR_CODES = frozenset({
    'RESEARCH_NODE_REJECTED', 'RESEARCH_NODE_SCHEMA', 'RESEARCH_TOOL_UNPLANNED_METRIC',
    'RESEARCH_TOOL_PERIOD_MISMATCH', 'RESEARCH_TOOL_TOPIC_MISMATCH', 'RESEARCH_DUPLICATE_TOOL_INTENT',
    'RESEARCH_PROSE_LITERAL_NUMBER', 'RESEARCH_EVIDENCE_MISMATCH', 'RESEARCH_PLAN_HASH_MISMATCH',
    'RESEARCH_FINDINGS_HASH_MISMATCH', 'RESEARCH_REVIEW_HASH_MISMATCH',
    'RESEARCH_LAYOUT_UNAPPROVED_REFERENCE', 'RESEARCH_LAYOUT_INCOMPLETE',
})


def validated_documents(session, documents):
    if not isinstance(documents, dict) or set(documents) - set(ROLES):
        raise AgentError('RESEARCH_PARENTS_INVALID')
    checked = {}
    for node in ROLES:
        if node in documents:
            checked[node] = validate_node_output(node, documents[node], session.context,
                plan=checked.get('planner'), findings=checked.get('analyst'), review=checked.get('reviewer'))
    return checked


def accept_node(session, data):
    node = data['node']
    required = set(ROLES[:ROLES.index(node)]) if node in ROLES else None
    if required is None or set(data['documents']) != required:
        raise AgentError('RESEARCH_PARENTS_INVALID')
    # Parent corruption is a fatal runtime error, never model repair feedback.
    checked = validated_documents(session, data['documents'])
    if node in ('analyst', 'reviewer'):
        session.validate_results(checked['planner'], data['tool_results'])
    try:
        message = assistant_message(data['response'])
        if data['response']['finish_reason'] != 'stop' or message.get('tool_calls'):
            raise AgentError('RESEARCH_MODEL_SHAPE')
        document = strict_object(message.get('content'))
        value = validate_node_output(node, document, session.context,
            plan=checked.get('planner'), findings=checked.get('analyst'), review=checked.get('reviewer'))
        if node == 'planner':
            session.prepare_requests(value)  # Validate all tool domains before accepting a plan.
        return {'accepted': True, 'document': value.model_dump(mode='json'), 'error_code': None, 'provenance': data['provenance']}
    except (AgentError, ResearchToolError, ValueError, TypeError) as exc:
        # Fixed program-owned feedback; no untrusted text or secrets in diagnostics.
        code = getattr(exc, 'code', None)
        return {'accepted': False, 'document': None,
                'error_code': code if code in SAFE_REPAIR_CODES else 'RESEARCH_NODE_REJECTED',
                'provenance': data['provenance']}


def candidate(session, data):
    from .history_reports import safe
    from .research_prompts import prompt_manifest
    checked = validated_documents(session, data['documents'])
    if set(checked) != set(ROLES) or checked['reviewer'].status != 'pass':
        raise AgentError('RESEARCH_CANDIDATE_INVALID')
    session.validate_results(checked['planner'], data['tool_results'])
    meta = data['metadata']
    if (meta.get('workflow_version') != WORKFLOW_VERSION or meta.get('prompt_version') != PROMPT_VERSION
            or meta.get('model_mode') not in ('mock', 'live') or type(meta.get('model_calls')) is not int
            or not 4 <= meta['model_calls'] <= 6 or meta.get('run_id') != session.context.binding.snapshot_id):
        raise AgentError('RESEARCH_METADATA_INVALID')
    source = session._data.analysis_input
    basics = calculate(source)
    docs = {key: value.model_dump(mode='json') for key, value in checked.items()}
    report = {'schema_version': 'history-report.2.0', 'formal_report': False, 'status': 'validated_candidate',
              'input_hash': session.context.binding.input_hash, 'history_input_hash': source['history_input_hash'],
              'source_mode': 'online', 'company': source['company'], 'observed_at': source['observed_at'],
              'source_quality': source['source_quality'], 'analysis_quality': basics['analysis_quality'],
              'quality': basics['analysis_quality'], 'periods': basics['periods'], 'rules': basics['rules'],
              'effective_hash': basics['effective_hash'], 'signal_hash': basics['signal_hash'], 'research': docs, 'metadata': meta,
              'tool_results': data['tool_results'], 'evidence': session._data.evidence(),
              'limitations': ['Native currency; unknown values are never estimated.',
                             'Reference validation does not prove natural-language support.',
                             'Demo rules retain their existing deterministic definitions. No trading advice.']}
    report['presentation_version'] = 'research-presentation.1.0'
    report['versions'] = {'workflow': WORKFLOW_VERSION, 'prompt': PROMPT_VERSION,
                          'tools': 'research-tools.2.0', 'effect_protocol': 'research-effect.2.0',
                          'nodes': {role: prompt_manifest(role) for role in ROLES}}
    if any(session.context.subjects[ref].state == 'unknown' for fact in checked['analyst'].facts for ref in fact.metric_refs):
        report['quality'] = 'partial'
    lines = ['# ' + safe(source['company']['market'] + ' ' + source['company']['code'] + ' ' + source['company']['name']),
             '', '来源观察：' + safe(source['observed_at']),
             '来源质量：' + safe(report['source_quality']) + '；报告质量：' + safe(report['quality']),
             '模型模式：' + safe(meta['model_mode']) + '；发送预留：' + safe(meta['model_calls']) + ' / 6',
             '冻结快照：' + safe(session.context.binding.input_hash),
             '', '## 研究范围与工具选择', '']
    for question in checked['planner'].questions:
        lines += ['- ' + safe(question.text), '  - 指标：' + safe(', '.join(question.required_metric_refs))]
    for intent in checked['planner'].tool_intents:
        lines += ['- 工具 ' + safe(intent.tool) + '：' + safe(intent.reason),
                  '  - 期间：' + safe(', '.join(intent.period_ids))]
    if not checked['planner'].tool_intents:
        lines.append('- 本次未选择补充任务工具。')
    lines += ['', '## 审查结果', '', '- 已通过；仅组织审查获准的事实、解释和待核实问题。',
              '- 引用和结构校验不等于审计或全部自然语言语义验证。', '', '## 经审查内容', '']
    by_id = {f.claim_id: f for f in checked['analyst'].facts}
    for section in checked['writer'].sections:
        lines += ['', '### ' + safe(section.section_id), '']
        for identifier in section.claim_ids:
            for ref in by_id[identifier].metric_refs:
                subject = session.context.subjects[ref]
                value = subject.value_decimal if subject.value_decimal is not None else 'unknown · ' + str(subject.reason)
                lines.append('- ' + safe(ref) + '：' + safe(value) + ' ' + safe(subject.unit)
                             + ' ' + safe(subject.currency or '') + '；证据 ' + safe(','.join(subject.evidence_refs)))
        for item in checked['analyst'].interpretations:
            if item.interpretation_id in section.interpretation_ids:
                lines += ['- ' + safe(item.text)] + ['  - 限制：' + safe(text) for text in item.limitations]
        for item in checked['analyst'].verification_questions:
            if item.question_id in section.verification_question_ids:
                lines.append('- 待核实：' + safe(item.text))
    lines += ['', '## 逐期 M2 / TTM', '', '| 期间 | 指标 | 原币数值或比率 | 单位 / 币种 | 状态 / 原因 |',
              '| --- | --- | --- | --- | --- |']
    for row in basics['periods']:
        for name, metric in row['metrics'].items():
            lines.append('| ' + ' | '.join(safe(v) for v in (row['period_end'], name,
                metric['value_decimal'] if metric['value_decimal'] is not None else 'unknown',
                metric['unit'] + ' ' + (metric['currency'] or ''), metric['state'] + ' ' + (metric['reason'] or ''))) + ' |')
    lines += ['', '## 最新期四条演示规则', '']
    lines += ['- ' + safe(rule['rule_id']) + '：' + safe(rule['state']) + '；' + safe(rule['reason'] or '') for rule in basics['rules']]
    lines += ['', '## 版本与追溯', '', '- 工作流：' + WORKFLOW_VERSION, '- 提示词：' + PROMPT_VERSION,
              '- 工具：research-tools.2.0；报告展示：research-presentation.1.0',
              '- 节点与模型工件：' + safe(json.dumps({key: meta.get(key, {}) for key in ('node_refs', 'tool_refs', 'model_refs')}, sort_keys=True))]
    lines += ['', '## 限制', ''] + ['- ' + safe(value) for value in report['limitations']]
    return {'report': report, 'markdown': '\n'.join(lines) + '\n'}


def execute(name, request):
    keys = {'schema_version', 'tool_name', 'call_id', 'input_hash', 'analysis_input', 'report_input'}
    if (not isinstance(request, dict) or set(request) != keys or request['schema_version'] != 'research-effect.2.0'
            or request['tool_name'] != name or request['input_hash'] != digest(request['analysis_input'])):
        raise AgentError('RESEARCH_EFFECT_INPUT')
    data = request['report_input']
    binding = data['binding']
    if binding['input_hash'] != request['input_hash']:
        raise AgentError('RESEARCH_EFFECT_BINDING')
    session = ResearchToolSession.from_snapshot(request['analysis_input'], **binding)
    if name == 'research_validate_node':
        if set(data) != {'binding', 'node', 'response', 'documents', 'tool_results', 'provenance'}:
            raise AgentError('RESEARCH_EFFECT_INPUT')
        result = accept_node(session, data)
    elif name == 'research_validate_candidate':
        if set(data) != {'binding', 'documents', 'tool_results', 'metadata'}:
            raise AgentError('RESEARCH_EFFECT_INPUT')
        result = candidate(session, data)
    elif name.removeprefix('research_') in REGISTRY:
        if set(data) != {'binding', 'plan', 'index'} or type(data['index']) is not int:
            raise AgentError('RESEARCH_EFFECT_INPUT')
        requests = session.prepare_requests(data['plan'])
        if not 0 <= data['index'] < len(requests):
            raise AgentError('RESEARCH_EFFECT_INDEX')
        inner = requests[data['index']]
        if name != 'research_' + inner['tool_name']:
            raise AgentError('RESEARCH_EFFECT_TOOL')
        result = execute_request(inner['tool_name'], inner)
    else:
        raise AgentError('RESEARCH_EFFECT_UNKNOWN')
    return {key: request[key] for key in ('schema_version', 'tool_name', 'call_id', 'input_hash')} | {'status': 'ok', 'result': result}


def main():
    try:
        raw = sys.stdin.buffer.readline((2 << 20) + 1)
        # Go keeps the attached stdin open; EOF is not a message boundary.
        # The sandbox rejects multiple JSON objects before writing this frame.
        if len(raw) > 2 << 20 or not raw.endswith(b'\n'):
            raise AgentError('RESEARCH_EFFECT_INPUT')
        reply = execute(sys.argv[1], strict_json(raw))
        encoded = json.dumps(reply, ensure_ascii=False, separators=(',', ':')).encode('utf-8') + b'\n'
        if len(encoded) > 4 << 20:
            raise AgentError('RESEARCH_EFFECT_LIMIT')
        sys.stdout.buffer.write(encoded)
        return 0
    except Exception:
        sys.stdout.write('{"status":"error","error":{"code":"RESEARCH_EFFECT_REJECTED","message":"Fixed research validation failed"}}\n')
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
