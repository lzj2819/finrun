"""Program-owned span candidates for the report-bound cash-flow question."""
from __future__ import annotations

from datetime import date
from decimal import Decimal, localcontext
import re
from typing import Annotated, Literal

from pydantic import StringConstraints

from ..investigation import InvestigationError
from ..models.research import ClosedModel
from ..research_validation import document_hash

Direction = Literal['increased', 'decreased', 'unchanged', 'not_applicable']
Basis = Literal['year_to_date_yoy', 'same_period']
Bridge = Literal['none', 'company_causal', 'reconciliation']


class SpanSelection(ClosedModel):
    span_id: Annotated[str, StringConstraints(pattern=r'^cfspan_[a-f0-9]{24}$')]
    basis: Basis
    scope: Literal['consolidated']
    direction: Direction
    bridge: Bridge


FACT_KEYS = ('evidence_id', 'value_decimal', 'period_start', 'period_end', 'currency', 'unit', 'basis', 'scope')
CONSOLIDATED = re.compile(r'合[并併](?:[报報]表|口[徑径]|[经經][营營]|[净淨]利[润潤])|consolidated|groupcashflows?')
YTD = re.compile(
    r'年初至(?:(?:本)?[报報]告期末|(?:20[0-9]{2}年)?[0-9]{1,2}月[0-9]{1,2}日)'
    r'|[前一二三四五六七八九十]+季度累[计計]|前[一二三四五六七八九十]+季度'
    r'|(?:year-to-date|yeartodate)|(?:first|the)?(?:six|nine|twelve)months(?:ended|of)'
    r'|full(?:fiscal)?year|上半年累[计計]|[截迄]至.{0,15}止(?:六|九|十二)個月'
)
YOY = re.compile(r'同比|比上年同期|[较較]上年同期|[较較]去年同期|year-over-year|yearoveryear|compared(?:with|to)(?:the)?prioryear')
SINGLE_QUARTER = re.compile(r'单季度|單季度|本季度|当季|當季|季度单季|[三3]個月|[三3]个月|threemonthsended|thisquarter|quarterended')
HISTORICAL_ONLY = re.compile(r'^(?:(?:上年|去年)同期|prioryear|previousperiod|duringtheprior)')
FOOTNOTE = re.compile(r'^(?:注[:：]|notes?[:：])')
PROFIT = re.compile(r'净利润|淨利潤|netincome|netprofit')
ATTRIBUTABLE_PROFIT = re.compile(r'归母净利润|歸母淨利潤|(?:归属|歸屬)于.{0,15}(?:净利润|淨利潤)|attributableto(?:owners|shareholders|equity)')
GAP = r'(?:背离|背離|差异|差異|difference|divergence|gap)'
CAUSE_BRIDGE = re.compile(
    rf'(?:这使|這使|导致|導致|造成|形成|drives?|caused|creates?)(.{{1,84}}?){GAP}'
)
GAP_BRIDGE = re.compile(
    rf'(.{{1,84}}?){GAP}.{{0,18}}(?:主要由|归因于|歸因於|源于|源於|由於|由于|dueto|because|reflects|attributableto)'
)
RECONCILE = re.compile(r'对账|對賬|调节|調節|reconcil(?:e|es|ing|iation)')
ADJUSTMENT = re.compile(r'加回|扣除|調整項目|调整项目|adjust(?:ed|ing|ments?)|add(?:s|ing)?back|deduct(?:s|ed)?')
NEGATED_BRIDGE = re.compile(r'未.{0,12}(?:对账|對賬|[调調][节節])|not.{0,12}reconcil|noreconciliation|否认|否認|不能.{0,12}解释|不能.{0,12}解釋')
MONTHS = ('january', 'february', 'march', 'april', 'may', 'june',
          'july', 'august', 'september', 'october', 'november', 'december')
LATIN_END = re.compile(r'monthsended(' + '|'.join(MONTHS) + r')([0-9]{1,2}(?![0-9]))?')
CHINESE_END = re.compile(r'(?:[截迄]至|年初至)(?:20[0-9]{2}年)?([0-9]{1,2})月(?:([0-9]{1,2})日)?')
CLAUSES = re.compile(r'[^。！？；!?;]+[。！？；!?;]?')
EN_CLAUSES = re.compile(r'.+?(?:\.(?=\s|$)|[!?;]|$)')
UP = re.compile(r'^.{0,13}(?:[增上][长長升]|增加|改善|好转|好轉|向好|回升|流出(?:收窄|减少|減少)|(?:increas(?:e[ds]?|ing)|ros[e]|improv(?:e[ds]?|ing)|grew))')
DOWN = re.compile(r'^.{0,13}(?:下降|减少|減少|下滑|恶化|惡化|(?:decreas(?:e[ds]?|ing)|declin(?:e[ds]?|ing)|fell|reduc(?:e[ds]?|ing)|lower))')
FLAT = re.compile(r'^.{0,13}(?:持平|保持稳定|保持穩定|flat|unchanged|stable)')
BEFORE_DIRECTION = (
    ('increased', re.compile(r'(?:increased|raised|improved)(?:the)?(?:consolidated)?$')),
    ('decreased', re.compile(r'(?:reduced|decreased|lowered)(?:the)?(?:consolidated)?$')),
)
HAN_WRAP = re.compile(r'(?<=[\u3400-\u9fff])\s+(?=[\u3400-\u9fff])')
PDF_CASHFLOW_ROW_LABEL = re.compile(r'^经营活动产生的现金流\s*量净额\s+不适用\s+(?=公司)')


