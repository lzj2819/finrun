"""Explicit local projection of an existing accepted report; no workflow dispatch."""
from copy import deepcopy
from html import escape
import io
import re
import zipfile

from .research_validation import document_hash
from .research_v28.reader import escape_reader_text
from .research_v28.formatting import format_fact, reason_label

VERSION = 'research-reading.3.0'
TITLES = {'profitability_growth': '收入与利润', 'cashflow_quality': '现金流', 'debt_liquidity': '负债与流动性'}
QUESTIONS = {
    'latest_scale': '最近12个月的收入、归母利润、合并利润和经营净现金流分别是多少？',
    'latest_change': '这些最近12个月指标的同比方向如何？',
    'liquidity': '报告日的资产负债率与流动比率是多少？',
    'availability': '借款、货币资金、总负债、毛利率和现金流关系所需数据是否齐全？',
    'cashflow_gap': '同期累计经营净现金流与合并利润差额的方向如何？',
    'cashflow_relation': '同一累计期间的现金流与合并利润有何数值关系？',
    'growth_direction': '收入与归母利润最近12个月的同比方向是否一致？',
    'history': '选定历史报告日之间，最近12个月收入和现金流如何变化？',
}


def validate_parent(report):
    reading = report['reading']
    content = {k: v for k, v in reading.items() if k != 'content_hash'}
    core = {k: v for k, v in report.items() if k not in ('reading', 'published_at')}
    core.update(formal_report=False, status='validated_candidate')
    findings = report['research']['analyst']
    review = report['research']['reviewer']
    accepted = {d['target_id'] for d in review['decisions'] if d['decision'] == 'accept'}
    if (reading['schema_version'] != 'research-reading.2.0' or review['status'] != 'pass'
            or document_hash(content) != reading['content_hash']
            or document_hash(core) != reading['source_report_hash']
            or document_hash(findings) != reading['findings_hash']
            or reading['snapshot_hash'] != report['input_hash']
            or any(s['statement_id'] not in accepted for s in findings['statements'])
            or any(q['question_id'] not in accepted for q in findings['question_results'])):
        raise ValueError('reading3 parent mismatch')
    return accepted


