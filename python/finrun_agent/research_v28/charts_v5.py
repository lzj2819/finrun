"""Task-driven reading5 charts with bound points and accessible source rows."""
from __future__ import annotations

from datetime import date
from decimal import Decimal, localcontext
from hashlib import sha256
from html import escape

from ..research_validation import document_hash
from .formatting import CURRENCIES, number_text
from .rendering_labels import metric_label
from .reader_v4 import _complete_source

GROWTH = ('revenue_ttm_yoy', 'parent_net_profit_ttm_yoy', 'net_profit_ttm_yoy', 'operating_cash_flow_ttm_yoy')
SHORT = {'revenue_ttm_yoy': '营业收入', 'parent_net_profit_ttm_yoy': '归母净利润',
         'net_profit_ttm_yoy': '合并净利润', 'operating_cash_flow_ttm_yoy': '经营现金流',
         'operating_cash_flow': '经营现金流', 'net_profit': '合并净利润'}


def _source_binding(report, cell):
    dependencies = cell.get('dependencies') or [cell.get('evidence_id')]
    fields = [report.get('field_evidence', {})[ref] for ref in dependencies if ref in report.get('field_evidence', {})]
    refs = sorted({row.get('source_ref') for row in fields if row.get('source_ref')})
    registry = report.get('source_registry', {})
    records = [registry[ref] for ref in refs if isinstance(registry.get(ref), dict)]
    status = ('not_applicable' if cell.get('state') != 'available'
              else 'complete' if _complete_source(fields, records, refs) else 'incomplete')
    return refs, status


def _row(cell, metric, report):
    state = cell.get('state', 'unknown')
    value = cell.get('value_decimal')
    if state != 'available' or value is None:
        state, value = 'unknown', None
    if metric.endswith('_yoy') or metric == 'debt_ratio':
        scale, places, display_unit = Decimal(100), 2, '%'
    elif metric == 'current_ratio':
        scale, places, display_unit = Decimal(1), 3, '倍'
    else:
        currency = cell.get('currency')
        scale, places = Decimal('0.00000001'), 2
        display_unit = '亿' + CURRENCIES.get(currency, currency or '原币')
        if currency == 'CNY':
            display_unit = '亿元人民币'
    display = '无法确认' if value is None else number_text(value, scale, places) + display_unit
    number = '无法确认' if value is None else number_text(value, scale, places)
    plot = None if value is None else str(Decimal(value) * scale)
    refs, source_status = _source_binding(report, cell)
    return {'period_end': cell['period_end'], 'label': metric_label(metric).replace(' TTM', ''),
            'short_label': SHORT.get(metric, metric_label(metric).replace(' TTM', '')),
            'text': display, 'display_value': display, 'display_number': number, 'display_unit': display_unit,
            'raw_decimal': value, 'unit': cell.get('unit', ''), 'currency': cell.get('currency'),
            'plot_decimal': plot, 'state': state, 'point_hash': document_hash(cell),
            'source_refs': refs, 'source_status': source_status}


