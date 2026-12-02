"""Complete program-only reader for formal 2.8 candidates; legacy sidecar stays frozen."""
from copy import deepcopy
from html import escape
import io
import re
import zipfile

from ..research_validation import document_hash
from ..model import AgentError
from .reader import build_reader as build_reader2
from .reader import escape_reader_text
from .formatting import format_fact, reason_label
from .rendering_labels import metric_label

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


def confirmed_span(contexts, *, cumulative=False):
    rows = list(contexts)
    if not rows or any(not c.get('period_start') or not c.get('period_end') or not c.get('basis') for c in rows):
        return None
    if cumulative and any(c.get('basis') != 'year_to_date' or c.get('stage') is None for c in rows):
        return None
    spans = {(c['period_start'], c['period_end'], c['basis']) for c in rows}
    return next(iter(spans)) if len(spans) == 1 else None


def human_definition(fact):
    text = fact['formula_text'].split('。依赖区间：', 1)[0]
    return re.sub(r'[a-z][a-z0-9_]*', lambda m: metric_label(m.group()).replace(' TTM', '最近12个月'), text)


def build_projection(report, old):
    accepted = {d['target_id'] for d in report['research']['reviewer']['decisions'] if d['decision'] == 'accept'}
    facts = {f['fact_id']: f for f in report['research']['analyst']['facts']}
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
            contexts = [c.get('context', c) for c in old['evidence_index'][f['fact_id']]['source_contexts'].values()]
            period = confirmed_span(contexts, cumulative=True)
            text = (period[0] + '至' + period[1] + '累计期间' if period else '截至' + f['period_end'] + '，按已保存口径') + '，毛利率为' + value(f)
        else: text = '截至' + f['period_end'] + '，' + label(f) + '为' + value(f)
        if rates: text += '，同比' + value(facts[rates[0]['fact_ids'][0]])
        add(text + '。', matching + rates, b['topic'])
    for b in old['blocks']:
        if b['predicate'].startswith('growth_'):
            members = [facts[fid] for fid in b['fact_ids']]
            text = '截至' + members[0]['period_end'] + '的最近12个月，收入与归母净利润同比分别为' + '、'.join(value(f) for f in members) + '。'
            if all(f['period_end'] == old['latest_period_end'] for f in members): add(text, [b], 'summary', summary)
            else: add(text, [b], b['topic'])
        elif b['predicate'].startswith('cashflow_'):
            supports = [x for x in old['blocks'] if set(x['fact_ids']) <= set(b['fact_ids']) and x['predicate'].startswith('value_')]
            add(b['text'].replace('。不将累计期间与TTM混用。', '。'), [b] + supports, 'cashflow_quality')
    cf = next((b for b in old['blocks'] if len(b['fact_ids']) == 1 and facts[b['fact_ids'][0]]['metric_ref'].endswith(':operating_cash_flow_ttm_yoy') and facts[b['fact_ids'][0]]['period_end'] == old['latest_period_end'] and b['predicate'] in ('value_positive', 'value_negative', 'value_zero')), None)
    if cf: summary.append(claim('经营净现金流最近12个月同比为' + value(facts[cf['fact_ids'][0]]) + '。', cf['source_statement_ids'], 'summary'))
    relation = next((b for b in old['blocks'] if b['predicate'].startswith('cashflow_') and all(facts[fid]['period_end'] == old['latest_period_end'] for fid in b['fact_ids'])), None)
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
        elif b['predicate'] == 'formula_definition':
            f = facts[b['fact_ids'][0]]
            add('截至' + f['period_end'] + '，' + label(f) + '的计算口径：' + human_definition(f) + '。', [b], topic)
        elif b['predicate'] in ( 'comparison_unavailable', 'relation_unavailable', 'value_available', 'value_positive', 'value_negative', 'value_zero'):
            # These are already program-compiled and Reviewer-accepted sentences.
            # Preserve their exact meaning when no paragraph specialization applies.
            add(b['text'].replace('unknown', '无法确认'), [b], topic)
        else:
            raise AgentError('RESEARCH_READING_MISMATCH')
    # Merge same-period support into paragraphs; do not merge their evidence away.
    def merge_metrics(topic, metrics):
        nonlocal serial
        rows = [c for c in by_topic[topic]['claims'] if c['block_ids'] and all(
            facts[fid]['metric_ref'].split(':', 1)[1].removesuffix('_yoy') in metrics
            for b in old['blocks'] if b['block_id'] in c['block_ids'] for fid in b['fact_ids'])
            and all(b['predicate'].startswith('value_') and all(facts[fid]['period_end'] == old['latest_period_end'] for fid in b['fact_ids']) for b in old['blocks'] if b['block_id'] in c['block_ids'])]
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
    # 对照层 (ADR-0032): program-computed position claims over the frozen
    # series — instant balances across saved periods and TTM families across
    # the selected windows. No statements are restated here, so these claims
    # carry no source ids or evidence anchors; every number in the text is
    # derived from the hash-bound report itself.
    from .positions import position_claims
    position_texts = position_claims(report, old['latest_period_end'])
    if position_texts:
        position_section = {'topic': 'position_context', 'title': '对照与位置', 'claims': [], 'chart_ids': []}
        for text in position_texts:
            position_section['claims'].append(claim(text, [], 'position_context'))
        sections.append(position_section)
    # 解读层 (ADR-0033): model-generated joint readings of >=2 accepted
    # statements, added in era 3.1. Rendering marks them as interpretations,
    # never conclusions; causal wording appears only as 待核实 hypotheses.
    interpretations = report['research'].get('interpreter')
    if interpretations and interpretations.get('items'):
        # Re-check the citations against the actual findings: interpretations
        # of statements that no longer exist are never rendered.
        known = ({s['statement_id'] for s in report['research']['analyst']['statements']}
                 | {q['question_id'] for q in report['research']['analyst']['question_results']})
        items = [item for item in interpretations['items'] if set(item['statement_ids']) <= known]
        if items:
            interpret_section = {'topic': 'interpretation', 'title': '解读（模型生成，非结论）', 'claims': [], 'chart_ids': []}
            for item in items:
                text = item['observation']
                if item.get('hypothesis'):
                    text += ' 假设（待核实）：' + item['hypothesis']
                interpret_section['claims'].append(claim(text, item['statement_ids'], 'interpretation'))
            sections.append(interpret_section)
    missing = [b for b in old['blocks'] if b['predicate'] == 'missing_dependency' and b['topic'] == 'debt_liquidity']
    if len(missing) > 1 and len({b['reason'] for b in missing}) == 1 and len({(facts[fid]['period_end'], facts[fid]['currency'], tuple(sorted({str(c.get('context', c).get('scope')) for c in old['evidence_index'][fid]['source_contexts'].values()}))) for b in missing for fid in b['fact_ids']}) == 1:
        rows = [c for c in by_topic['debt_liquidity']['claims'] if set(c['block_ids']) <= {b['block_id'] for b in missing}]
        for row in rows: by_topic['debt_liquidity']['claims'].remove(row); claims.remove(row)
        add('截至' + facts[missing[0]['fact_ids'][0]]['period_end'] + '，' + '、'.join(label(facts[b['fact_ids'][0]]) for b in missing) + '均暂不能确认（' + reason_label(missing[0]['reason']) + '），缺失不代表零。', missing, 'debt_liquidity')
    if not summary:
        current = [c for c in claims if any(facts[fid]['period_end'] == old['latest_period_end'] for b in old['blocks'] if b['block_id'] in c['block_ids'] for fid in b['fact_ids'])]
        for c in current[:3]:
            summary.append(claim(c['text'], c['source_statement_ids'], 'summary'))
    evidence = []
    for fid, item in old['evidence_index'].items():
        value = item['display']; metric = value['metric_ref'].split(':', 1)[1]
        contexts = [c.get('context', c) for c in item['source_contexts'].values()]
        scopes = {c.get('scope') for c in contexts}
        scope = '归属于母公司股东' if metric.startswith('parent_net_profit') else '合并报表' if scopes == {'consolidated'} else '范围以已保存字段为准'
        if '_ttm' in metric:
            period = '截至' + value['period_end'] + '的最近12个月' + ('的同比' if metric.endswith('_yoy') else '')
        elif metric.startswith('cashflow_profit'):
            intervals = item['intervals']
            span = confirmed_span(intervals, cumulative=True)
            period = span[0] + '至' + span[1] + '，累计期间' if span else '截至' + value['period_end'] + '，累计起止尚不能统一确认'
        elif metric == 'gross_margin':
            span = confirmed_span(contexts, cumulative=True)
            period = span[0] + '至' + span[1] + '，累计期间' if span else '截至' + value['period_end'] + '，期间口径以保存字段为准'
        else:
            span = confirmed_span(contexts)
            point_metrics = {'debt_ratio', 'current_ratio', 'monetary_funds', 'total_liabilities', 'short_term_borrowings', 'long_term_borrowings', 'noncurrent_liabilities_due_one_year'}
            period = value['period_end'] + '，报告日时点' if metric in point_metrics else (span[0] + '至' + span[1] + '，' + ('累计期间' if span[2] == 'year_to_date' else '已保存期间') if span else '截至' + value['period_end'] + '，期间口径以保存字段为准')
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
    result = {
        'title': report['company']['name'], 'period': old['latest_period_end'], 'observed_at': report['observed_at'],
        'summary': summary, 'sections': sections, 'historical': historical, 'evidence': evidence,
        'questions': [{'text': QUESTIONS.get(q['slot_id'], q['text']), 'status': {'answered': '已回答', 'data_limited': '受数据局限', 'partially_answered': '部分回答，存在局限'}.get(q['status'], q['status'])} for q in old['question_results']],
        'verification': [{'text': '需补充核实' + '、'.join(g['metric_labels']) + '对应字段；现有缺失不代表零。',
                          'fact_ids': sorted({f for m in g['members'] for f in m['fact_ids']})} for g in old['verification_groups']],
        'charts': deepcopy(old['charts']), 'claims': claims, 'block_locations': locations,
        'report_info': ('模拟模型报告，仅用于受控验证。' if report['metadata']['model_mode'] == 'mock' else '真实模型选择，数值与引用由程序核验。') + ('来源为已保存的在线冻结财务字段。' if report['source_mode'] == 'online' else '来源为样例财务字段。') + '实际报告期：' + old['latest_period_end'] + '；来源观察日期：' + report['observed_at'][:10] + '。',
        'notes': '最近12个月、累计期间与报告日时点分别解释，不混用。历史比较是滚动指标在两个报告日的比较，不是单季金额或同比；不据此推断经营原因或风险变化。对照与位置仅描述已保存数值在已保存观测中的相对位置，不是趋势预测或同业比较。解读部分由模型生成且已通过程序引用校验，不构成结论；其中因果性表述均为假设（待核实）。原币保留。',
    }
    return result