def build_projection(report):
    accepted = validate_parent(report)
    old = report['reading']; facts = {f['fact_id']: f for f in report['research']['analyst']['facts']}
    sections = [{'topic': topic, 'title': title, 'claims': [], 'chart_ids': [c['chart_id'] for c in old['charts'] if ('profitability_growth' if c['metric'] == 'revenue_ttm' else 'cashflow_quality') == topic]} for topic, title in TITLES.items()]; claims = []; serial = 0
    def claim(text, ids, location, block_ids=()):
        nonlocal serial
        serial += 1
        if not set(ids) <= accepted: raise ValueError('unaccepted claim')
        row = {'claim_id': 'claim_' + str(serial), 'text': text,
               'source_statement_ids': sorted(set(ids)), 'block_ids': list(block_ids), 'location': location}
        claims.append(row); return row
    summary = []
    by_topic = {s['topic']: s for s in sections}
    historical = []
    locations = {}
    handled = set()
    def add(text, blocks, topic, target=None):
        row = claim(text, [sid for b in blocks for sid in b['source_statement_ids']], topic, [b['block_id'] for b in blocks])
        (target if target is not None else by_topic[topic]['claims']).append(row)
        for b in blocks:
            locations[b['block_id']] = row['claim_id']; handled.add(b['block_id'])
        return row
    def label(f):
        text = format_fact(f)['label']
        return '最近12个月' + text.replace(' TTM', '') if ' TTM' in text else text
    def value(f): return format_fact(f)['text'].replace('unknown', '无法确认')
    # Each paragraph cites only the blocks it actually restates.
    for metric in ('revenue_ttm', 'parent_net_profit_ttm', 'net_profit_ttm', 'operating_cash_flow_ttm', 'gross_margin', 'debt_ratio', 'current_ratio', 'monetary_funds', 'total_liabilities', 'noncurrent_liabilities_due_one_year'):
        matching = [b for b in old['blocks'] if len(b['fact_ids']) == 1 and facts[b['fact_ids'][0]]['metric_ref'] == old['latest_period_end'] + ':' + metric and b['predicate'].startswith('value_')]
        if not matching: continue
        b = matching[0]; f = facts[b['fact_ids'][0]]
        rates = [x for x in old['blocks'] if len(x['fact_ids']) == 1 and facts[x['fact_ids'][0]]['metric_ref'] == f['metric_ref'] + '_yoy' and x['predicate'].startswith('value_')]
        if metric.endswith('_ttm'): text = '截至' + f['period_end'] + '的最近12个月，' + label(f).replace('最近12个月', '') + '为' + value(f)
        elif metric == 'gross_margin':
            contexts = old['evidence_index'][f['fact_id']]['source_contexts'].values()
            spans = {(c.get('period_start'), c.get('period_end')) for c in contexts if c.get('basis') == 'year_to_date' and c.get('period_start')}
            period = next(iter(spans)) if len(spans) == 1 else None
            text = (period[0] + '至' + period[1] + '累计期间' if period else '截至' + f['period_end'] + '，按已保存口径') + '，毛利率为' + value(f)
        else: text = '截至' + f['period_end'] + '，' + label(f) + '为' + value(f)
        if rates: text += '，同比' + value(facts[rates[0]['fact_ids'][0]])
        add(text + '。', matching + rates, b['topic'])
    for b in old['blocks']:
        if b['predicate'].startswith('growth_'):
            members = [facts[fid] for fid in b['fact_ids']]
            add('最近12个月，收入与归母净利润同比分别为' + '、'.join(value(f) for f in members) + '。', [b], 'summary', summary)
        elif b['predicate'].startswith('cashflow_'):
            supports = [x for x in old['blocks'] if set(x['fact_ids']) <= set(b['fact_ids']) and x['predicate'].startswith('value_')]
            add(b['text'].replace('。不将累计期间与TTM混用。', '。'), [b] + supports, 'cashflow_quality')
    cf = next((b for b in old['blocks'] if len(b['fact_ids']) == 1 and facts[b['fact_ids'][0]]['metric_ref'].endswith(':operating_cash_flow_ttm_yoy') and b['predicate'] in ('value_positive', 'value_negative', 'value_zero')), None)
    if cf: summary.append(claim('经营净现金流最近12个月同比为' + value(facts[cf['fact_ids'][0]]) + '。', cf['source_statement_ids'], 'summary'))
    relation = next((b for b in old['blocks'] if b['predicate'].startswith('cashflow_')), None)
    if relation: summary.append(claim(relation['text'].split('；')[0] + '。', relation['source_statement_ids'], 'summary'))
    for b in old['blocks']:
        if b['block_id'] in handled: continue
        topic = b['topic']
        if b['predicate'].startswith('period_'):
            a, z = [facts[fid] for fid in b['fact_ids']]
            text = '截至' + z['period_end'] + '的' + label(z) + '为' + value(z) + '，' + {'period_higher':'高于', 'period_lower':'低于', 'period_equal':'等于'}[b['predicate']] + '截至' + a['period_end'] + '的' + value(a) + '。'
            dates = sorted({facts[fid]['period_end'] for x in old['blocks'] if x['predicate'].startswith('period_') and x['topic'] == topic for fid in x['fact_ids']})
            adjacent = abs(dates.index(z['period_end']) - dates.index(a['period_end'])) == 1
            add(text, [b], topic if adjacent else 'historical_comparisons', None if adjacent else historical)
        elif b['predicate'] == 'missing_dependency':
            f = facts[b['fact_ids'][0]]
            add('截至' + f['period_end'] + '，' + label(f) + '暂不能确认（' + reason_label(f['reason']) + '），不能以缺失表示零。', [b], topic)
        else:
            raise ValueError('unsupported reading3 predicate: ' + b['predicate'])
    # Merge same-period support into paragraphs; do not merge their evidence away.
    def merge_metrics(topic, metrics):
        nonlocal serial
        rows = [c for c in by_topic[topic]['claims'] if c['block_ids'] and all(
            facts[fid]['metric_ref'].split(':', 1)[1].removesuffix('_yoy') in metrics
            for b in old['blocks'] if b['block_id'] in c['block_ids'] for fid in b['fact_ids'])
            and not any(b['predicate'].startswith('period_') for b in old['blocks'] if b['block_id'] in c['block_ids'])]
        if len(rows) < 2: return
        text = rows[0]['text'].rstrip('。')
        for row in rows[1:]:
            tail = re.sub(r'^截至[^，]+，', '', row['text']).rstrip('。')
            text += '；' + tail
        blocks = [b for b in old['blocks'] if any(b['block_id'] in row['block_ids'] for row in rows)]
        index = by_topic[topic]['claims'].index(rows[0])
        for row in rows:
            by_topic[topic]['claims'].remove(row); claims.remove(row)
        # Keep ids stable and unique even after removing superseded paragraphs.
        serial += 1
        row = {'claim_id': 'claim_' + str(serial), 'text': text + '。',
               'source_statement_ids': sorted({sid for b in blocks for sid in b['source_statement_ids']}),
               'block_ids': [b['block_id'] for b in blocks], 'location': topic}
        claims.append(row); by_topic[topic]['claims'].insert(index, row)
        for b in blocks: locations[b['block_id']] = row['claim_id']
    merge_metrics('profitability_growth', {'revenue_ttm', 'parent_net_profit_ttm', 'net_profit_ttm'})
    merge_metrics('debt_liquidity', {'debt_ratio', 'current_ratio'})
    merge_metrics('debt_liquidity', {'monetary_funds', 'total_liabilities', 'noncurrent_liabilities_due_one_year'})
    missing = [b for b in old['blocks'] if b['predicate'] == 'missing_dependency' and b['topic'] == 'debt_liquidity']
    if len(missing) > 1 and len({b['reason'] for b in missing}) == 1:
        rows = [c for c in by_topic['debt_liquidity']['claims'] if set(c['block_ids']) <= {b['block_id'] for b in missing}]
        for row in rows: by_topic['debt_liquidity']['claims'].remove(row); claims.remove(row)
        add('截至' + old['latest_period_end'] + '，' + '、'.join(label(facts[b['fact_ids'][0]]) for b in missing) + '均暂不能确认（' + reason_label(missing[0]['reason']) + '），缺失不代表零。', missing, 'debt_liquidity')
    evidence = []
    for fid, item in old['evidence_index'].items():
        value = item['display']; metric = value['metric_ref'].split(':', 1)[1]
        contexts = list(item['source_contexts'].values())
        scopes = {c.get('scope') for c in contexts}
        scope = '归属于母公司股东' if metric.startswith('parent_net_profit') else '合并报表' if scopes == {'consolidated'} else '范围以已保存字段为准'
        if '_ttm' in metric:
            period = '截至' + value['period_end'] + '的最近12个月' + ('的同比' if metric.endswith('_yoy') else '')
        elif metric.startswith('cashflow_profit'):
            intervals = item['intervals']
            spans = {(i.get('period_start'), i.get('period_end')) for i in intervals if i.get('basis') == 'year_to_date' and i.get('period_start')}
            span = next(iter(spans)) if len(spans) == 1 else None
            period = span[0] + '至' + span[1] + '，累计期间' if span else '截至' + value['period_end'] + '，累计起止尚不能统一确认'
        elif metric == 'gross_margin':
            spans = {(c.get('period_start'), c.get('period_end')) for c in contexts if c.get('basis') == 'year_to_date' and c.get('period_start')}
            span = next(iter(spans)) if len(spans) == 1 else None
            period = span[0] + '至' + span[1] + '，累计期间' if span else '截至' + value['period_end'] + '，期间口径以保存字段为准'
        else: period = value['period_end'] + '，报告日时点'
        providers = sorted({c.get('provider') for c in contexts if c.get('provider')})
        urls = sorted({c.get('source_url') for c in contexts if c.get('source_url')})
        source = '已保存在线财务字段' if report['source_mode'] == 'online' else '样例财务字段'
        if providers: source += '；' + '、'.join(providers)
        if urls: source += '；' + '、'.join(urls)
        ids = sorted({sid for b in old['blocks'] if fid in b['fact_ids'] for sid in b['source_statement_ids']})
        evidence.append({'fact_id': fid, 'label': value['label'].replace(' TTM', '最近12个月'),
            'value': value['text'].replace('unknown', '无法确认'), 'raw_value': value['raw_decimal'], 'raw_unit': '倍' if metric in ('current_ratio', 'cashflow_profit_coverage') else {'native_currency_unit': '元（原币）', 'ratio': '比例值（1表示100%）'}.get(value['unit'], value['unit']),
            'currency': {'CNY': '人民币', 'USD': '美元', 'HKD': '港元'}.get(value['currency'], value['currency'] or '未确认'),
            'period': period, 'scope': scope, 'source': source, 'source_statement_ids': ids})
    for index, e in enumerate(evidence, 1): e['anchor'] = 'evidence-' + str(index)
    for c in claims:
        used_facts = {fid for b in old['blocks'] if set(b['source_statement_ids']) & set(c['source_statement_ids']) for fid in b['fact_ids']}
        c['evidence_anchors'] = [e['anchor'] for e in evidence if e['fact_id'] in used_facts]
    result = {'schema_version': VERSION, 'parent_hash': document_hash(report),
        'title': report['company']['name'], 'period': old['latest_period_end'], 'observed_at': report['observed_at'],
        'summary': summary, 'sections': sections, 'historical': historical, 'evidence': evidence,
        'questions': [{'text': QUESTIONS.get(q['slot_id'], q['text']), 'status': {'answered': '已回答', 'data_limited': '受数据局限', 'partially_answered': '部分回答，存在局限'}.get(q['status'], q['status'])} for q in old['question_results']],
        'verification': [{'text': '需补充核实' + '、'.join(g['metric_labels']) + '对应字段；现有缺失不代表零。',
                          'fact_ids': sorted({f for m in g['members'] for f in m['fact_ids']})} for g in old['verification_groups']],
        'charts': deepcopy(old['charts']), 'claims': claims, 'block_locations': locations,
        'notes': '最近12个月、累计期间与报告日时点分别解释，不混用。历史比较是滚动指标在两个报告日的比较，不是单季金额或同比；不据此推断经营原因或风险变化。原币保留。',
    }
    result['content_hash'] = document_hash(result)
    return result


