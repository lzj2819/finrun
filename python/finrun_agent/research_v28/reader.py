"""Versioned reader selection; the complete approved evidence stays in the tree."""
from copy import deepcopy
import hashlib
from html import escape
from datetime import date
from decimal import Decimal, localcontext

from .reading import build_reading, LIMITS
from .formatting import format_fact, reason_label, number_text
from ..research_validation import document_hash
from ..model import AgentError

VERSION = 'research-reading.2.0'
TOPICS = (('profitability_growth', '收入与利润', ('revenue_ttm', 'parent_net_profit_ttm', 'net_profit_ttm')),
          ('cashflow_quality', '现金流', ('operating_cash_flow_ttm',)),
          ('debt_liquidity', '负债与流动性', ('debt_ratio', 'current_ratio')))


def reader_svg(chart, *, mobile=False):
    """Both layouts use every approved point and the original date spacing."""
    rows = chart['rows']
    width, height, left, right = (390, 390, 55, 45) if mobile else (960, 350, 70, 45)
    top, bottom = 82, height - 85
    dates = [date.fromisoformat(r['period_end']).toordinal() for r in rows]
    values = [Decimal(r['plot_decimal']) for r in rows]
    low, high = min(Decimal(0), *values), max(Decimal(0), *values)
    if low<0<high:
        extent=max(abs(low),high);low,high=-extent,extent
        ticks={-extent,Decimal(0),extent}
    elif low<0:
        ticks={low,low/2,Decimal(0)}
    else:
        ticks={Decimal(0),high/2,high}
    span = high - low or Decimal(1)
    low -= span * Decimal('.15'); high += span * Decimal('.2')
    with localcontext() as ctx:
        ctx.prec = 300
        xs = [left + float(Decimal(d-dates[0])/Decimal(dates[-1]-dates[0] or 1))*(width-left-right) for d in dates]
        ys = [top + float((high-v)/(high-low))*(bottom-top) for v in values]
        zero = top + float(high/(high-low))*(bottom-top)
    title = chart['label'] + '（' + rows[0]['display_unit'] + '）'
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" role="img">',
             '<title>'+escape(title)+'</title>', '<desc>按实际日期绘制；空缺不作为零。</desc>',
             f'<rect width="{width}" height="{height}" fill="#f7f9fc"/>',
             f'<text x="20" y="26" font-size="16" fill="#173c55">'+escape(chart['label'])+'</text>',
             f'<text x="20" y="48" font-size="12" fill="#536c7e">'+escape(rows[0]['display_unit'])+'</text>',
             f'<line x1="{left}" y1="{zero:.2f}" x2="{width-right}" y2="{zero:.2f}" stroke="#96aaba"/>']
    for tick in sorted(ticks):
        with localcontext() as ctx:
            ctx.prec=300
            y=top+float((high-tick)/(high-low))*(bottom-top)
        parts.append(f'<text x="{left-8}" y="{y+4:.2f}" text-anchor="end" font-size="10" fill="#536c7e">'+escape(number_text(tick))+'</text>')
    if chart['kind'] == 'line':
        points = ' '.join(f'{x:.2f},{y:.2f}' for x,y in zip(xs,ys))
        parts.append(f'<polyline points="{points}" fill="none" stroke="#276289" stroke-width="2"/>')
    for index,(row,x,y) in enumerate(zip(rows,xs,ys)):
        tip = escape(row['period_end']+' · '+row['text'])
        if chart['kind'] == 'bar':
            parts.append(f'<rect x="{x-7:.2f}" y="{min(y,zero):.2f}" width="14" height="{max(abs(y-zero),1):.2f}" fill="#276289"><title>{tip}</title></rect>')
        else:
            parts.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="4" fill="#276289"><title>{tip}</title></circle>')
        # Dense mobile plots retain all points, but label only endpoints to avoid collisions.
        if not mobile or index in (0,len(rows)-1):
            parts.append(f'<text x="{x:.2f}" y="{y-12:.2f}" text-anchor="middle" font-size="12" fill="#244459">{escape(row["display_value"])}</text>')
            parts.append(f'<text x="{x:.2f}" y="{height-48}" text-anchor="end" transform="rotate(-25 {x:.2f} {height-48})" font-size="11" fill="#536c7e">{row["period_end"]}</text>')
    parts.append('</svg>')
    return ''.join(parts)


def reader_reason(code):
    """Reader-only language; keep legacy reason rendering unchanged."""
    return {
        'nonpositive_denominator':'分母不为正，无法按现有定义计算',
        'relation_dependency_unknown':'所需的同期现金流或合并利润数据未能确认',
        'relation_period_mismatch':'相关指标的实际期间不一致或尚未确认',
        'relation_scope_mismatch':'相关指标的币种或合并范围不一致或尚未确认',
    }.get(code, reason_label(code)).replace('unknown','无法确认')