def assert_no_floats(value, path='$'):
    """The reading contract allows strings and integers only (附I #8).

    Go's agentJSON rejects non-integers at export time; this mirrors that
    guard on the Python side so a float fails at build time, not at download.
    """
    if isinstance(value, float):
        raise ValueError(f'float at {path}: reading trees allow strings and integers only')
    if isinstance(value, dict):
        for key, item in value.items():
            assert_no_floats(item, path + '.' + str(key))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            assert_no_floats(item, f'{path}[{index}]')


def build_reader(report, *, semantics=None):
    # The full accepted tree retains source/findings/snapshot hashes and coverage.
    result = build_reader2(report, semantics=semantics)
    result.pop('content_hash')
    result['reader'] = build_projection(report, result)
    # 3.1 adds the program-computed 对照与位置 section (ADR-0032); 3.2 adds
    # the model-generated, reference-verified 解读 section (ADR-0033).
    result.update(schema_version=VERSION, policy_version='reading-policy.3.2')
    assert_no_floats(result)
    result['content_hash'] = document_hash(result)
    return result


def validate_reader(report, reading, *, semantics=None):
    if reading != build_reader(report, semantics=semantics):
        raise AgentError('RESEARCH_READING_MISMATCH')
    return reading


def reader_markdown(report, reading):
    return markdown(reading['reader'])


