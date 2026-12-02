"""Program-only financial sentences for the independent 2.8 contract."""
from html import escape
from .rendering_labels import THEME_LABELS, VERIFICATION_LABELS, metric_label
from .formatting import format_fact, reason_label


def fact_label(fact):
    return fact['period_end'] + ' · ' + metric_label(fact['metric_ref'].split(':', 1)[1])


def render_statement(predicate, scope, catalog):
    facts = [catalog['facts'][i] for i in scope['fact_ids']]
    f = facts[0]
    if predicate == 'relation_unavailable':
        return '；'.join(fact_label(v) for v in facts) + '：组合关系无法判断（' + reason_label(scope['reason']) + '）。'
    if predicate.startswith('growth_'):
        signs = predicate.removeprefix('growth_').split('_')
        labels = {'positive':'正', 'negative':'负', 'zero':'零'}
        state = '两项均为' + labels[signs[0]] if signs[0] == signs[1] else '两项方向分别为' + '、'.join(labels[s] for s in signs)
        return f['period_end'] + ' · 营业收入与归母净利润TTM同比分别为' + '、'.join(format_fact(v)['text'] for v in facts) + '；' + state + '。'
    if predicate.startswith('cashflow_'):
        relationship = {'cashflow_above_profit':'高于', 'cashflow_below_profit':'低于', 'cashflow_equal_profit':'等于'}[predicate]
        interval = scope['relation']['periods'][0]
        label = interval[1] + '至' + interval[0] + '累计'
        return label + '经营净现金流' + relationship + '合并净利润；差额为' + format_fact(f)['text'] + '，现金流利润覆盖率为' + format_fact(facts[1])['text'] + '。不将累计期间与TTM混用。'
    if predicate == 'formula_definition':
        return fact_label(f) + '：' + f['formula_text']
    if predicate == 'missing_dependency':
        return fact_label(f) + '：' + format_fact(f)['text'] + '。不以缺失表示零。'
    if predicate == 'comparison_unavailable':
        return '；'.join(fact_label(x) for x in facts) + '：不能比较（' + reason_label(scope['reason']) + '）。'
    if predicate.startswith('period_'):
        relationship = {'period_higher':'高于', 'period_lower':'低于', 'period_equal':'等于'}[predicate]
        return fact_label(facts[1]) + '（' + format_fact(facts[1])['text'] + '）' + relationship + fact_label(f) + '（' + format_fact(f)['text'] + '）；按未舍入原值比较，不推断经营原因或风险变化。'
    suffix = {'value_available':'', 'value_positive':'；数值为正', 'value_negative':'；数值为负', 'value_zero':'；数值为零'}[predicate]
    return fact_label(f) + '：' + format_fact(f)['text'] + suffix + '。'


def markdown_content(findings):
    by_id = {s['statement_id']:s for s in findings.statements}
    lines = []
    for theme in findings.themes:
        lines += ['', '### ' + THEME_LABELS[theme['theme_id']], '']
        for sid in theme['statement_ids']:
            lines.append('- ' + escape(by_id[sid]['text']).replace('|', '&#124;').replace('\n', ' '))
        for request in theme['verification_requests']:
            lines.append('- 待核实：' + escape(request['text']))
    return lines