def direction_summary(predicate):
    signs=predicate.removeprefix('growth_').split('_')
    words={'positive':'增长','negative':'下降','zero':'持平'}
    if signs[0]==signs[1]:return '收入与归母净利润最近12个月同比均'+words[signs[0]]+'。'
    return '收入与归母净利润最近12个月同比分别'+words[signs[0]]+'、'+words[signs[1]]+'。'


def escape_reader_text(text):
    """Identical to the Go exporter: external text never becomes Markdown markup."""
    text=escape(str(text),quote=False).replace('\r',' ').replace('\n',' ')
    return ''.join('\\'+c if c in '\\`*_{}[]()#!|' else c for c in text)


def build_reader(report, *, semantics=None):
    result=build_reading(report,semantics=semantics)
    result.pop('content_hash')
    result.update(schema_version=VERSION,policy_version='reading-policy.2.0')
    latest=result['latest_period_end'];blocks=result['blocks']
    facts={f['fact_id']:f for f in report['research']['analyst']['facts']}
    by_statement={sid:b for b in blocks for sid in b['source_statement_ids']}
    usage={b['block_id']:set() for b in blocks}
    def use(block,channel):
        usage[block['block_id']].add(channel)
        return block['source_statement_ids']
    def latest_block(prefix):
        return next((b for b in blocks if b['predicate'].startswith(prefix) and all(facts[f]['period_end']==latest for f in b['fact_ids'])),None)
    def support(fid):
        candidates=[b for b in blocks if fid in b['fact_ids'] and b['predicate']!='formula_definition']
        rank=lambda b:(0 if b['predicate'].startswith('value_') or b['predicate']=='missing_dependency' else 1,b['block_id'])
        return min(candidates,key=rank) if candidates else None
    def number(metric):
        row=next(r for r in result['key_metrics'] if r['metric']==metric)
        if row['value'] is None or support(row['fact_id']) is None:return None
        row=deepcopy(row)
        if row['yoy'] and support(row['yoy']['fact_id']) is None:row['yoy']=None
        return row
    def describe(row,section_ids, *, include_yoy=True):
        value=row['value'];label=row['label'].replace(' TTM','')
        section_ids.update(use(support(row['fact_id']),'text'))
        if row['state']=='unknown':return label+'暂不能确认（'+reader_reason(value['reason'])+'）'
        text=label+'为'+value['text']
        if include_yoy and row['yoy']:
            yoy=row['yoy'];section_ids.update(use(support(yoy['fact_id']),'text'))
            text+='，同比'+yoy['text'] if yoy['state']=='available' else '，同比暂不能确认（'+reader_reason(yoy['reason'])+'）'
        return text
    # Only an approved R1 or approved sign predicate supports the opening's direction.
    opening=[];opening_ids=set();growth=latest_block('growth_')
    if growth:
        opening.append(direction_summary(growth['predicate']));opening_ids.update(use(growth,'opening'))
    cf_sign=next((b for b in blocks if b['predicate'] in ('value_positive','value_negative','value_zero') and len(b['fact_ids'])==1 and facts[b['fact_ids'][0]]['metric_ref']==latest+':operating_cash_flow_ttm_yoy'),None)
    if cf_sign:
        word={'value_positive':'为正','value_negative':'为负','value_zero':'为零'}[cf_sign['predicate']]
        opening.append('经营净现金流最近12个月同比'+word+'。');opening_ids.update(use(cf_sign,'opening'))
    if not opening:opening.append('本期未形成可概括收入、利润或现金流同比方向的获准结论。')
    sections=[]
    for topic,title,_ in TOPICS:
        paragraphs=[];ids=set();summary='';handled=set()
        if topic=='profitability_growth':
            revenue,profit=number('revenue_ttm'),number('parent_net_profit_ttm')
            if revenue:
                summary='最近12个月，'+describe(revenue,ids)+'。';handled.add(revenue['fact_id'])
            if profit:
                paragraphs.append('同一滚动期间，'+describe(profit,ids)+'。');handled.add(profit['fact_id'])
            consolidated=number('net_profit_ttm')
            # Available consolidated profit is secondary; retain its important unknown boundary.
            if consolidated and consolidated['state']=='unknown':
                paragraphs.append('最近12个月的'+describe(consolidated,ids,include_yoy=False)+'，不以归母利润代替。');handled.add(consolidated['fact_id'])
        elif topic=='cashflow_quality':
            row=number('operating_cash_flow_ttm')
            if row:
                summary='最近12个月，'+describe(row,ids)+'。';handled.add(row['fact_id'])
            relation=latest_block('cashflow_')
            if relation:
                # Approved R2 text contains the confirmed start/end, scope and difference.
                paragraphs.append(relation['text'].replace('。不将累计期间与TTM混用。','。'))
                ids.update(use(relation,'text'))
            else:
                relations=[b for b in blocks if b['topic']==topic and b['predicate']=='relation_unavailable' and any(facts[f]['period_end']==latest for f in b['fact_ids'])]
                if relations:
                    reasons=sorted({reader_reason(b['reason']) for b in relations})
                    paragraphs.append('经营净现金流与合并净利润的累计关系暂不能判断（'+'；'.join(reasons)+'）。')
                    for b in relations:ids.update(use(b,'text'))
        else:
            rows=[r for metric in ('debt_ratio','current_ratio') if (r:=number(metric))]
            if rows:
                summary='截至'+latest+'，'+'；'.join(describe(r,ids) for r in rows)+'。';handled.update(r['fact_id'] for r in rows)
        # Current primary unknowns are stated once beside their topic. Secondary debt
        # details and gross margin are grouped by exact reason, never inferred from silence.
        limits={}
        for b in blocks:
            if b['topic']!=topic or b['predicate']!='missing_dependency':continue
            members=[facts[f] for f in b['fact_ids']]
            current=[f for f in members if f['period_end']==latest and f['fact_id'] not in handled]
            if not current:continue
            if topic=='cashflow_quality':continue # R2 boundary or primary row already states the reader-relevant limit
            labels={result['evidence_index'][f['fact_id']]['display']['label'].replace(' TTM','') for f in current}
            # Do not repeat a missing yoy already displayed with its primary amount.
            labels={label for label in labels if not label.endswith('同比')}
            if not labels:continue
            limits.setdefault(reader_reason(b['reason']),{'labels':set(),'blocks':[]})['labels'].update(labels)
            limits[reader_reason(b['reason'])]['blocks'].append(b)
        for reason,item in limits.items():
            paragraphs.append('、'.join(sorted(item['labels']))+'暂不能确认（'+reason+'）。')
            for b in item['blocks']:ids.update(use(b,'text'))
        if not summary and paragraphs:
            summary=paragraphs.pop(0)
        if summary:
            sections.append({'topic':topic,'title':title,'summary':summary,'paragraphs':paragraphs,'source_statement_ids':sorted(ids),'chart_ids':[]})
    charts=[]
    for original in result['charts']:
        topic='profitability_growth' if original['metric']=='revenue_ttm' else 'cashflow_quality'
        section=next((s for s in sections if s['topic']==topic),None)
        if section is None:continue
        chart=deepcopy(original);chart['label']=chart['label'].replace(' TTM','最近12个月')
        chart['note']='按实际日期展示，空缺不作零。'
        chart['svg']=reader_svg(chart);chart['mobile_svg']=reader_svg(chart,mobile=True)
        chart['svg_sha256']=hashlib.sha256(chart['svg'].encode()).hexdigest()
        chart['mobile_asset_name']=chart['asset_name'].replace('.svg','-mobile.svg')
        chart['mobile_svg_sha256']=hashlib.sha256(chart['mobile_svg'].encode()).hexdigest()
        for row in chart['rows']:
            for sid in row['source_statement_ids']:use(by_statement[sid],'chart_point')
        for sid in chart['edge_statement_ids']:use(by_statement[sid],'chart_edge')
        charts.append(chart);section['chart_ids'].append(chart['chart_id'])
    result['charts']=charts
    model_note='受控模拟模型报告，仅供离线验证。' if report['metadata']['model_mode']=='mock' else '真实模型选择，数值与引用经程序核验。'
    source_note={'sample':'样例财务数据。','online':'使用已保存的在线来源财务数据。'}.get(report['source_mode'],'来源类别未确认。')
    result['reader']={'title':report['company']['name'],'period':latest,'provenance':model_note+source_note,
        'opening':''.join(opening),'opening_source_statement_ids':sorted(opening_ids),'sections':sections,
        'notes':'金额保留原币，不自动换汇。最近12个月为滚动期间；累计金额以文中实际起止日期为准，时点比率以报告日为准。未列内容不表示数值为零或已完成分析。',
        'selection_log':[{'block_id':b['block_id'],'selected':bool(usage[b['block_id']]),'channels':sorted(usage[b['block_id']]),'reason':'displayed_support' if usage[b['block_id']] else 'historical_or_definition_or_secondary_detail'} for b in blocks]}
    result['content_hash']=document_hash(result)
    return result


def validate_reader(report, reading, *, semantics=None):
    if reading!=build_reader(report,semantics=semantics):raise AgentError('RESEARCH_READING_MISMATCH')
    return reading


def reader_markdown(report, reading):
    reader=reading['reader'];charts={c['chart_id']:c for c in reading['charts']};safe=escape_reader_text
    lines=['# '+safe(reader['title']),'','实际报告期：'+safe(reader['period']),'',safe(reader['provenance']),'',safe(reader['opening']),'']
    for section in reader['sections']:
        lines+=['## '+safe(section['title']),'',safe(section['summary']),'']
        for p in section['paragraphs']:lines += [safe(p),'']
        for cid in section['chart_ids']:
            chart=charts[cid];lines+=['!['+safe(chart['label'])+']('+chart['mobile_asset_name']+')','',safe(chart['note']),'']
    lines+=['## 阅读说明','',safe(reader['notes']),'']
    return '\n'.join(lines)