def narrative(projection):
    """One ordered content stream drives both readable exports."""
    p = projection
    yield ('h1', p['title'])
    yield ('p', '实际报告期：' + p['period'] + '；来源保存于：' + p['observed_at'][:10])
    if p.get('headline'): yield ('p', p['headline'])
    yield ('h2', '关键发现')
    for c in p['summary']: yield ('claim', c)
    if not p['summary']: yield ('p', '本次未形成可列为关键发现的获准结论；请查看研究范围与数据局限。')
    if p.get('metric_table'): yield ('metrics', p['metric_table'])
    for s in p['sections']:
        yield ('h2', s['title'])
        for c in s['claims']: yield ('claim', c)
        for cid in s['chart_ids']:
            chart = next(c for c in p['charts'] if c['chart_id'] == cid)
            yield ('chart', chart)
            if chart['rows'] and 'source_status' in chart['rows'][0]: yield ('chart_table', chart)
    yield ('p', p['notes'])
    yield ('h2', '完整分析与证据附录')
    yield ('appendix_start', '历史期间比较' if p.get('metric_table') else '非相邻报告日比较')
    yield ('p', '主章节以当前观察和趋势图为主；此处保留逐期比较，不将其冒称同比或单季金额。' if p.get('metric_table') else '相邻报告日比较已在各主题列明。以下保留另外的获准比较，不将其冒称同比。')
    for c in p['historical']: yield ('claim', c)
    yield ('appendix_end', '')
    yield ('appendix_start', '研究范围与待核实项')
    for q in p['questions']: yield ('p', q['text'] + ' ' + q['status'] + '。')
    for v in p['verification']: yield ('p', v['text'])
    yield ('appendix_end', '')
    yield ('appendix_start', '证据附录 · ' + str(len(p['evidence'])) + '项事实')
    yield ('p', '仅列本次已选取的' + str(len(p['evidence'])) + '项事实；未纳入的财务数据不等于已完成分析。精确原值用于核对，显示值有四舍五入。')
    yield ('p', '来源只沿用本报告已保存的字段与引用；未记录的供应商、公告链接或页码不补造。')
    for e in p['evidence']:
        yield ('h3', e['label'] + ' · ' + e['period'])
        yield ('evidence', e)
    yield ('appendix_end', '')
    yield ('h2', '报告信息')
    yield ('p', p['report_info'])


