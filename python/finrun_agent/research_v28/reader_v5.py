"""Reading 5.0: argument-led narrative and task-driven charts over reader4."""
from copy import deepcopy

from ..model import AgentError
from ..research_validation import document_hash
from . import reader_v3, reader_v4
from .charts_v5 import build_charts
from .interpreter import interpretation_contract_for

VERSION = 'research-reading.5.0'
POLICY = 'reading-policy.5.0'
TOPICS = ('profitability_growth', 'cashflow_quality', 'debt_liquidity')


def _topic(claim, facts):
    metrics = [facts[fid]['metric_ref'].split(':', 1)[1] for fid in claim.get('fact_ids', [])]
    text = claim['text']
    if any(m.startswith(('cashflow_', 'operating_cash_flow')) for m in metrics) or '经营' in text and '现金流' in text:
        return 'cashflow_quality'
    if any(m in ('debt_ratio', 'current_ratio', 'monetary_funds', 'total_liabilities', 'short_term_borrowings',
                 'long_term_borrowings', 'noncurrent_liabilities_due_one_year') for m in metrics) or '资产负债率' in text or '流动比率' in text:
        return 'debt_liquidity'
    return 'profitability_growth'


def _implication(claim, facts):
    metrics = [facts[fid]['metric_ref'].split(':', 1)[1] for fid in claim.get('fact_ids', [])]
    if any(m.endswith('_yoy') for m in metrics) and any('profit' in m for m in metrics):
        return '用于比较增长与利润的相对变化；不单独证明盈利能力提升或经营原因。'
    if any(m.startswith('cashflow_') or m.startswith('operating_cash_flow') for m in metrics):
        return '用于核对利润与经营现金流的同口径关系；不等同于未来现金流预测。'
    if any(m in ('debt_ratio', 'current_ratio') for m in metrics):
        return '用于核对杠杆和流动性水平；缺少货币资金等字段时不计算净债务。'
    return '仅表示本次冻结数据范围内的财务变化，不构成趋势预测或投资建议。'


def _metric_table(result):
    anchors = {}
    for evidence in result['reader']['evidence']:
        anchors[evidence['fact_id']] = evidence['anchor']
    rows = []
    for source in result['key_metrics']:
        metric = source['metric']
        ids = [fid for fid in (source.get('fact_id'), (source.get('yoy') or {}).get('fact_id')) if fid]
        rows.append({'metric': metric, 'label': source['label'], 'period_end': source['period_end'],
                     'basis': '最近12个月' if metric.endswith('_ttm') else '报告日时点',
                     'value': deepcopy(source['value']), 'yoy': deepcopy(source['yoy']),
                     'state': source['state'], 'evidence_anchors': [anchors[fid] for fid in ids if fid in anchors]})
    return rows


def _organize(result, report):
    reader = result['reader']
    facts = {f['fact_id']: f for f in report['research']['analyst']['facts']}
    evidence = {e['anchor']: e for e in reader['evidence']}
    summary_text = {c['text'] for c in reader['summary']}
    for claim in reader['summary']:
        claim['implication'] = _implication(claim, facts)
        claim['limitations'] = [evidence[anchor]['label'] + '：' + evidence[anchor]['value']
                                for anchor in claim['evidence_anchors'] if evidence[anchor]['raw_value'] is None]
    parts = [c['text'].rstrip('。') for c in reader['summary'][:2]]
    reader['headline'] = '；'.join(parts) + '。' if parts else '本次未形成可列为关键发现的获准结论，请查看研究范围与数据局限。'
    reader['metric_table'] = _metric_table(result)

    sections = {s['topic']: s for s in reader['sections'] if s['topic'] in TOPICS}
    relations = interpretation_contract_for(report['research']['analyst'])['relations']
    blocks = {b['block_id']: b for b in result['blocks']}
    by_observation = {}
    for relation in relations:
        by_observation.setdefault(relation['observation'], []).append(relation)
    for section in reader['sections']:
        topic = section['topic']
        if topic in TOPICS:
            section['claims'] = [c for c in section['claims'] if c['text'] not in summary_text]
            historical = [c for c in section['claims'] if any(blocks[bid]['predicate'].startswith('period_') for bid in c['block_ids'])]
            if historical:
                section['claims'] = [c for c in section['claims'] if c not in historical]
                reader['historical'].extend(historical)
            section['chart_ids'] = []
            continue
        for claim in section['claims']:
            if topic == 'position_context':
                target = _topic(claim, facts)
                sections[target]['claims'].append(claim)
                continue
            matches = by_observation.get(claim['text'], [])
            if len(matches) == 1:
                target = {'growth_order': 'profitability_growth', 'profit_attribution': 'profitability_growth',
                          'rolling_cash_gap': 'cashflow_quality', 'near_term_debt': 'debt_liquidity'}.get(matches[0]['kind'])
                if target:
                    sections[target]['claims'].append(claim)
    reader['sections'] = [sections[topic] for topic in TOPICS]
    for section, title in zip(reader['sections'], ('增长与盈利', '现金流与利润质量', '资产负债与流动性')):
        section['title'] = title

    presented = {c['claim_id'] for c in reader['summary'] + reader['historical']}
    presented |= {c['claim_id'] for s in reader['sections'] for c in s['claims']}
    omitted = []
    for claim in reader['claims']:
        if claim['claim_id'] in presented:
            continue
        reason = ('key_findings_restatement' if claim['text'] in summary_text
                  else 'restatement_only' if claim['derivation'] == 'interpreter_relation' else 'not_repeated_in_main_narrative')
        omitted.append({'claim_id': claim['claim_id'], 'derivation': claim['derivation'], 'reason': reason})
    reader['omitted_claims'] = sorted(omitted, key=lambda row: row['claim_id'])
    reader['notes'] = ('事实、程序关系、模型选择与待核实假设分别标注。最近12个月、累计期间与报告日时点分别解释；'
                       '历史位置只描述已保存观测，不是同业比较或预测。图表保留同源数据表，缺失不补零。')


def build_reader(report, *, semantics=None):
    result = reader_v4.build_reader(report, semantics=semantics)
    result.pop('content_hash')
    result['schema_version'] = VERSION
    result['policy_version'] = POLICY
    _organize(result, report)
    result['charts'] = build_charts(report, result)
    result['reader']['charts'] = deepcopy(result['charts'])
    for section in result['reader']['sections']:
        section['chart_ids'] = [c['chart_id'] for c in result['charts'] if c['topic'] == section['topic']]
    reader_v3.assert_no_floats(result)
    result['content_hash'] = document_hash(result)
    return result


def validate_reader(report, reading, *, semantics=None):
    if reading != build_reader(report, semantics=semantics):
        raise AgentError('RESEARCH_READING_MISMATCH')
    return reading


def reader_markdown(report, reading):
    return reader_v3.markdown(reading['reader'])
