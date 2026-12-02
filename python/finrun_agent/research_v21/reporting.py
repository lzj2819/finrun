"""Candidate rendering for independently pinned 2.1 contracts."""
import json
from finrun_tools.history_metrics import calculate
from ..model import AgentError
from . import ROLES, WORKFLOW_VERSION, PROMPT_VERSION
from .validation import deterministic_layout
from .semantics import semantic_catalog, render_definition


def validated_documents(session, documents):
    from .effects import validated_documents as validate
    return validate(session, documents)


def candidate(session, data):
    from ..history_reports import safe
    from .prompts import prompt_manifest
    checked = validated_documents(session, data['documents'])
    if set(checked) != set(ROLES) or checked['reviewer'].status != 'pass':
        raise AgentError('RESEARCH_CANDIDATE_INVALID')
    session.validate_results(checked['planner'], data['tool_results'])
    meta = data['metadata']
    if (meta.get('workflow_version') != WORKFLOW_VERSION or meta.get('prompt_version') != PROMPT_VERSION
            or meta.get('model_mode') not in ('mock', 'live') or type(meta.get('model_calls')) is not int
            or not 3 <= meta['model_calls'] <= 6 or meta.get('run_id') != session.context.binding.snapshot_id):
        raise AgentError('RESEARCH_METADATA_INVALID')
    source = session._data.analysis_input
    basics = calculate(source)
    layout = deterministic_layout(session, checked['planner'], checked['analyst'], checked['reviewer'])
    docs = {key: value.model_dump(mode='json') for key, value in checked.items()}
    docs['writer'] = layout.model_dump(mode='json')
    semantic = semantic_catalog(session._data, {r for f in checked['analyst'].facts for r in f.metric_refs})
    for item in docs['analyst']['interpretations']:
        if item['kind'] == 'accounting_relation':
            original = next(i for i in checked['analyst'].interpretations if i.interpretation_id == item['interpretation_id'])
            item['text'] = render_definition(original, semantic)
    # Presentation text is separate from the accepted, hash-bound node document.
    presented = docs.pop('analyst')
    docs['analyst'] = checked['analyst'].model_dump(mode='json')
    report = {'schema_version': 'history-report.2.1', 'formal_report': False, 'status': 'validated_candidate',
              'input_hash': session.context.binding.input_hash, 'history_input_hash': source['history_input_hash'],
              'source_mode': 'online', 'company': source['company'], 'observed_at': source['observed_at'],
              'source_quality': source['source_quality'], 'analysis_quality': basics['analysis_quality'],
              'quality': basics['analysis_quality'], 'periods': basics['periods'], 'rules': basics['rules'],
              'effective_hash': basics['effective_hash'], 'signal_hash': basics['signal_hash'], 'research': docs, 'metadata': meta,
              'presentation': {'analyst': presented}, 'semantic_catalog': semantic,
              'tool_results': data['tool_results'], 'evidence': session._data.evidence(),
              'limitations': ['Native currency; unknown values are never estimated.',
                             'Reference validation does not prove natural-language support.',
                             'Demo rules retain their existing deterministic definitions. No trading advice.']}
    report['presentation_version'] = 'research-presentation.2.1'
    report['versions'] = {'workflow': WORKFLOW_VERSION, 'prompt': PROMPT_VERSION,
                          'tools': 'research-tools.2.0', 'effect_protocol': 'research-effect.2.1',
                          'nodes': {role: prompt_manifest(role) for role in ROLES}, 'writer': 'deterministic-layout.2.1'}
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
    for section in layout.sections:
        lines += ['', '### ' + safe(section.section_id), '']
        for identifier in section.claim_ids:
            for ref in by_id[identifier].metric_refs:
                subject = session.context.subjects[ref]
                value = subject.value_decimal if subject.value_decimal is not None else 'unknown · ' + str(subject.reason)
                lines.append('- ' + safe(ref) + '：' + safe(value) + ' ' + safe(subject.unit)
                             + ' ' + safe(subject.currency or '') + '；证据 ' + safe(','.join(subject.evidence_refs)))
        for item in checked['analyst'].interpretations:
            if item.interpretation_id in section.interpretation_ids:
                lines += ['- ' + safe(render_definition(item, semantic) if item.kind == 'accounting_relation' else item.text)] + ['  - 限制：' + safe(text) for text in item.limitations]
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
              '- 工具：research-tools.2.0；报告展示：research-presentation.2.1',
              '- 节点与模型工件：' + safe(json.dumps({key: meta.get(key, {}) for key in ('node_refs', 'tool_refs', 'model_refs')}, sort_keys=True))]
    lines += ['', '## 限制', ''] + ['- ' + safe(value) for value in report['limitations']]
    return {'report': report, 'markdown': '\n'.join(lines) + '\n'}