def claim_text(value):
    return value['text'] + (' 假设（待核实）：' + value['hypothesis'] if value.get('hypothesis') else '')


def claim_text(value):
    text = value['text']
    if value.get('implication'):
        text += ' 研究含义：' + value['implication']
    if value.get('limitations'):
        text += ' 判断边界：' + '；'.join(value['limitations']) + '。'
    return text + (' 假设（待核实）：' + value['hypothesis'] if value.get('hypothesis') else '')


def metric_lines(rows):
    lines = ['## 核心指标', '', '| 指标 | 实际期间 / 口径 | 本期 | 同比 | 依据 |', '| --- | --- | --- | --- | --- |']
    for row in rows:
        value = row['value']['text'] if row['value'] else '无法确认'
        yoy = row['yoy']['text'] if row['yoy'] else '不适用或暂未纳入'
        refs = ''.join(' [依据](' + '#' + anchor + ')' for anchor in row['evidence_anchors'])
        lines.append('| ' + ' | '.join(escape_reader_text(v) for v in (row['label'], row['period_end'] + ' / ' + row['basis'], value, yoy)) + ' |' + refs)
    return lines


def chart_lines(chart):
    lines = ['同源数据表：', '', '| 实际报告期 | 指标 | 数值 | 精确原值 | 单位 / 原币 | 来源状态 |', '| --- | --- | --- | --- | --- | --- |']
    statuses = {'complete': '完整', 'incomplete': '不完整', 'not_applicable': '无需回源（缺失项）'}
    for row in chart['rows']:
        raw = row['raw_decimal'] if row['raw_decimal'] is not None else '无法确认'
        values = (row['period_end'], row['label'], row['text'], raw, row['unit'] + ' / ' + str(row['currency'] or '未确认'), statuses[row['source_status']])
        lines.append('| ' + ' | '.join(escape_reader_text(v) for v in values) + ' |')
    return lines


