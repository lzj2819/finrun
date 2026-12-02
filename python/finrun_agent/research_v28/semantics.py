"""Program-owned formula/interval bindings from existing Decimal results.

No new financial formula, comparison policy, fiscal inference or source call.
"""
import json

from finrun_tools.history_metrics import Engine, FLOWS, RATIOS, digest
from finrun_tools.research import comparison_groups


def metric_definitions(data):
    # FrozenResearchData stores canonical bytes and returns independent copies.
    return json.loads(data._metrics)


def semantic_catalog(data, refs):
    metrics = metric_definitions(data)
    dependencies = {p['evidence_id']: {'field': field, 'period_end': row['period_end'],
        **{key: p[key] for key in ('basis', 'fiscal_year', 'stage', 'fiscal_start',
            'fiscal_end', 'calendar', 'definition', 'scope', 'standard')},
        'period_start': row['fields'][field].get('period_start'),
        'currency': row['fields'][field]['currency'], 'unit': row['fields'][field]['amount_unit']}
        for row in data.analysis_input['periods'] for field, p in row['plans'].items()}
    result = {}
    for ref in sorted(refs):
        m = metrics[ref]
        item = {key: m[key] for key in ('metric_id', 'formula_id', 'period_end', 'state',
            'reason', 'unit', 'currency', 'intervals', 'dependencies', 'evidence_id')}
        item['source_contexts'] = {key: dependencies[key] for key in m['dependencies']}
        item['formula_text'] = formula_text(m)
        result[ref] = {**item, 'semantic_hash': digest(item)}
    return result


def formula_text(metric):
    name = metric['metric_id']
    if name == 'cashflow_profit_gap':
        formula = '所选原始期间经营现金流减合并净利润'
    elif name in RATIOS:
        numerator, denominator = RATIOS[name]
        formula = ('所选原始期间 revenue 减 operating_cost 后除以 revenue' if name == 'gross_margin'
                   else '所选原始期间 ' + numerator + ' 除以 ' + denominator)
    elif name.endswith('_ttm_yoy'):
        formula = '当前滚动期间值与上一财年同阶段滚动期间值之差除以上一财年同阶段滚动期间值；分母必须为正'
    elif name.endswith('_ttm'):
        formula = '完整财年直接取原值；中期使用上年完整财年加当年累计减上年同阶段累计'
    elif name.endswith('_yoy'):
        formula = '当前累计值与上一财年同阶段累计值之差除以上一财年同阶段累计值；分母必须为正'
    else:
        formula = '投影所选原始期间字段 ' + name
    # Actual intervals are authoritative even when a metric is unknown. Point
    # facts have no period_start; they render as a date point, not a range.
    def interval_text(i):
        if i['basis'] == 'instant':
            return i['period_end'] + ' 时点 / ' + i['basis'] + ' / ' + str(i['stage'])
        return str(i['period_start']) + '..' + i['period_end'] + ' / ' + i['basis'] + ' / ' + str(i['stage'])
    intervals = sorted({interval_text(i) for i in metric['intervals']})
    return formula + '。依赖区间：' + '；'.join(intervals) + '。'


def binding_for(ref, catalog):
    return {'metric_ref': ref, 'formula_id': catalog[ref]['formula_id'],
            'semantic_hash': catalog[ref]['semantic_hash']}


def comparisons(data, refs):
    metrics = metric_definitions(data)
    return comparison_groups(Engine(data.analysis_input), {ref: metrics[ref] for ref in sorted(refs)})


def render_definition(item, catalog):
    return ' '.join(catalog[b.metric_ref]['formula_text'] for b in item.metric_bindings)