def validate_projection(report, projection):
    if projection != build_projection(report): raise ValueError('reading3 projection mismatch')


def narrative(projection):
    """One ordered content stream drives both readable exports."""
    p = projection
    yield ('h1', p['title'])
    yield ('p', '实际报告期：' + p['period'] + '；来源保存于：' + p['observed_at'][:10])
    yield ('h2', '关键发现')
    for c in p['summary']: yield ('claim', c)
    for s in p['sections']:
        yield ('h2', s['title'])
        for c in s['claims']: yield ('claim', c)
        for cid in s['chart_ids']: yield ('chart', next(c for c in p['charts'] if c['chart_id'] == cid))
    yield ('p', p['notes'])
    yield ('h2', '完整分析与证据附录')
    yield ('appendix_start', '非相邻报告日比较')
    yield ('p', '相邻报告日比较已在各主题列明。以下保留另外的获准比较，不将其冒称同比。')
    for c in p['historical']: yield ('claim', c)
    yield ('appendix_end', '')
    yield ('appendix_start', '研究范围与待核实项')
    for q in p['questions']: yield ('p', q['text'] + ' ' + q['status'] + '。')
    for v in p['verification']: yield ('p', v['text'])
    yield ('appendix_end', '')
    yield ('appendix_start', '证据附录 · ' + str(len(p['evidence'])) + '项事实')
    yield ('p', '仅列本次已选取的' + str(len(p['evidence'])) + '项事实；未纳入的财务数据不等于已完成分析。精确原值用于核对，显示值有四舍五入。')
    yield ('p', '公共来源说明：本报告只保存了在线财务字段与内部来源引用，未记录供应商名称、原始公告链接或页码；不补造公告出处。')
    for e in p['evidence']:
        yield ('h3', e['label'] + ' · ' + e['period'])
        yield ('evidence', e)
    yield ('appendix_end', '')