def verified_comparison(value, cashflow_fact):
    snapshot = value['snapshot']
    if 'cashflow_comparison' not in snapshot:
        return None
    comparison = snapshot['cashflow_comparison']
    if not isinstance(comparison, dict) or set(comparison) != {'current', 'previous'}:
        raise InvestigationError('INVESTIGATION_CASHFLOW_COMPARISON_INVALID')
    current, previous = comparison['current'], comparison['previous']
    for fact in (current, previous):
        if (not isinstance(fact, dict) or set(fact) != set(FACT_KEYS)
                or any(not isinstance(fact[key], str) or not fact[key] for key in FACT_KEYS)
                or fact['basis'] != 'year_to_date' or fact['scope'] != 'consolidated'
                or not all(_is_iso_date(fact[key]) for key in ('period_start', 'period_end'))
                or fact['period_start'] > fact['period_end']
                or not re.fullmatch(r'-?[0-9]{1,100}(?:[.][0-9]{1,100})?', fact['value_decimal'])):
            raise InvestigationError('INVESTIGATION_CASHFLOW_COMPARISON_INVALID')
    if (any(current[key] != cashflow_fact.get(key) for key in FACT_KEYS)
            or previous['period_end'] >= current['period_start']
            or any(int(current[key][:4]) != int(previous[key][:4]) + 1 or current[key][4:] != previous[key][4:]
                   for key in ('period_start', 'period_end'))
            or previous['evidence_id'] == current['evidence_id']
            or any(current[key] != previous[key] for key in ('currency', 'unit'))):
        raise InvestigationError('INVESTIGATION_CASHFLOW_COMPARISON_INVALID')
    with localcontext() as context:
        context.prec = 220
        delta = Decimal(current['value_decimal']) - Decimal(previous['value_decimal'])
    direction = 'increased' if delta > 0 else 'decreased' if delta < 0 else 'unchanged'
    amount = format(delta, 'f')
    if '.' in amount:
        amount = amount.rstrip('0').rstrip('.')
    return {'current': current, 'previous': previous, 'delta_decimal': amount if delta else '0',
            'direction': direction}


def _is_iso_date(text):
    try:
        return date.fromisoformat(text).isoformat() == text
    except ValueError:
        return False


def _matches_report_period(text, period):
    # Absolute dates in the current-period passage must agree with the filing,
    # without interpreting an explicitly stated comparative period as current.
    current = re.split(r'同比|相比|[较較]上年|compared(?:with|to)|versus', text, maxsplit=1)[0]
    years = re.findall(r'(?<![0-9])20[0-9]{2}(?![0-9])', current)
    if years and period[:4] not in years:
        return False
    latin = LATIN_END.search(current)
    chinese = CHINESE_END.search(current)
    month = MONTHS.index(latin[1]) + 1 if latin else int(chinese[1]) if chinese else None
    day = (latin or chinese)[2] if latin or chinese else None
    return (month is None or month == int(period[5:7])) and (day is None or int(day) == int(period[8:10]))


def _bridge(text, cashflow):
    if ATTRIBUTABLE_PROFIT.search(text) or NEGATED_BRIDGE.search(text):
        return None
    for pattern in (CAUSE_BRIDGE, GAP_BRIDGE):
        for match in pattern.finditer(text):
            if PROFIT.search(match[1]) and cashflow.search(match[1]):
                return 'company_causal'
    if RECONCILE.search(text) and ADJUSTMENT.search(text):
        profit = PROFIT.pattern
        flow = cashflow.pattern
        if re.search(rf'(?:{profit}).{{0,25}}(?:to|至|与|與|为|為).{{0,18}}(?:{flow})'
                     rf'|(?:{flow}).{{0,25}}(?:to|至|与|與|为|為).{{0,18}}(?:{profit})', text):
            return 'reconciliation'
    return None


def _clauses(text):
    # PDF extraction can include decimal points in the preceding table row.
    # Latin prose instead uses periods followed by whitespace as delimiters.
    pattern = CLAUSES if re.search(r'[\u3400-\u9fff]', text) else EN_CLAUSES
    for match in pattern.finditer(text):
        raw = match.group()
        quote = raw.strip()
        if quote:
            start = match.start() + len(raw) - len(raw.lstrip())
            yield start, start + len(quote), quote


