"""One bound reading tree for web, Markdown, charts and evidence export."""
from collections import defaultdict
from .formatting import format_fact, reason_label
from .rendering_labels import THEME_LABELS, metric_label
from .rendering import render_statement
from .charts import build_charts
from ..research_validation import document_hash
from ..model import AgentError

VERSION = 'research-reading.1.0'
THEME_ORDER = ('profitability_growth', 'cashflow_quality', 'debt_liquidity', 'data_coverage', 'period_comparability', 'definitions', 'limitations', 'summary')
LIMITS = frozenset(('missing_dependency', 'comparison_unavailable', 'relation_unavailable'))


def _topic(facts, statement):
    metrics = [f['metric_ref'].split(':', 1)[1] for f in facts]
    if any(m.startswith(('cashflow_', 'operating_cash_flow')) for m in metrics):
        return 'cashflow_quality'
    if any(m in ('debt_ratio', 'current_ratio', 'total_liabilities', 'short_term_borrowings', 'long_term_borrowings', 'noncurrent_liabilities_due_one_year', 'monetary_funds') for m in metrics):
        return 'debt_liquidity'
    return 'profitability_growth'


def _evidence(report, facts, semantics):
    cells, fields = {}, {}
    for receipt in report['tool_results']:
        result = receipt.get('result', {})
        cells.update(result.get('metrics', {}))
        fields.update(result.get('fields', {}))
    output = {}
    for fact in facts:
        sem = semantics.get(fact['metric_ref'], {})
        deps = sem.get('dependencies', cells.get(fact['metric_ref'], {}).get('dependency_refs', []))
        contexts = sem.get('source_contexts') or {d: fields[d] for d in deps if d in fields}
        output[fact['fact_id']] = {'fact_id': fact['fact_id'], 'metric_ref': fact['metric_ref'],
            'display': format_fact(fact), 'formula_id': fact['formula_id'], 'formula_text': fact['formula_text'],
            'semantic_hash': fact['semantic_hash'], 'evidence_refs': fact['evidence_refs'],
            'dependencies': deps, 'source_contexts': contexts, 'intervals': sem.get('intervals', []),
            'source_note': '仅展示本报告已保存的字段与来源引用；没有公告原文或页码时不补造。'}
    return output


def _definition_key(members, evidence):
    contexts = [c for f in members for c in evidence[f['fact_id']]['source_contexts'].values()]
    if not contexts:
        return tuple(f['semantic_hash'] for f in members)
    normalized = []
    for c in contexts:
        p = c.get('context', c)
        normalized.append(tuple(p.get(k) for k in ('definition', 'scope', 'standard', 'calendar')))
    return tuple(sorted(set(normalized)))


