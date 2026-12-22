"""Bounded, extractive CN filing notes. Never promote these to reviewed model claims."""
from __future__ import annotations

from decimal import Decimal
from hashlib import sha256
from pathlib import Path
import json
import re

from .cninfo_filing import (
    FilingPreparationError, filing_json, frozen_filing, prepare_pdf, publish_once,
    read_file, select_filing_pages, verify_pdf,
)
from .sec_documents import MAX_DOCUMENT
from .disclosure_checks import verified_changes, frozen_value

TOPICS = {
    'revenue': '营业收入',
    'profit': '归属于上市公司股东的净利润',
    'cash': '经营活动产生的现金流量净额',
}
AMOUNT = r'-?(?:[1-9]\d{0,2}(?:,\d{3})+|\d{1,16})\.\d{2}'
EXCLUDE = re.compile(r'母公司单体|母公司报表|预计|预测|不代表|未披露|无法确定|未发生|本季度|单季度|上年同期主要|不适用。')
FOOT = '上述变动比例均为合并报表内项目年初至报告期末比上年同期增减变动比例'


def reconcile(text):
    """Only accept a complete two-column CNY supplement with an exact bridge."""
    start = '将净利润调节为经营活动现金流量'
    if (text.count(start) != 1 or '单位：元币种：人民币' not in text
            or '补充资料本期金额上期金额' not in text or '母公司' in text):
        return None
    body = text.split(start)[1]
    match = re.match(r'：净利润.+?经营活动产生的现金流量净额(' + AMOUNT + ')(' + AMOUNT + ')', body)
    if not match:
        return None
    rows = re.findall(r'([^0-9]+?)(' + AMOUNT + ')(' + AMOUNT + ')', match[0])
    if len(rows) < 5 or ''.join(''.join(row) for row in rows) != match[0]:
        return None
    amounts = [Decimal(value.replace(',', '')) for _, value, _ in rows]
    prior = [Decimal(value.replace(',', '')) for _, _, value in rows]
    if sum(amounts[:-1]) != amounts[-1] or sum(prior[:-1]) != prior[-1]:
        return None
    contributions = []
    for name in ('经营性应付项目的增加', '经营性应收项目的减少', '存货的减少'):
        values = [value for (label, _, _), value in zip(rows, amounts) if label.startswith(name + '（')]
        if len(values) == 1:
            contributions.append(f'{name} {values[0]:+,} 元')
    if not contributions:
        return None
    return (f'本期经营现金流减净利润为 {amounts[-1]-amounts[0]:+,} 元。部分调节项包括'
            + '、'.join(contributions) + '。以上按本期列带符号列示，未将分项视为全部原因。', match[0][1:])


def excerpts(raw, page):
    # Match without layout whitespace, then recover the exact source span.
    positions = [i for i, ch in enumerate(raw) if not ch.isspace()]
    text = ''.join(raw[i] for i in positions)
    if '�' in text or '母公司' in text:
        return

    def item(topic, quote, section, note):
        start = text.index(quote)
        return dict(topic=topic, page=page, section=section, note=note,
                    quote=raw[positions[start]:positions[start + len(quote) - 1] + 1])

    bridge = reconcile(text)
    if bridge:
        yield item('bridge', bridge[1], '现金流量表补充资料', bridge[0])
    if '主要会计数据、财务指标发生变动的情况、原因' in text and FOOT in text:
        table = text.split(FOOT)[0]
        for topic, label in TOPICS.items():
            found = re.findall(label + r'(?:不适用|[+-]?\d{1,3}(?:\.\d+)?)([^。]{8,220}。)', table)
            if (len(found) == 1 and table.count(found[0]) == 1
                    and not re.search(r'营业成本|利润总额[-+0-9]|现金流量净额不适用', found[0])
                    and not EXCLUDE.search(found[0]) and re.search('影响|导致|由于|主要|推动|受', found[0])):
                yield item(topic, found[0], '主要会计数据变动原因', '表下注明合并口径，年初至报告期末与上年同期比较。')
    for topic, label in TOPICS.items():
        if topic in ('cash', 'revenue'):
            for quote in re.findall(label + r'变动原因说明[:：][^。]{8,190}。', text):
                if not EXCLUDE.search(quote):
                    yield item(topic, quote, '变动原因说明', '仅摘录该科目的变动说明。')
        if topic in ('cash', 'profit') and '公司主要会计数据和财务指标的说明' in text:
            for quote in re.findall(r'(?:利润总额、)?' + label + r'[^。]{0,72}?(?:下降|增加|增长|减少|亏损)主要系[^。]{6,120}。', text):
                if not EXCLUDE.search(quote):
                    yield item(topic, quote, '主要会计数据说明', '原文涉及的其他指标一并保留。')


