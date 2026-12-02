"""Small, deterministic SVG exports. No plotting dependency or external assets."""
from datetime import date
from decimal import Decimal, localcontext
from html import escape
from ..research_validation import document_hash


def svg_for(chart):
    rows = chart['rows']
    dates = [date.fromisoformat(r['period_end']).toordinal() for r in rows]
    values = [Decimal(r['plot_decimal']) for r in rows]
    low, high = min([Decimal(0), *values]), max([Decimal(0), *values])
    span = high - low or Decimal(1)
    low -= span * Decimal('.12')
    high += span * Decimal('.2')
    width, height, left, right, top, bottom = 960, 330, 76, 40, 65, 83
    usable_x, usable_y = width-left-right, height-top-bottom
    with localcontext() as context:
        context.prec = 300
        xs = [left + float(Decimal(d-dates[0]) / Decimal(dates[-1]-dates[0] or 1))*usable_x for d in dates]
        ys = [top + float((high-v)/(high-low))*usable_y for v in values]
        zero = top + float(high/(high-low))*usable_y
    title = chart['label'] + '（' + rows[0]['display_unit'] + '）'
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" role="img">',
             '<title>' + escape(title) + '</title>',
             '<desc>实际报告日期；仅已接受结论的数据。精确值与缺失说明见同源表格。</desc>',
             f'<rect width="{width}" height="{height}" fill="#f7f9fc"/>',
             f'<text x="{left}" y="28" font-size="18" fill="#173c55">' + escape(title) + '</text>',
             f'<line x1="{left}" y1="{zero:.2f}" x2="{width-right}" y2="{zero:.2f}" stroke="#96aaba"/>']
    if chart['kind'] == 'line':
        points = ' '.join(f'{x:.2f},{y:.2f}' for x, y in zip(xs, ys))
        parts.append(f'<polyline points="{points}" fill="none" stroke="#276289" stroke-width="2"/>')
    for index, (row, x, y) in enumerate(zip(rows, xs, ys)):
        color = '#a75b35' if values[index] < 0 else '#276289'
        tip = escape(row['period_end'] + ' · ' + row['text'] + '；精确值 ' + row['raw_decimal'])
        if chart['kind'] == 'bar':
            parts.append(f'<rect data-row="{index}" tabindex="0" role="button" x="{x-12:.2f}" y="{min(y,zero):.2f}" width="24" height="{max(abs(y-zero),1):.2f}" fill="{color}"><title>{tip}</title></rect>')
        else:
            parts.append(f'<circle data-row="{index}" tabindex="0" role="button" cx="{x:.2f}" cy="{y:.2f}" r="5" fill="{color}"><title>{tip}</title></circle>')
        label_y = y + 22 if values[index] < 0 else y - 12
        parts.append(f'<text x="{x:.2f}" y="{label_y:.2f}" text-anchor="middle" font-size="11" fill="#244459">{escape(row["display_value"])}</text>')
        parts.append(f'<text x="{x:.2f}" y="{height-bottom+30}" text-anchor="end" transform="rotate(-20 {x:.2f} {height-bottom+30})" font-size="11" fill="#536c7e">{row["period_end"]}</text>')
    parts.append(f'<text x="{left}" y="{height-13}" font-size="11" fill="#536c7e">' + escape(chart['note']) + '</text></svg>')
    return ''.join(parts)


def build_charts(facts, statements, evidence, all_dates):
    """A line requires an accepted, comparable edge for every consecutive pair."""
    by_ref = {f['metric_ref']: f for f in facts}
    result = []
    for metric in ('revenue_ttm', 'operating_cash_flow_ttm_yoy', 'operating_cash_flow_ttm'):
        points, edges = {}, {}
        for statement in statements:
            predicate = statement['predicate']
            if predicate not in ('value_available', 'value_positive', 'value_negative', 'value_zero', 'period_higher', 'period_lower', 'period_equal'):
                continue
            members = [next(f for f in facts if f['fact_id'] == fid) for fid in statement['fact_ids']]
            for fact in members:
                if fact['metric_ref'].split(':', 1)[1] == metric and fact['state'] == 'available':
                    points.setdefault(fact['metric_ref'], []).append(statement['statement_id'])
            if predicate.startswith('period_') and statement['comparison_state'] == 'comparable' and all(f['metric_ref'].endswith(':' + metric) for f in members):
                edges[tuple(f['metric_ref'] for f in members)] = statement['statement_id']
        refs = sorted(points)
        if len(refs) < 3:
            continue
        rows = []
        for ref in refs:
            fact = by_ref[ref]
            formatted = evidence[fact['fact_id']]['display']
            with localcontext() as context:
                context.prec = 300
                scale = Decimal(formatted['display_scale'])
                plot_value = str(Decimal(fact['value_decimal']) * scale)
            rows.append({**formatted, 'fact_id': fact['fact_id'], 'source_statement_ids': sorted(set(points[ref])),
                         'evidence_refs': fact['evidence_refs'], 'plot_decimal': plot_value})
        if len({(r['unit'], r['currency'], r['display_unit']) for r in rows}) != 1:
            continue
        selected_edges = [edges.get((a, b)) for a, b in zip(refs, refs[1:])]
        kind = 'bar' if metric.endswith('_yoy') else 'line' if all(selected_edges) else 'dot'
        chart = {'chart_id': 'chart_' + document_hash({'refs': refs, 'points': points, 'edges': selected_edges})[:16],
                 'metric': metric, 'label': rows[0]['label'], 'kind': kind, 'rows': rows,
                 'edge_statement_ids': selected_edges if kind == 'line' else [],
                 'omitted_periods': sorted(set(all_dates) - {r['period_end'] for r in rows}),
                 'unknown_periods': sorted(f['period_end'] for f in facts if f['metric_ref'].endswith(':' + metric) and f['state'] == 'unknown'),
                 'note': '实际日期间隔；未选期间不补点，缺失不补零；同源表格保留精确值。'}
        # Do not bridge across an explicitly unknown selected observation.
        if kind == 'line' and chart['unknown_periods']:
            chart['kind'] = 'dot'
            chart['edge_statement_ids'] = []
        chart['svg'] = svg_for(chart)
        chart['asset_name'] = 'charts/' + chart['chart_id'] + '.svg'
        chart['svg_sha256'] = __import__('hashlib').sha256(chart['svg'].encode('utf-8')).hexdigest()
        result.append(chart)
        if len(result) == 2:
            break
    return result