def _svg(chart, mobile=False):
    rows = chart['rows']
    available = [i for i, row in enumerate(rows) if row['state'] == 'available']
    values = [Decimal(rows[i]['plot_decimal']) for i in available]
    width, height = (390, 390) if mobile else (960, 360)
    left, right, top, bottom = (58, 25, 68, 88) if mobile else (76, 40, 68, 82)
    usable_x, usable_y = width - left - right, height - top - bottom
    low, high = min(values), max(values)
    if chart['kind'] == 'bar':
        low, high = min(Decimal(0), low), max(Decimal(0), high)
    if low == high:
        padding = abs(high) * Decimal('.1') or Decimal(1)
        low, high = low - padding, high + padding
    tick_low, tick_high = low, high
    low -= (high - low) * Decimal('.12')
    high += (high - low) * Decimal('.18')
    with localcontext() as context:
        context.prec = 300
        if chart['kind'] == 'line':
            dates = [date.fromisoformat(row['period_end']).toordinal() for row in rows]
            xs = [left + float(Decimal(d - dates[0]) / Decimal(dates[-1] - dates[0] or 1)) * usable_x for d in dates]
        else:
            step = usable_x / len(rows)
            xs = [left + step * (i + 0.5) for i in range(len(rows))]
        ys = [None if row['state'] != 'available' else top + float((high - Decimal(row['plot_decimal'])) / (high - low)) * usable_y
              for row in rows]
        zero_y = top + float(high / (high - low)) * usable_y
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" role="img">',
             '<title>' + escape(chart['label']) + '</title><desc>' + escape(chart['note']) + '</desc>',
             f'<rect width="{width}" height="{height}" fill="#f7f9fc"/>',
             '<text x="20" y="26" font-size="16" fill="#173c55">' + escape(chart['label']) + '</text>',
             '<text x="20" y="48" font-size="12" fill="#536c7e">' + escape(rows[0]['display_unit']) + '</text>']
    for tick in (tick_low, (tick_low + tick_high) / 2, tick_high):
        y = top + float((high - tick) / (high - low)) * usable_y
        parts.append(f'<line x1="{left}" y1="{y:.2f}" x2="{width-right}" y2="{y:.2f}" stroke="#e1e8eb" stroke-width="1"/>')
        parts.append(f'<text x="{left-8}" y="{y+4:.2f}" text-anchor="end" font-size="10" fill="#536c7e">' + escape(number_text(tick)) + '</text>')
    if chart['kind'] == 'bar':
        parts.append(f'<line x1="{left}" y1="{zero_y:.2f}" x2="{width-right}" y2="{zero_y:.2f}" stroke="#96aaba"/>')
        step = usable_x / len(rows)
        for i in available:
            row, x, y = rows[i], xs[i], ys[i]
            color = '#c4242a' if Decimal(row['plot_decimal']) < 0 else '#276289'
            tip = escape(row['period_end'] + ' · ' + row['label'] + ' · ' + row['text'])
            parts.append(f'<rect data-row="{i}" tabindex="0" role="button" x="{x-step*0.22:.2f}" y="{min(y,zero_y):.2f}" width="{step*0.44:.2f}" height="{max(abs(y-zero_y),1):.2f}" fill="{color}"><title>{tip}</title></rect>')
            label_y = y - 10 if Decimal(row['plot_decimal']) >= 0 else y + 18
            parts.append(f'<text x="{x:.2f}" y="{label_y:.2f}" text-anchor="middle" font-size="11" fill="#244459">' + escape(row['display_value']) + '</text>')
    else:
        segment = []
        for i, row in enumerate(rows):
            if row['state'] == 'available':
                segment.append(i)
                continue
            if len(segment) > 1:
                parts.append('<polyline points="' + ' '.join(f'{xs[j]:.2f},{ys[j]:.2f}' for j in segment) + '" fill="none" stroke="#276289" stroke-width="2"/>')
            segment = []
        if len(segment) > 1:
            parts.append('<polyline points="' + ' '.join(f'{xs[j]:.2f},{ys[j]:.2f}' for j in segment) + '" fill="none" stroke="#276289" stroke-width="2"/>')
        for i in available:
            row = rows[i]
            tip = escape(row['period_end'] + ' · ' + row['text'])
            parts.append(f'<circle data-row="{i}" tabindex="0" role="button" cx="{xs[i]:.2f}" cy="{ys[i]:.2f}" r="4" fill="#276289"><title>{tip}</title></circle>')
        i = available[-1]
        parts.append(f'<text x="{xs[i]:.2f}" y="{ys[i]-12:.2f}" text-anchor="end" font-size="12" fill="#244459">' + escape(rows[i]['display_number']) + '</text>')
    if chart['kind'] == 'bar':
        x_indices = list(range(len(rows)))
    else:
        x_indices = sorted(set((0, len(rows) // 2, len(rows) - 1))) if not mobile else sorted(set((0, len(rows) - 1)))
    for i in x_indices:
        label = rows[i]['short_label'] if chart['kind'] == 'bar' else rows[i]['period_end']
        anchor = 'start' if i == 0 else 'end' if i == len(rows) - 1 else 'middle'
        y = height - 25 if mobile else height - 36
        transform = '' if mobile else ' transform="rotate(-20 ' + f'{xs[i]:.2f} {y:.2f}' + ')"'
        parts.append(f'<text x="{xs[i]:.2f}" y="{y}" text-anchor="{anchor}"{transform} font-size="10" fill="#536c7e">' + escape(label) + '</text>')
    parts.append('</svg>')
    return ''.join(parts)


def _chart(metric, label, kind, topic, rows):
    available = [row for row in rows if row['state'] == 'available']
    if not available or len({(row['unit'], row['currency'], row['display_unit']) for row in available}) != 1:
        return None
    note = ('零基线；空缺不作零。' if kind == 'bar'
            else '纵轴按已保存范围显示；实际日期间隔；缺失不连线。')
    chart = {'chart_id': 'chart_' + document_hash({'metric': metric, 'points': [r['point_hash'] for r in rows]})[:16],
             'metric': metric, 'label': label, 'kind': kind, 'topic': topic, 'rows': rows,
             'omitted_periods': [], 'unknown_periods': [r['period_end'] for r in rows if r['state'] != 'available'],
             'note': note}
    chart['asset_name'] = 'charts/' + chart['chart_id'] + '.svg'
    chart['svg'] = _svg(chart)
    chart['svg_sha256'] = sha256(chart['svg'].encode()).hexdigest()
    chart['mobile_asset_name'] = 'charts/' + chart['chart_id'] + '-mobile.svg'
    chart['mobile_svg'] = _svg(chart, mobile=True)
    chart['mobile_svg_sha256'] = sha256(chart['mobile_svg'].encode()).hexdigest()
    return chart


def build_charts(report, reading):
    periods = {p['period_end']: p for p in report['periods']}
    latest = reading['latest_period_end']
    charts = []

    def add(metric, label, kind, topic, rows):
        if rows is None:
            return
        chart = _chart(metric, label, kind, topic, rows)
        if chart is not None:
            charts.append(chart)

    current = periods.get(latest, {})
    rows = []
    for metric in GROWTH:
        cell = current.get('metrics', {}).get(metric)
        if cell:
            rows.append(_row(cell, metric, report))
    add('latest_ttm_yoy', '最近12个月主要指标同比', 'bar', 'profitability_growth', rows)

    for metric, label, topic in (
            ('revenue_ttm', '营业收入最近12个月历史', 'profitability_growth'),
            ('operating_cash_flow_ttm', '经营活动净现金流最近12个月历史', 'cashflow_quality'),
            ('debt_ratio', '资产负债率历史', 'debt_liquidity'),
            ('current_ratio', '流动比率历史', 'debt_liquidity')):
        rows = [_row(p['metrics'][metric], metric, report) for p in sorted(report['periods'], key=lambda p: p['period_end']) if metric in p.get('metrics', {})]
        if sum(row['state'] == 'available' for row in rows) >= 3:
            add(metric, label, 'line', topic, rows)

    # Insert the same-YTD cash/profit comparison before the cash trend.
    pair = []
    for field in ('operating_cash_flow', 'net_profit'):
        matches = [row for row in report.get('field_evidence', {}).values()
                   if row.get('field') == field and row.get('period_end') == latest]
        if len(matches) == 1:
            cell = matches[0]
            pair.append(_row(cell, field, report))
    if len(pair) == 2 and all(row['state'] == 'available' for row in pair) and len({(r['currency'], r['unit']) for r in pair}) == 1:
        chart = _chart('latest_ytd_cash_profit', '累计经营现金流与合并净利润', 'bar', 'cashflow_quality', pair)
        if chart is not None:
            charts.insert(2 if len(charts) > 1 else len(charts), chart)
    return charts