def quarterly_cash_note(selected, period, fact):
    """Bind a Q3 explanation to the cumulative cash row, including its signed rate."""
    if (not period.endswith('-09-30') or fact.get('period_start') != period[:4] + '-01-01'
            or fact.get('period_end') != period or fact.get('currency') != 'CNY'
            or fact.get('amount_unit') != 'native_currency_unit' or not fact.get('value_decimal')):
        return None
    year = period[:4]
    label = TOPICS['cash']
    amount = Decimal(fact['value_decimal'])
    value = f'{amount:,.2f}'
    if Decimal(value.replace(',', '')) != amount:
        return None
    pages = {n: ''.join(raw.split()) for n, raw in selected.items()}
    header = ''.join(pages.get(i, '') for i in (1, 2))
    if '年初至报告期末比上年同期增减' not in header or '母公司' in header:
        return None
    row = label + r'（元）——' + re.escape(value) + r'([+-]?\d{1,4}\.\d{2})%'
    rates = re.findall(row, header)
    if '单位：元币种：人民币' in header:
        rates += re.findall(label + '不适用不适用' + re.escape(value)
                            + r'([+-]?\d{1,4}\.\d{2})基本每股收益', header)
    if len(set(rates)) != 1:
        return None
    rate = rates[0]
    pct = re.escape(rate)
    prefix = f'{year}年前三季度'
    direction = '下降' if rate.startswith('-') else '增长'
    # Preserve both reported and adjusted figures in one continuous passage.
    narrative = (prefix + '，公司' + label + re.escape(f'{amount / Decimal(10**8):,.2f}')
                 + '亿元，同比' + direction + re.escape(rate.lstrip('+-')) + '%。'
                 + prefix + r'，公司[^。]{5,110}剔除该影响后，' + prefix + label + r'[^。]{5,100}。')
    table = (f'现金流量表单位：元科目名称{year}年1-9月{int(year)-1}年1-9月变动率变动原因'
             + label + re.escape(value) + AMOUNT + pct + r'%(主要[系是][^。]{5,100}?所致)(?=投资活动产生)')
    matches = []
    for page, text in pages.items():
        if '母公司' in text or '�' in text:
            continue
        quotes = re.findall(table, text) + re.findall(narrative, text)
        if '主要会计数据、财务指标发生变动的情况、原因' in text:
            quotes += re.findall(label + pct + r'(主要[系是][^。]{6,180}。)', text)
        for ref in re.findall(row + r'（注(\d{1,2})）', text):
            if ref[0] == rate and text.count('（注' + ref[1] + '）') == 1:
                quotes += re.findall('注' + ref[1] + r'：主要[系是][^。]{6,180}。', text)
        for quote in quotes:
            if text.count(quote) != 1 or EXCLUDE.search(quote):
                continue
            positions = [i for i, ch in enumerate(selected[page]) if not ch.isspace()]
            start = text.index(quote)
            matches.append(dict(topic='cash', page=page, section='前三季度经营现金流变动说明',
                                quote=selected[page][positions[start]:positions[start + len(quote) - 1] + 1],
                                note=f'年初至报告期末同比变动 {rate}%。已核对累计金额。仅说明同比变化。'))
    return matches[0] if len(matches) == 1 else None


