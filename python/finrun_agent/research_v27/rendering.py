"""One deterministic, escaped-at-output content tree; never model prose."""
from html import escape

THEME_LABELS={'summary':'概要','profitability_growth':'盈利与增长','cashflow_quality':'现金流质量',
    'debt_liquidity':'负债与流动性','period_comparability':'期间可比性','data_coverage':'数据覆盖',
    'definitions':'指标定义','limitations':'局限'}
VERIFICATION_LABELS={'missing_financial_field':'需要补充或核实对应财务字段。',
    'unverified_definition':'需要核实对应字段定义与合并范围。',
    'unverified_fiscal_period':'需要核实对应实际财年与期间证据。',
    'noncomparable_currency_scope':'需要核实对应币种与比较范围。',
    'operating_context_not_in_current_data':'当前数据未包含经营背景资料，需要另行核实相关原始资料。'}

METRIC_LABELS={'revenue':'营业收入','parent_net_profit':'归母净利润','net_profit':'合并净利润',
    'operating_cash_flow':'经营活动净现金流','operating_cost':'营业成本','total_assets':'总资产',
    'total_liabilities':'总负债','monetary_funds':'货币资金','short_term_borrowings':'短期借款',
    'long_term_borrowings':'长期借款','noncurrent_liabilities_due_one_year':'一年内到期的非流动负债',
    'current_assets':'流动资产','current_liabilities':'流动负债','accounts_receivable':'应收账款',
    'inventory':'存货','capital_expenditure':'资本性支出','total_equity':'所有者权益',
    'debt_ratio':'资产负债率','current_ratio':'流动比率','gross_margin':'毛利率','net_margin':'净利率',
    'cashflow_profit_coverage':'现金流利润覆盖率','cashflow_profit_gap':'经营净现金流与合并净利润差额',
    'receivables_revenue':'期末应收／累计营收','inventory_assets':'存货／总资产'}


def metric_label(name):
    for suffix,label in [('_ttm_yoy',' TTM 同比'),('_ttm',' TTM'),('_yoy','同比')]:
        if name.endswith(suffix): return METRIC_LABELS.get(name[:-len(suffix)],name[:-len(suffix)])+label
    return METRIC_LABELS.get(name,name)


def fact_label(f):
    name=f['metric_ref'].split(':',1)[1]
    return f['period_end']+' · '+metric_label(name)


def render_statement(predicate, scope, catalog):
    facts=[catalog['facts'][i] for i in scope['fact_ids']]
    f=facts[0]
    label=fact_label(f)
    if predicate=='formula_definition': return label+'：'+f['formula_text']
    if predicate=='missing_dependency': return label+'：unknown；原因：'+str(f['reason'])+'。不能据此补零或解除风险。'
    if predicate=='comparison_unavailable':
        return '；'.join(fact_label(x) for x in facts)+'：不能比较；原因：'+str(scope['reason'])+'。'
    if predicate.startswith('period_'):
        relation={'period_higher':'高于','period_lower':'低于','period_equal':'等于'}[predicate]
        return fact_label(facts[1])+' 的已有数值'+relation+fact_label(f)+'；不据此推断经营原因或风险变化。'
    value=f['value_decimal']+' '+f['unit']+' '+(f['currency'] or '')
    suffix={'value_available':'','value_positive':'；数值为正','value_negative':'；数值为负','value_zero':'；数值为零'}[predicate]
    return label+'：'+value+suffix+'。'


def markdown_content(findings):
    def safe(value): return escape(str(value)).replace('|','&#124;').replace('\n',' ')
    lines=[]
    by_id={s['statement_id']:s for s in findings.statements}
    for theme in findings.themes:
        lines+=['','### '+THEME_LABELS[theme['theme_id']],'']
        for sid in theme['statement_ids']: lines.append('- '+safe(by_id[sid]['text']))
        for q in theme['verification_requests']: lines.append('- 待核实：'+safe(q['text']))
    return lines