def markdown(projection):
    lines = []
    for kind, value in narrative(projection):
        if kind == 'appendix_start': lines += ['### ' + escape_reader_text(value), '']
        elif kind == 'appendix_end': continue
        elif kind.startswith('h'): lines += ['#' * int(kind[1]) + ' ' + escape_reader_text(value), '']
        elif kind == 'chart': lines += ['![' + escape_reader_text(value['label']) + '](' + value['mobile_asset_name'] + ')', '', escape_reader_text(value['note']), '']
        elif kind == 'evidence':
            lines += ['<a id="' + value['anchor'] + '"></a>', '', escape_reader_text(evidence_text(value)), '']
        elif kind == 'claim': lines += [escape_reader_text(value['text']) + ''.join(' [依据' + str(i) + '](#' + anchor + ')' for i, anchor in enumerate(value['evidence_anchors'], 1)), '']
        else: lines += [escape_reader_text(value), '']
    return '\n'.join(lines)


def evidence_text(e):
    return e['value'] + '；精确原值：' + (str(e['raw_value']) + ' ' + e['raw_unit'] if e['raw_value'] is not None else '无法确认') + '；底层财务数据币种：' + e['currency'] + '；范围：' + e['scope'] + '。出处：' + e['source'] + '。'


CSS = 'body{font:17px/1.85 system-ui;color:#183544;background:#f6f8fa;margin:0}main{max-width:850px;padding:35px 24px;margin:auto;background:white}h1{font-size:36px}h2{margin-top:45px;border-top:1px solid #ddd;padding-top:22px}h3{font-size:18px;margin-top:28px}p,a,pre{overflow-wrap:anywhere}pre{white-space:pre-wrap}figure{margin:28px 0}svg{width:100%;height:auto}nav{padding:15px 0;display:flex;gap:20px;flex-wrap:wrap}a{color:#216781}.evidence{font-size:15px;color:#4c6470}details{margin:12px 0;padding:15px;background:#f4f7fa}summary{cursor:pointer}button{padding:12px;cursor:pointer}.mobile{display:none}@media(max-width:600px){main{padding:20px 16px}.desktop{display:none}.mobile{display:block}h1{font-size:29px}}'