def inspect_filing(path, digest, filing, fields=None, previous=None):
    import pymupdf
    raw = read_file(path, MAX_DOCUMENT)
    if sha256(raw).hexdigest() != digest:
        raise FilingPreparationError('filing_pdf_hash_mismatch')
    count = verify_pdf(raw, filing)
    bridges = []
    with pymupdf.open(stream=raw, filetype='pdf') as document:
        pages = select_filing_pages(document)
        selected = {}
        for page in pages:
            text = document[page - 1].get_text()
            if not text.strip() or len(text) > 30000 or '�' in text:
                continue
            selected[page] = text
            for entry in excerpts(text, page):
                if entry['topic'] == 'bridge' and len(entry['quote']) <= 2048:
                    bridges.append(entry)
    fields, previous = fields or {}, previous or {}
    period = filing.report_period
    cash = quarterly_cash_note(selected, period, fields.get('operating_cash_flow') or {})
    items, gaps = verified_changes(selected, period, fields, previous, TOPICS, FOOT, cash)
    old_period = str(int(period[:4]) - 1) + period[4:]
    if (len(bridges) == 1 and matches_frozen_amounts(bridges[0]['quote'], fields, period)
            and all(frozen_value(fields, k, period) is not None and frozen_value(previous, k, old_period) is not None
                    for k in ('net_profit', 'operating_cash_flow'))
            and matches_frozen_amounts(bridges[0]['quote'], previous, old_period, offset=2)):
        items.append(bridges[0])
    else:
        reason = 'ambiguous' if len(bridges) > 1 else 'mismatch' if bridges else 'no_bridge'
        gaps.append(dict(topic='bridge', reason=reason))
    return dict(schema='finrun-disclosure.2', code=filing.code, period=period,
                company=filing.company, url=filing.official_url, disclosed=filing.disclosed_at,
                pdf=digest, total=count, pages=pages, read_pages=sorted(selected), items=items, gaps=gaps)


def matches_frozen_amounts(quote, fields, period, offset=1):
    # Only publish a reconciliation if both endpoints agree with the frozen
    # same-period consolidated inputs, including units. Never rescale by guess.
    lines = [s.strip() for s in quote.splitlines() if s.strip()]
    for field, label in [('net_profit', '净利润'), ('operating_cash_flow', TOPICS['cash'])]:
        fact = fields.get(field) or {}
        if (fact.get('amount_unit') != 'native_currency_unit' or fact.get('currency') != 'CNY'
                or fact.get('period_start') != period[:4] + '-01-01' or fact.get('period_end') != period
                or not fact.get('value_decimal') or lines.count(label) != 1):
            return False
        index = lines.index(label) + offset
        if (index >= len(lines) or not re.fullmatch(AMOUNT, lines[index])
                or Decimal(lines[index].replace(',', '')) != Decimal(fact['value_decimal'])):
            return False
    return True


def publish_notes(directory, analysis_hash, path, digest, filing, fields, previous=None):
    target = directory / (analysis_hash + '.disclosures-v2.json')
    if target.exists():
        existing = json.loads(read_file(target, 65536))
        checksum = existing.pop('checksum', None)
        if checksum != sha256(filing_json(existing).rstrip()).hexdigest():
            raise FilingPreparationError('filing_cache_conflict')
        existing['checksum'] = checksum
        if existing.get('analysis') == analysis_hash and existing.get('pdf') == digest:
            return existing
        raise FilingPreparationError('filing_cache_conflict')
    notes = inspect_filing(path, digest, filing, fields, previous)
    notes['analysis'] = analysis_hash
    notes['checksum'] = sha256(filing_json(notes).rstrip()).hexdigest()
    publish_once(target, filing_json(notes))
    return notes


async def prepare_notes(raw: bytes, directory: Path, cache: Path, **options):
    """Independent of R-03. Only a verified frozen online analysis can register notes."""
    digest = sha256(raw).hexdigest()
    envelope = json.loads(raw)
    if not isinstance(envelope, dict):
        raise FilingPreparationError('filing_parent_incompatible')
    history = envelope['history']
    company = history['dataset']['company']
    if envelope['metadata']['eligibility']['state'] != 'nonfinancial':
        raise FilingPreparationError('filing_parent_incompatible')
    identity = dict(company=company['name'], **{k: company[k] for k in ('market','code','exchange','source_company_id')})
    period = history['dataset']['display_periods'][0]
    filing = await frozen_filing(raw, digest, identity, period, history['input_hash'])
    path, pdf_hash, _, _, _ = await prepare_pdf(filing, cache, **options)
    fields = next((row['fields'] for row in history['dataset'].get('periods', [])
                   if row['period_end'] == period), {})
    prior_period = str(int(period[:4]) - 1) + period[4:]
    previous = next((row['fields'] for row in history['dataset'].get('periods', [])
                     if row['period_end'] == prior_period), {})
    return publish_notes(directory, digest, path, pdf_hash, filing, fields, previous)
