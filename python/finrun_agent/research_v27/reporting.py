"""Rebuild compiled findings and one presentation for JSON, Markdown and web."""
from finrun_tools.history_metrics import calculate
from ..model import AgentError
from ..research_validation import document_hash
from ..history_reports import safe
from . import ROLES,WORKFLOW_VERSION,PROMPT_VERSION
from .rendering import markdown_content

def candidate(session,data):
    from .effects import validated_documents
    from .prompts import prompt_manifest
    from .catalog import catalog_for
    docs=validated_documents(session,data['documents'])
    if set(docs)!=set(ROLES) or docs['reviewer'].status!='pass': raise AgentError('RESEARCH_CANDIDATE_INVALID')
    session.validate_results(docs['planner'],data['tool_results'])
    meta=data['metadata']
    if (meta.get('workflow_version')!=WORKFLOW_VERSION or meta.get('prompt_version')!=PROMPT_VERSION
        or meta.get('run_id')!=session.context.binding.snapshot_id or type(meta.get('model_calls')) is not int
        or not 3<=meta['model_calls']<=6 or meta.get('model_mode') not in ('mock','live')): raise AgentError('RESEARCH_METADATA_INVALID')
    provenance = docs['reviewer'].source
    if (provenance.node_refs != {k:meta.get('node_refs',{}).get(k) for k in ('planner','analyst')}
            or provenance.tool_refs != meta.get('tool_refs') or provenance.model_ref not in meta.get('model_refs',[])):
        raise AgentError('RESEARCH_MODEL_CONTEXT_MISMATCH')
    source=session._data.analysis_input;basics=calculate(source);findings=docs['analyst']
    by_id={s['statement_id']:s for s in findings.statements}
    from .reviewer import review_contract_for
    catalog=catalog_for(docs['planner'],session)
    review_catalog=review_contract_for(findings,catalog)
    presented_themes=[{**t,'statements':[by_id[sid] for sid in t['statement_ids']]} for t in findings.themes]
    presentation={'themes':presented_themes,'question_results':findings.question_results,'coverage':findings.coverage}
    report={'schema_version':'history-report.2.7','formal_report':False,'status':'validated_candidate',
        'input_hash':session.context.binding.input_hash,'history_input_hash':source['history_input_hash'],
        'source_mode':'online','company':source['company'],'observed_at':source['observed_at'],
        'source_quality':source['source_quality'],'analysis_quality':basics['analysis_quality'],
        'quality':'partial' if (any(f['state']=='unknown' for f in findings.facts) or any(q['status']!='answered' for q in findings.question_results)) else basics['analysis_quality'],
        'periods':basics['periods'],'rules':basics['rules'],'effective_hash': basics['effective_hash'], 'signal_hash': basics['signal_hash'],
        'research':{k:v.model_dump(mode='json') for k,v in docs.items()},'metadata':meta,
        'presentation':presentation,'presentation_hash':document_hash(presentation),'presentation_version':'research-presentation.2.7',
        'tool_results':data['tool_results'],'evidence':session._data.evidence(),
        'limitations':['仅使用冻结财务数据；原币、不估算unknown；结构校验不等于审计或全面研究质量证明。'],
        'versions':{'workflow':WORKFLOW_VERSION,'prompt':PROMPT_VERSION,'tools':'research-tools.2.0',
            'effect_protocol':'research-effect.2.7','compiler':'research-compiler.2.7',
            'nodes':{role:prompt_manifest(role,context=session.context,catalog=catalog if role=='analyst' else review_catalog if role=='reviewer' else None) for role in ROLES}}}
    lines=['# '+safe(source['company']['name']),'','冻结快照：'+safe(session.context.binding.input_hash),
        '模型模式：'+safe(meta['model_mode']),'','## 经审查的研究结论']+markdown_content(findings)
    lines+=['','## 问题覆盖','']
    for q in findings.question_results:
        lines.append('- '+safe(q['text'])+'：'+safe(q['status'])+'；未解决引用：'+safe(','.join(q['unresolved_fact_ids'])))
    lines+=['','## 原子事实与证据','']
    for f in findings.facts:
        value=f['value_decimal'] if f['value_decimal'] is not None else 'unknown · '+str(f['reason'])
        lines.append('- '+safe(f['metric_ref'])+'：'+safe(value)+' '+safe(f['unit'])+' '+safe(f['currency'] or '')+'；证据 '+safe(','.join(f['evidence_refs'])))
    lines+=['','## 逐期 M2 / TTM','',
        '未进入研究计划的指标在此仅列示，不计入分析覆盖。比率为比例值；原币不自动换汇。','',
        '| 期间 | 指标 | 原币数值或比率 | 单位 / 币种 | 状态 / 原因 |',
        '| --- | --- | --- | --- | --- |']
    for period in basics['periods']:
        for name,metric in period['metrics'].items():
            lines.append('| '+' | '.join(safe(v) for v in (period['period_end'],name,
                metric['value_decimal'] if metric['value_decimal'] is not None else 'unknown',
                metric['unit']+' '+(metric['currency'] or ''),metric['state']+' '+(metric['reason'] or '')))+' |')
    lines+=['','## 最新期四条演示规则','']
    lines+=['- '+safe(r['rule_id'])+'：'+safe(r['state'])+'；'+safe(r['reason'] or '') for r in basics['rules']]
    return {'report':report,'markdown':'\n'.join(lines)+'\n'}
