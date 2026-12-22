"""Bind a filing's explanation to its cumulative amount and a frozen comparison.

An excerpt is never reconstructed from table cells. Keep the continuous source
spans and their physical PDF pages separate from computed verification notes.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP, localcontext
import re

FIELDS = {'revenue': 'revenue', 'profit': 'parent_net_profit', 'cash': 'operating_cash_flow'}
UNITS = {'元': 1, '千元': 1000, '万元': 10000}
NUMBER = re.compile(r'[+-]?(?:\d{1,3}(?:,\d{3})+|\d{1,18})(?:\.\d{1,6})?')
RATE = re.compile(r'(?P<value>不适用|[+-]?\d{1,5}(?:\.\d{1,4})?)%?(?:（注(?P<ref>\d{1,2})）)?')
BAD_CONTEXT = re.compile(r'母公司|预测|预计|展望|未披露|未发生|不代表|无法确定|本季度|单季度|本报告期|�')
HEADER = '年初至报告期末比上年同期增减'
REASONS = '主要会计数据、财务指标发生变动的情况、原因'
PERIODS = {'03-31': '第一季度', '06-30': '上半年', '09-30': '前三季度', '12-31': '全年'}


@dataclass(frozen=True)
class EvidenceRow:
    page: int
    raw: str
    current: str
    unit: str
    rate: str
    reference: str | None
    adjusted: bool


def compact(text):
    return ''.join(text.split())


def frozen_value(fields, key, period):
    field = fields.get(key) or {}
    if (field.get('currency') != 'CNY' or field.get('amount_unit') != 'native_currency_unit'
            or field.get('period_basis') != 'duration' or field.get('missing_reason')
            or field.get('period_start') != period[:4] + '-01-01' or field.get('period_end') != period
            or field.get('scope', 'consolidated') != 'consolidated'
            or not re.fullmatch(r'-?\d{1,30}(?:\.\d{1,12})?', str(field.get('value_decimal')))):
        return None
    return Decimal(field['value_decimal'])


def amount_matches(cell, amount, unit):
    if unit not in UNITS or not NUMBER.fullmatch(cell):
        return False
    actual = Decimal(cell.replace(',', ''))
    # A report rounded to 万元 must match at precisely its displayed precision.
    with localcontext() as ctx:
        ctx.prec = 60
        return (amount / UNITS[unit]).quantize(actual, rounding=ROUND_HALF_UP) == actual


def rate_matches(rate, current, prior):
    if rate == '不适用':
        return prior <= 0 or current * prior <= 0
    if prior == 0:
        return False
    shown = Decimal(rate)
    with localcontext() as ctx:
        ctx.prec = 60
        calculated = 100 * (current - prior) / abs(prior)
        return calculated.quantize(shown, rounding=ROUND_HALF_UP) == shown


def financial_rows(selected, label, period):
    """Recognize only known column layouts. Never take a single-quarter rate."""
    for page, raw in selected.items():
        if (page > 5 and period.endswith(('-03-31', '-09-30'))) or '�' in raw:
            continue
        lines = list(re.finditer(r'[^\r\n]+', raw))
        lines = [m for m in lines if m[0].strip()]
        tokens = [compact(m[0]) for m in lines]
        for index, token in enumerate(tokens):
            if not label.startswith(token) and not token.startswith(label):
                continue
            end = index + 1
            while end < len(tokens) and end - index < 4 and label.startswith(''.join(tokens[index:end])) and ''.join(tokens[index:end]) != label:
                end += 1
            if end < len(tokens) and tokens[end].startswith('（') and tokens[end].endswith('元）'):
                end += 1
            if end < len(tokens) and tokens[end - 1].endswith(('（千', '（万')) and tokens[end] == '元）':
                end += 1
            title = re.fullmatch(label + r'(?:（(千元|万元|元)）)?', ''.join(tokens[index:end]))
            if not title:
                continue
            header = ''.join(tokens[:index])
            if HEADER not in header and page > 1 and index <= 3:
                header = compact(selected.get(page - 1, '')) + header
            header = header[-1700:]
            if '母公司' in header or '美元' in header or '港元' in header or '本期预算' in header:
                continue
            units = re.findall(r'单位[:：](万元|千元|元)币种[:：]人民币', header)
            unit = title[1] or (units[-1] if units else '')
            if unit not in UNITS or (title[1] and units and units[-1] != title[1]):
                continue
            adjusted = '调整前调整后调整后' in header
            if (period.endswith(('-06-30', '-12-31')) and re.search(
                    r'(?:科目|项目)本期数上年同期数变动比例[（(]%[）)]$', header.split('币种：人民币')[-1])):
                count = 3
            elif HEADER in header and '本报告期' in header and period.endswith('-09-30'):
                count = 8 if adjusted else 4
            elif period.endswith('-03-31') and '本报告期比上年同期增减' in header:
                count = 2
            elif period.endswith(('-06-30', '-12-31')) and re.search(
                    r'本期上年同期本期比上年同期增减|本报告期上年同期本报告期比上年同期增减', header):
                count = 3
            else:
                continue
            cells = tokens[end:end + count]
            if len(cells) != count or any(not (RATE.fullmatch(s) or NUMBER.fullmatch(s)
                                                or s in ('—', '——', '--', '-')) for s in cells):
                continue
            rate = RATE.fullmatch(cells[-1])
            if not rate:
                continue
            if count == 4 and rate['ref'] and ('（注' + rate['ref'] + '）') in cells[1]:
                continue
            current = cells[{2: 0, 3: 0, 4: 2, 8: 4}[count]]
            span = raw[lines[index].start():lines[end + count - 1].end()].strip()
            yield EvidenceRow(page, span, current, unit, rate['value'], rate['ref'], adjusted), (
                cells[-2] if count in (3, 8) else None)


def source_span(raw, quote):
    positions = [i for i, c in enumerate(raw) if not c.isspace()]
    text = compact(raw)
    if not quote or text.count(quote) != 1:
        return None
    start = text.index(quote)
    return raw[positions[start]:positions[start + len(quote) - 1] + 1]


def reason_candidates(selected, topic, label, row, period, prior, foot):
    """Match explicit cumulative headings, linked footnotes or dated two-year rows."""
    year = period[:4]
    for page, raw in selected.items():
        text = compact(raw)
        if '母公司' in text or '�' in text:
            continue
        if period.endswith(('-06-30', '-12-31')) and row.page == page and topic in ('revenue', 'cash'):
            for m in re.finditer(label + r'变动原因说明[:：][^。]{6,190}。', text):
                yield page, '财务报表科目变动说明', m[0]
        if row.reference and row.page == page:
            # A shared note attached to attributable and adjusted profit is
            # valid only when this row itself points to that cumulative note.
            for match in re.finditer('注' + row.reference + r'[:：][^。]{6,210}。', text):
                if text.count('注' + row.reference + '：') + text.count('注' + row.reference + ':') == 1:
                    if topic != 'cash' or text.count('（注' + row.reference + '）') == 1:
                        yield page, '累计同比脚注', match[0]
        if REASONS in text and '主要原因' in text:
            table = text.split(REASONS, 1)[1].split('二、股东信息', 1)[0]
            if '□适用√不适用' in table[:20]:
                continue
            # A plain row without a scoped footnote is only unambiguous for
            # cash, when the quarter columns are explicitly unavailable.
            plain_cash = topic == 'cash' and re.search(r'不适用不适用|——|----', compact(row.raw))
            for m in re.finditer(label + r'(?P<period>[_＿]?(?:年初至报告期末|本报告期))?'
                                 + re.escape(row.rate) + r'%?(?P<reason>[^。]{6,220}?(?:。|所致(?=二、股东信息|$)))', table):
                scope, reason = m['period'] or '', m['reason']
                if ('本报告期' in scope or not ('年初至报告期末' in scope or foot in table or plain_cash)
                        or re.search(r'^[\d.,%]|营业成本|利润总额[-+0-9]|现金流量净额不适用|注[:：]|基本每股收益|稀释每股收益|二、股东信息|_年初至报告期末', reason)):
                    continue
                yield page, '主要会计数据变动原因', reason
        # Dated adjacent columns must also match the independently frozen
        # prior period. A heading may inherit the unit from the preceding page.
        months = int(period[5:7])
        prefix = (year + '年1-' + str(months) + '月' + str(int(year) - 1)
                  + '年1-' + str(months) + '月变动率')
        if prefix not in text:
            continue
        context = (compact(selected.get(page - 1, '')) + text.split(prefix)[0])[-1800:]
        units = re.findall(r'单位[:：](万元|千元|元)', context)
        if not units or units[-1] != row.unit:
            continue
        stop = {'revenue': '营业成本', 'cash': '投资活动产生', 'profit': '扣除非经常性损益'}[topic]
        pattern = (re.escape(prefix) + r'(?:重大变化说明|变动原因)' + label + re.escape(row.current)
                   + r'(?P<prior>[-,\d.]{1,30})' + re.escape(row.rate) + r'%(?P<reason>[^。]{5,150}。?)(?=' + stop + ')')
        for m in re.finditer(pattern, text):
            if amount_matches(m['prior'], prior, row.unit):
                yield page, '两期金额与变动原因', m['reason']


def verified_changes(selected, period, fields, previous, labels, foot, cash_note):
    year = period[:4]
    if period[5:] not in PERIODS:
        return [], [dict(topic=topic, reason='missing_inputs') for topic in FIELDS]
    items, gaps = [], []
    prior_period = str(int(period[:4]) - 1) + period[4:]
    for topic, key in FIELDS.items():
        label = labels[topic]
        current = frozen_value(fields, key, period)
        prior = frozen_value(previous, key, prior_period)
        if current is None or prior is None:
            gaps.append({'topic': topic, 'reason': 'missing_inputs'})
            continue
        rows = list(financial_rows(selected, label, period))
        valid = [r for r, old in rows if amount_matches(r.current, current, r.unit)
                 and rate_matches(r.rate, current, prior)
                 and (old is None or amount_matches(old, prior, r.unit))]
        if not valid or len(valid) != len(rows):
            gaps.append({'topic': topic, 'reason': 'mismatch' if rows else 'no_row'})
            continue
        hits = {}
        for row in valid:
            candidates = list(reason_candidates(selected, topic, label, row, period, prior, foot))
            if topic == 'cash':
                extra = cash_note
                if extra and '剔除该影响后' in extra['quote'] and row.rate + '%' in extra['note']:
                    candidates.append((extra['page'], '原始与剔除影响后的变动说明', compact(extra['quote'])))
            for page, section, quote in candidates:
                if (BAD_CONTEXT.search(quote) or (row.rate != '不适用' and (
                        (Decimal(row.rate) > 0 and re.search(label + r'(?:同比)?(?:下降|减少)', quote))
                        or (Decimal(row.rate) < 0 and re.search(label + r'(?:同比)?(?:增长|增加)', quote)))) or not re.search('影响|导致|由于|主要|推动|受|带动|所致|原因', quote)
                        or len(quote) > 512):
                    continue
                span = source_span(selected[page], quote)
                if span is None:
                    continue
                rate = row.rate + '%' if row.rate != '不适用' else '列为不适用'
                basis = '上年同期调整后' if row.adjusted else '上年同期'
                note = (f'{year}年{PERIODS[period[5:]]}对比{basis}，累计金额 {row.current} {row.unit}，'
                        f'公告同比{rate}。')
                if topic == 'cash':
                    note += '仅说明现金流同比变化，不能解释同期利润与现金流差额。'
                if row.reference:
                    note += '按累计列脚注核对。'
                if topic == 'profit' and '利润总额' in quote:
                    note += '原文只追溯至利润总额，仍需核对成本、费用和所得税明细。'
                if topic == 'revenue' and '规模' in quote and len(quote) < 25:
                    note += '属于概括性说明，未拆分销量、售价和业务结构。'
                if topic == 'cash' and '剔除该影响后' in quote:
                    note += '剔除影响后的降幅另有口径，不能替代报表同比。'
                if topic == 'cash' and row.rate == '不适用':
                    note += '同比改善不代表本期现金流为正。'
                hits[page, span] = dict(topic=topic, page=page, section=section, quote=span,
                                        note=note, amount_page=row.page, amount_quote=row.raw)
        if not hits:
            # Record where the search stopped without using a quarterly
            # explanation as support for a cumulative change.
            for page, raw in selected.items():
                text = compact(raw)
                if REASONS + '□适用√不适用' in text:
                    gaps.append(dict(topic=topic, reason='not_applicable', page=page))
                    break
                if REASONS in text and label + '_本报告期' in text and label + '_年初至报告期末' not in text:
                    gaps.append(dict(topic=topic, reason='quarter_only', page=page))
                    break
            else:
                gaps.append(dict(topic=topic, reason='no_reason'))
        elif len(hits) == 1:
            items.append(next(iter(hits.values())))
        else:
            gaps.append({'topic': topic, 'reason': 'ambiguous'})
    return items, gaps