def build_reading(report, *, semantics=None):
    # markdown_sha256 is written after the reading tree exists, so it never
    # participated in source_report_hash; exclude it on every recompute side
    # (Go core, browser parent copy, here) exactly like published_at.
    core = {k: v for k, v in report.items() if k not in ('reading', 'markdown_sha256')}
    if report['schema_version'] == 'history-report.2.8':
        core.update(formal_report=False, status='validated_candidate')
        core.pop('published_at', None)
    research = report['research']
    findings, review = research['analyst'], research['reviewer']
    accepted = {d['target_id'] for d in review['decisions'] if d['decision'] == 'accept'}
    statements = findings['statements']
    if review['status'] != 'pass' or any(s['statement_id'] not in accepted for s in statements) or any(q['question_id'] not in accepted for q in findings['question_results']):
        raise AgentError('RESEARCH_READING_MISMATCH')
    facts = {f['fact_id']: f for f in findings['facts']}
    evidence = _evidence(report, list(facts.values()), semantics or {})
    groups, limits, verification = {}, {}, {}
    for statement in statements:
        members = [facts[f] for f in statement['fact_ids']]
        signature = document_hash({k: statement.get(k) for k in ('predicate', 'fact_ids', 'metric_bindings', 'comparison_state', 'reason', 'relation')})
        key = 'block_' + signature[:20]
        scope = {'fact_ids': statement['fact_ids'], 'comparison_state': statement['comparison_state'], 'reason': statement['reason']}
        if 'relation' in statement:
            scope['relation'] = statement['relation']
        group = groups.setdefault(key, {'block_id': key, 'kind': 'restatement',
            'topic': _topic(members, statement), 'predicate': statement['predicate'],
            'text': render_statement(statement['predicate'], scope, {'facts': facts}),
            'fact_ids': statement['fact_ids'], 'source_statement_ids': [], 'question_ids': [],
            'comparison_state': statement['comparison_state'], 'reason': statement['reason']})
        group['source_statement_ids'].append(statement['statement_id'])
        group['question_ids'].append(statement['question_id'])
        if statement['predicate'] in LIMITS:
            signature = document_hash({'predicate': statement['predicate'], 'reason': statement['reason'],
                'metrics': sorted({f['metric_ref'].split(':', 1)[1] for f in members}),
                'currencies': sorted({f['currency'] or '' for f in members}),
                'definitions': _definition_key(members, evidence)})
            item = limits.setdefault(signature, {'group_id': 'limit_' + signature[:16],
                'reason': statement['reason'], 'label': reason_label(statement['reason']),
                'metric_labels': sorted({metric_label(f['metric_ref'].split(':', 1)[1]) for f in members}),
                'fact_ids': [], 'source_statement_ids': [], 'members': []})
            item['fact_ids'].extend(statement['fact_ids'])
            item['source_statement_ids'].append(statement['statement_id'])
            item['members'].append({'source_statement_id': statement['statement_id'],
                                   'question_id': statement['question_id'], 'fact_ids': statement['fact_ids']})
    # Verification grouping preserves precisely the original selected scope members.
    for theme in findings['themes']:
        for request in theme['verification_requests']:
            members = [facts[f] for f in request['fact_ids']]
            signature = document_hash({'missing_evidence': request['missing_evidence'],
                'metrics': sorted({f['metric_ref'].split(':', 1)[1] for f in members}),
                'definitions': _definition_key(members, evidence)})
            item = verification.setdefault(signature, {'group_id': 'verify_' + signature[:16],
                'missing_evidence': request['missing_evidence'], 'text': request['text'],
                'metric_labels': sorted({metric_label(f['metric_ref'].split(':', 1)[1]) for f in members}), 'members': []})
            item['members'].append({k: request[k] for k in ('question_id', 'scope_id', 'fact_ids')})
    for group in groups.values():
        group['source_statement_ids'] = sorted(set(group['source_statement_ids']))
        group['question_ids'] = sorted(set(group['question_ids']))
    for item in limits.values():
        item['fact_ids'] = sorted(set(item['fact_ids']))
    latest = max(p['period_end'] for p in report['periods'])
    analysed = defaultdict(list)
    for group in groups.values():
        if group['predicate'] == 'formula_definition' or group['predicate'] in LIMITS:
            continue
        for fid in group['fact_ids']:
            analysed[facts[fid]['metric_ref']].append(group)
    metric_rows = []
    for metric in ('revenue_ttm', 'parent_net_profit_ttm', 'net_profit_ttm', 'operating_cash_flow_ttm', 'debt_ratio', 'current_ratio'):
        ref = latest + ':' + metric
        matching = [f for f in facts.values() if f['metric_ref'] == ref]
        # Unknown must remain visible even though its option is a data limitation.
        selected = analysed.get(ref, [])
        f = matching[0] if matching and (selected or matching[0]['state'] == 'unknown') else None
        row = {'metric': metric, 'label': metric_label(metric), 'period_end': latest,
               'value': format_fact(f) if f else None,
               'state': f['state'] if f else 'not_analysed',
               'fact_id': f['fact_id'] if f else None,
               'source_statement_ids': sorted({sid for g in groups.values() if f and f['fact_id'] in g['fact_ids'] for sid in g['source_statement_ids']})}
        rate = ref + '_yoy' if metric.endswith('_ttm') else None
        rates = [f for f in facts.values() if f['metric_ref'] == rate]
        row['yoy'] = {**format_fact(rates[0]), 'fact_id': rates[0]['fact_id']} if rates and (analysed.get(rate) or rates[0]['state'] == 'unknown') else None
        metric_rows.append(row)
    highlights = []
    for topic in THEME_ORDER[:3]:
        candidates = [g for g in groups.values() if g['topic'] == topic and g['predicate'] not in LIMITS and g['predicate'] != 'formula_definition'
                      and any(facts[f]['period_end'] == latest for f in g['fact_ids'])]
        def rank(group):
            predicate = group['predicate']
            priority = 0 if predicate.startswith(('growth_', 'cashflow_')) else 1 if predicate.startswith('value_') and predicate != 'value_available' else 2 if predicate.startswith('period_') else 3
            return priority, tuple(facts[f]['metric_ref'] for f in group['fact_ids']), group['block_id']
        if candidates:
            highlights.append(min(candidates, key=rank)['block_id'])
    ordered_groups = sorted(groups.values(), key=lambda g: (THEME_ORDER.index(g['topic']), tuple(facts[f]['metric_ref'].split(':',1)[1] for f in g['fact_ids']), tuple(facts[f]['period_end'] for f in g['fact_ids']), g['predicate'], g['block_id']))
    coverage_map = {sid: group['block_id'] for group in groups.values() for sid in group['source_statement_ids']}
    result = {'schema_version': VERSION, 'policy_version': 'reading-policy.1.0',
        'source_report_hash': document_hash(core), 'snapshot_hash': report['input_hash'],
        'findings_hash': document_hash(findings), 'latest_period_end': latest,
        'scope_note': '仅使用冻结财务数据；原币；TTM、实际累计期间与时点分别标注；不推断经营原因。',
        'highlights': highlights, 'blocks': ordered_groups, 'key_metrics': metric_rows,
        'limitations': sorted(limits.values(), key=lambda v: v['group_id']),
        'verification_groups': sorted(verification.values(), key=lambda v: v['group_id']),
        'evidence_index': evidence, 'coverage_map': coverage_map,
        'question_results': findings['question_results'],
        'coverage': findings['coverage'],
        'rule_flags': [{**r, 'state_label': {'triggered':'已触发', 'trigger':'已触发', 'unknown':'无法判断'}[r['state']],
                        'reason_label': reason_label(r['reason']) if r['reason'] else '按既有规则计算'}
                       for r in report['rules'] if r['state'] in ('triggered', 'trigger', 'unknown')],
        'charts': build_charts(list(facts.values()), statements, evidence, [p['period_end'] for p in report['periods']])}
    result['content_hash'] = document_hash(result)
    return result


def validate_reading(report, reading, *, semantics=None):
    if reading.get("schema_version") == "research-reading.5.0":
        from .reader_v5 import validate_reader
        return validate_reader(report, reading, semantics=semantics)
    if reading.get("schema_version") == "research-reading.4.0":
        from .reader_v4 import validate_reader
        return validate_reader(report, reading, semantics=semantics)
    if reading.get("schema_version") == "research-reading.3.0":
        from .reader_v3 import validate_reader
        return validate_reader(report, reading, semantics=semantics)
    if reading.get("schema_version") == "research-reading.2.0":
        from .reader import validate_reader
        return validate_reader(report, reading, semantics=semantics)
    if reading != build_reading(report, semantics=semantics):
        raise AgentError('RESEARCH_READING_MISMATCH')
    return reading