def _direction(text, cashflow, causes):
    results = set()
    for mention in cashflow.finditer(text):
        prefix = text[max(0, mention.start() - 30):mention.start()]
        following = text[mention.end():mention.end() + 38]
        reason = causes.search(following)
        if reason:
            following = following[:reason.start()]
        for direction, pattern in BEFORE_DIRECTION:
            if pattern.search(prefix):
                results.add(direction)
        if re.match(r'(?:量)?(?:净|淨)?流出(?:收窄|减少|減少)', following):
            results.add('increased')
        else:
            for direction, pattern in (('increased', UP), ('decreased', DOWN), ('unchanged', FLAT)):
                if pattern.search(following):
                    results.add(direction)
    if re.search(r'现金流(?:水平|水準)同比(?:保持)?向好|現金流(?:水平|水準)同比(?:保持)?向好', text):
        results.add('increased')
    return next(iter(results)) if len(results) == 1 else None


def candidates(evidence, comparison, *, normalize, cashflow, causes, negative, parent):
    options = {}
    for row in evidence:
        raw = row['source_text']
        if row['block_type'] == 'heading' or parent.search(normalize(raw)):
            continue
        clauses = [(start, end, quote, normalize(quote)) for start, end, quote in _clauses(raw)]
        for index, (start, end, quote, text) in enumerate(clauses):
            if (not 8 <= len(quote) <= 255 or not cashflow.search(text) or negative.search(text)
                    or SINGLE_QUARTER.search(text) or HISTORICAL_ONLY.search(text)
                    or not _matches_report_period(text, row['report_period'])):
                continue
            following = clauses[index + 1][3] if index + 1 < len(clauses) else ''
            context = following if (len(following) <= 255 and FOOTNOTE.search(following)
                                    and CONSOLIDATED.search(following) and YTD.search(following)
                                    and _matches_report_period(following, row['report_period'])) else ''
            if not (CONSOLIDATED.search(text) and YTD.search(text) or context):
                continue
            basis_proof = None if CONSOLIDATED.search(text) and YTD.search(text) else clauses[index + 1][2]
            comparison_basis = YOY.search(text) or YOY.search(context)
            direction = _direction(text, cashflow, causes)
            matches = []
            if (row['block_type'] != 'table' and comparison_basis and causes.search(text) and direction
                    and (not comparison or comparison['direction'] == direction)):
                matches.append(('cashflow_change', 'year_to_date_yoy', direction, 'none'))
            bridge = _bridge(text, cashflow)
            if bridge is not None and (row['block_type'] != 'table' or bridge == 'reconciliation'):
                matches.append(('profit_divergence', 'same_period', 'not_applicable', bridge))
            for aspect, basis, change, bridge in matches:
                proof = {'ref': row['ref'], 'start': start, 'end': end, 'quote': quote, 'basis_quote': basis_proof,
                         'report_period': row['report_period'], 'aspect': aspect, 'basis': basis,
                         'scope': 'consolidated', 'direction': change, 'bridge': bridge}
                span_id = 'cfspan_' + document_hash(proof)[:24]
                options[span_id] = {'span_id': span_id, **proof}
    return options


def _same_source_quote(statement, proof):
    # Preserve punctuation and Latin word boundaries. Native PDF extraction
    # can insert whitespace between Han characters when a column wraps.
    proposed = HAN_WRAP.sub('', ' '.join(statement.split()))
    original = proof['quote']
    if proposed == HAN_WRAP.sub('', ' '.join(original.split())):
        return True
    if proof['aspect'] != 'cashflow_change' or ':/page[' not in proof['ref']:
        return False
    label = PDF_CASHFLOW_ROW_LABEL.match(original)
    return label is not None and proposed == HAN_WRAP.sub('', ' '.join(original[label.end():].split()))


def publish_claim(claim, options):
    selected = claim.get('source_selection')
    proof = options.get(selected['span_id']) if isinstance(selected, dict) else None
    if (proof is None or any(selected.get(key) != proof[key] for key in ('basis', 'scope', 'direction', 'bridge'))
            or claim['answered_aspect'] != proof['aspect'] or claim['evidence_refs'] != [proof['ref']]
            or not _same_source_quote(claim['statement'], proof)):
        return None
    label = '公告原文（会计调节）' if proof['bridge'] == 'reconciliation' else '公司披露原文'
    limitations = ['解释限于本期合并口径和所引披露。']
    if proof['bridge'] == 'reconciliation':
        limitations.append('会计调节不等同于对经营原因的披露。')
    result = {key: item for key, item in claim.items() if key != 'source_selection'}
    return result | {'statement': f"{label}：{proof['quote']}", 'source_binding': proof,
                     'limitations': limitations, 'hypothesis': None}
