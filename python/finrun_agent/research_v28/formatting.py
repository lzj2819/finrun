"""Display-only Decimal scaling. Values and financial definitions stay unchanged."""
from decimal import Decimal, localcontext, ROUND_HALF_UP
from .rendering_labels import metric_label

PERCENTAGES = frozenset(('debt_ratio', 'gross_margin', 'net_margin', 'receivables_revenue', 'inventory_assets'))
MULTIPLES = frozenset(('current_ratio', 'cashflow_profit_coverage'))
CURRENCIES = {'CNY': '人民币', 'USD': '美元', 'HKD': '港元'}
REASONS = {
    'missing_field:source_null': '来源字段为空',
    'missing_field:source_field_absent': '来源中未提供对应字段',
    'missing_or_unverified_dependency': '依赖字段缺失或口径尚未核实',
    'metric_dependency_unknown': '比较依赖的指标存在缺失',
    'different_fiscal_stage': '实际财年阶段不同，当前口径不可比',
    'current_cumulative_period_unconfirmed': '当前累计期间尚未确认',
    'previous_same_stage_TTM_missing': '缺少上年同阶段的TTM依据',
    'TTM_dependencies_missing_within_20_periods': '已有期间中缺少TTM计算依赖',
    'nonpositive_denominator': '分母非正，按既有规则保留unknown',
    'relation_dependency_unknown': '组合解释的依赖指标存在缺失',
    'relation_period_mismatch': '组合指标的实际期间不相容',
    'relation_scope_mismatch': '组合指标的币种或合并范围不相容',
}


def reason_label(code):
    return REASONS.get(code, '依据不足或当前口径不可比' if code else '')


def number_text(value, scale=Decimal(1), places=2):
    with localcontext() as context:
        context.prec = 300
        number = Decimal(value) * scale
        rounded = number.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
        if number != 0 and rounded == 0:
            return ('-' if number < 0 else '+') + '<' + format(Decimal(1).scaleb(-places), 'f')
        return format(rounded, 'f')


def format_fact(fact):
    metric = fact['metric_ref'].split(':', 1)[1]
    result = {'metric_ref': fact['metric_ref'], 'label': metric_label(metric),
              'raw_decimal': fact['value_decimal'], 'unit': fact['unit'],
              'currency': fact['currency'], 'state': fact['state'],
              'reason': fact['reason'], 'period_end': fact['period_end']}
    if fact['state'] == 'unknown':
        return {**result, 'display_value': 'unknown', 'display_unit': '',
                'text': 'unknown（' + reason_label(fact['reason']) + '）'}
    scale, places, unit = Decimal(1), 2, fact['unit']
    if metric.endswith('_yoy') or metric in PERCENTAGES:
        scale, unit = Decimal(100), '%'
    elif metric in MULTIPLES:
        places, unit = 3, '倍'
    elif fact['unit'] == 'native_currency_unit' and fact['currency']:
        scale, unit = Decimal('0.00000001'), '亿' + CURRENCIES.get(fact['currency'], fact['currency'])
        if fact['currency'] == 'CNY':
            unit = '亿元人民币'
    value = number_text(fact['value_decimal'], scale, places)
    return {**result, 'display_value': value, 'display_unit': unit,
            'display_scale': str(scale), 'text': value + unit}