def html(projection):
    parts = ['<nav><a href="report.md">下载Markdown</a><a href="report.zip">下载带图阅读包</a><a href="report-info.html">报告信息</a><a href="workflow.html">系统工作流程</a></nav>']
    for kind, value in narrative(projection):
        if kind == 'appendix_start': parts.append('<details><summary>' + escape(value) + '</summary>')
        elif kind == 'appendix_end': parts.append('</details>')
        elif kind.startswith('h'): parts.append('<' + kind + '>' + escape(value) + '</' + kind + '>')
        elif kind == 'chart': parts.append('<figure><div class="desktop">' + value['svg'] + '</div><div class="mobile">' + value['mobile_svg'] + '</div><figcaption>' + escape(value['note']) + '</figcaption></figure>')
        elif kind == 'claim': parts.append('<p id="' + value['claim_id'] + '">' + escape(value['text']) + (' <a href="#' + value['evidence_anchors'][0] + '" data-evidence="' + ' '.join(value['evidence_anchors']) + '">依据</a>' if value['evidence_anchors'] else '') + '</p>')
        elif kind == 'evidence': parts.append('<p class="evidence" id="' + value['anchor'] + '" data-label="' + escape(value['label'] + ' · ' + value['period'], quote=True) + '">' + escape(evidence_text(value)) + '</p>')
        else: parts.append('<p>' + escape(value) + '</p>')
    parts.append('''<style>.evidence-selected{background:#fff5d8;border-left:3px solid #b78925;padding:10px}#selected-evidence a{display:block;font-size:15px}</style><script>
function reveal(){const e=document.getElementById(location.hash.slice(1));if(e){for(let p=e.parentElement;p;p=p.parentElement)if(p.tagName==="DETAILS")p.open=true;e.scrollIntoView();}}
document.addEventListener('click',event=>{const link=event.target.closest('[data-evidence]');if(!link)return;event.preventDefault();document.querySelectorAll('.evidence-selected').forEach(e=>e.classList.remove('evidence-selected'));document.getElementById('selected-evidence')?.remove();const rows=link.dataset.evidence.split(' ').map(id=>document.getElementById(id));const panel=document.createElement('aside');panel.id='selected-evidence';panel.append('本段全部依据（'+rows.length+'项，已在下方标出）：');for(const row of rows){row.classList.add('evidence-selected');const a=document.createElement('a');a.href='#'+row.id;a.textContent=row.dataset.label;panel.append(a);}const details=rows[0].closest('details');details.open=true;details.querySelector('summary').after(panel);history.replaceState(null,'','#selected-evidence');panel.scrollIntoView();});
addEventListener('hashchange',reveal);reveal();</script>''')
    return page(projection['title'], ''.join(parts))


def page(title, body):
    return '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="icon" href="data:,"><title>' + escape(title) + '</title><style>' + CSS + '</style><main>' + body + '</main></html>'


def bundle(projection):
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('report.md', markdown(projection))
        for c in projection['charts']: z.writestr(c['mobile_asset_name'], c['mobile_svg'])
    return out.getvalue()
