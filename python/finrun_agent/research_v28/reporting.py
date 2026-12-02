"""Rebuild compiled findings and one presentation for JSON, Markdown and web."""
import hashlib
import sys

from finrun_tools.history_metrics import VERSION as METRICS_VERSION, calculate
from ..model import AgentError
from ..research_validation import document_hash
from ..history_reports import safe
from . import ROLES,WORKFLOW_VERSION,PROMPT_VERSION
from .rendering import markdown_content

def field_evidence(source):
    """Public field metadata used to bind full-series chart points to sources."""
    result = {}
    for row in source['periods']:
        for name, value in row['fields'].items():
            plan = row['plans'][name]
            result[plan['evidence_id']] = {'evidence_id': plan['evidence_id'], 'field': name,
                'period_end': row['period_end'], 'value_decimal': value['value_decimal'],
                'state': 'available' if value['value_decimal'] is not None and plan['state'] == 'verified' else 'unknown',
                'reason': plan.get('reason') or value.get('missing_reason'),
                'source_ref': value.get('source_ref'), 'source_field': value.get('source_field'),
                'source_label': value.get('source_label'), 'currency': value.get('currency'),
                'unit': value.get('amount_unit'), 'period_start': value.get('period_start'),
                'basis': plan.get('basis'), 'scope': plan.get('scope')}
    return result


def candidate(session,data, *, reading_version="research-reading.5.0"):
    if reading_version not in ("research-reading.1.0", "research-reading.2.0", "research-reading.3.0", "research-reading.4.0", "research-reading.5.0"):
        raise AgentError("RESEARCH_READING_MISMATCH")
    from .effects import validated_documents
    from .prompts import prompt_manifest
    from .catalog import catalog_for
    docs=validated_documents(session,data['documents'])
    # The interpreter role exists since era 3.1; pre-3.1 reports replay
    # without it (era-degraded rebuilds in the live fixture).
    if set(docs)!=set(ROLES[:3]) and set(docs)!=set(ROLES): raise AgentError('RESEARCH_CANDIDATE_INVALID')
    if docs['reviewer'].status!='pass': raise AgentError('RESEARCH_CANDIDATE_INVALID')
    session.validate_results(docs['planner'],data['tool_results'])
    meta=data['metadata']
    if (meta.get('workflow_version')!=WORKFLOW_VERSION or meta.get('prompt_version')!=PROMPT_VERSION
        or meta.get('run_id')!=session.context.binding.snapshot_id or type(meta.get('model_calls')) is not int
        or not 3<=meta['model_calls']<=7 or meta.get('model_mode') not in ('mock','live')): raise AgentError('RESEARCH_METADATA_INVALID')
    provenance = docs['reviewer'].source
    if (provenance.node_refs != {k:meta.get('node_refs',{}).get(k) for k in ('planner','analyst')}
            or provenance.tool_refs != meta.get('tool_refs') or provenance.model_ref not in meta.get('model_refs',[])):
        raise AgentError('RESEARCH_MODEL_CONTEXT_MISMATCH')
    source=session._data.analysis_input;basics=calculate(source);findings=docs['analyst']
    by_id={s['statement_id']:s for s in findings.statements}
    from .reviewer import review_contract_for
    catalog=catalog_for(docs['planner'],session)
    review_catalog=review_contract_for(findings,catalog)
    from .interpreter import interpretation_contract_for
    interpret_catalog=interpretation_contract_for(findings) if 'interpreter' in docs else None
    presented_themes=[{**t,'statements':[by_id[sid] for sid in t['statement_ids']]} for t in findings.themes]
    presentation={'themes':presented_themes,'question_results':findings.question_results,'coverage':findings.coverage}
    report={'schema_version':'history-report.2.8','formal_report':False,'status':'validated_candidate',
        'input_hash':session.context.binding.input_hash,'history_input_hash':source['history_input_hash'],
        'source_mode':'online','company':source['company'],'observed_at':source['observed_at'],
        'source_quality':source['source_quality'],'source_registry':source.get('source_registry',{}),'field_evidence':field_evidence(source),'analysis_quality':basics['analysis_quality'],
        'quality':'partial' if (any(f['state']=='unknown' for f in findings.facts) or any(q['status']!='answered' for q in findings.question_results)) else basics['analysis_quality'],
        'periods':basics['periods'],'rules':basics['rules'],'effective_hash': basics['effective_hash'], 'signal_hash': basics['signal_hash'],
        'research':{k:v.model_dump(mode='json') for k,v in docs.items()},'metadata':meta,
        'presentation':presentation,'presentation_hash':document_hash(presentation),'presentation_version':'research-presentation.2.9',
        'tool_results':data['tool_results'],'evidence':session._data.evidence(),
        'limitations':['仅使用冻结财务数据；原币、不估算unknown；结构校验不等于审计或全面研究质量证明。'],
        'versions':{'workflow':WORKFLOW_VERSION,'prompt':PROMPT_VERSION,'tools':'research-tools.2.0',
            'effect_protocol':'research-effect.2.8','compiler':'research-compiler.2.8','metrics':METRICS_VERSION,
            'nodes':{role:prompt_manifest(role,context=session.context,
                catalog=catalog if role=='analyst' else review_catalog if role=='reviewer'
                else interpret_catalog if role=='interpreter' else None) for role in docs}}}
    from .semantics import semantic_catalog
    from .reading import build_reading
    from .reader import build_reader
    from .reader_v3 import build_reader as build_reader3
    from .reader_v4 import build_reader as build_reader4
    from .reader_v5 import build_reader as build_reader5
    from .markdown import reading_markdown, validate_export_size
    semantics = semantic_catalog(session._data, [f['metric_ref'] for f in findings.facts])
    fields = {row['plans'][name]['evidence_id']: value
              for row in source['periods'] for name, value in row['fields'].items()}
    for item in semantics.values():
        for dependency, context in item['source_contexts'].items():
            value = fields[dependency]
            context.update({k: value[k] for k in ('source_field', 'source_ref', 'source_label', 'value_decimal') if k in value})
    reading = {"research-reading.1.0": build_reading, "research-reading.2.0": build_reader, "research-reading.3.0": build_reader3, "research-reading.4.0": build_reader4, "research-reading.5.0": build_reader5}[reading_version](report, semantics=semantics)
    report['reading'] = reading
    markdown = reading_markdown(report, reading)
    validate_export_size(report, markdown)
    # Hash binding (附I #1): the report records the Markdown digest so the Go
    # bundle path verifies bytes instead of re-rendering. Written AFTER the
    # reading tree is built; every parent-hash recompute site (Go core, the
    # browser's parent copy) must exclude this key exactly like published_at.
    report['markdown_sha256'] = hashlib.sha256(markdown.encode('utf-8')).hexdigest()
    # Quality signal, never a release gate: a rising blocked share means the
    # source coverage is degrading, not that the writing got worse.
    blocked = sum(1 for s in findings.statements
                  if s['predicate'].startswith('missing_') or s['predicate'].endswith('_unavailable'))
    print(f'report quality: statements={len(findings.statements)} blocked={blocked} '
          f"predicates={len({s['predicate'] for s in findings.statements})}", file=sys.stderr)
    return {'report': report, 'markdown': markdown}