def markdown(projection):
    lines = []
    for kind, value in narrative(projection):
        if kind == 'appendix_start': lines += ['### ' + escape_reader_text(value), '']
        elif kind == 'appendix_end': continue
        elif kind.startswith('h'): lines += ['#' * int(kind[1]) + ' ' + escape_reader_text(value), '']
        elif kind == 'chart': lines += ['![' + escape_reader_text(value['label']) + '](' + value['mobile_asset_name'] + ')', '', escape_reader_text(value['note']), '']
        elif kind == 'evidence':
            lines += ['<a id="' + value['anchor'] + '"></a>', '', escape_reader_text(evidence_text(value)), '']
        elif kind == 'metrics': lines += metric_lines(value) + ['']
        elif kind == 'chart_table': lines += chart_lines(value) + ['']
        elif kind == 'claim': lines += [escape_reader_text(claim_text(value)) + ''.join(' [依据' + str(i) + '](#' + anchor + ')' for i, anchor in enumerate(value['evidence_anchors'], 1)), '']
        else: lines += [escape_reader_text(value), '']
    return '\n'.join(lines)


def evidence_text(e):
    text = e['value'] + '；精确原值：' + (str(e['raw_value']) + ' ' + e['raw_unit'] if e['raw_value'] is not None else '无法确认') + '；底层财务数据币种：' + e['currency'] + '；范围：' + e['scope'] + '。出处：' + e['source'] + '。'
    if 'source_status' in e:
        text += '来源状态：' + {'complete': '完整', 'incomplete': '不完整', 'not_applicable': '无需回源（缺失项）'}[e['source_status']] + '。'
    return text


CSS = 'body{font:17px/1.85 system-ui;color:#183544;background:#f6f8fa;margin:0}main{max-width:850px;padding:35px 24px;margin:auto;background:white}h1{font-size:36px}h2{margin-top:45px;border-top:1px solid #ddd;padding-top:22px}h3{font-size:18px;margin-top:28px}p,a,pre{overflow-wrap:anywhere}pre{white-space:pre-wrap}figure{margin:28px 0}svg{width:100%;height:auto}nav{padding:15px 0;display:flex;gap:20px;flex-wrap:wrap}a{color:#216781}.evidence{font-size:15px;color:#4c6470}details{margin:12px 0;padding:15px;background:#f4f7fa}summary{cursor:pointer}button{padding:12px;cursor:pointer}.mobile{display:none}@media(max-width:600px){main{padding:20px 16px}.desktop{display:none}.mobile{display:block}h1{font-size:29px}}'


def html(projection):
    """Test-only export, never called in production.

    The production reading page is rendered by web/research-reading.js in the
    browser. This function exists as a test oracle: tests compare its text
    nodes against markdown() and the zip bundle to prove all three exports
    share one narrative (附I #7). Do not wire it into any runtime path.
    """
    parts = ['<nav><a href="report.md">下载Markdown</a><a href="report.zip">下载带图阅读包</a><a href="report-info.html">报告信息</a><a href="workflow.html">系统工作流程</a></nav>']
    for kind, value in narrative(projection):
        if kind == 'appendix_start': parts.append('<details><summary>' + escape(value) + '</summary>')
        elif kind == 'appendix_end': parts.append('</details>')
        elif kind.startswith('h'): parts.append('<' + kind + '>' + escape(value) + '</' + kind + '>')
        elif kind == 'chart': parts.append('<figure><div class="desktop">' + value['svg'] + '</div><div class="mobile">' + value['mobile_svg'] + '</div><figcaption>' + escape(value['note']) + '</figcaption></figure>')
        elif kind == 'claim': parts.append('<p id="' + value['claim_id'] + '">' + escape(claim_text(value)) + (' <a href="#' + value['evidence_anchors'][0] + '" data-evidence="' + ' '.join(value['evidence_anchors']) + '">依据</a>' if value['evidence_anchors'] else '') + '</p>')
        elif kind == 'evidence': parts.append('<p class="evidence" id="' + value['anchor'] + '" data-label="' + escape(value['label'] + ' · ' + value['period'], quote=True) + '">' + escape(evidence_text(value)) + '</p>')
        elif kind == 'metrics': parts.append('<pre>' + escape('\n'.join(metric_lines(value))) + '</pre>')
        elif kind == 'chart_table': parts.append('<pre>' + escape('\n'.join(chart_lines(value))) + '</pre>')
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
