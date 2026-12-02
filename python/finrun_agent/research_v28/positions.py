"""Program-only historical position statements (对照层, 附J quadrant: enumerable + verifiable).

Zero model sends, zero research-chain contract changes: every position claim
is computed deterministically from the frozen report's per-period metrics
(report['periods'][i]['metrics']) — the metrics engine's already-verified
series. Only cross-period comparable families are used: point-in-time ratios
and rolling TTM values; cumulative (YTD) amounts across different fiscal
stages are never compared. Ranks are integers, displays reuse the Decimal
pipeline (no floats ever), and the wording states relative position only:
no causes, no trends, no forecasts, no peer comparison.
"""
from __future__ import annotations

from decimal import Decimal

from .formatting import CURRENCIES, PERCENTAGES, MULTIPLES, number_text
from .rendering_labels import metric_label

# Point-in-time ratios: comparable across report dates by definition.
INSTANT_METRICS = ('debt_ratio', 'current_ratio')
# Rolling families: comparable across periods by construction.
TTM_FAMILIES = ('revenue_ttm', 'parent_net_profit_ttm', 'net_profit_ttm', 'operating_cash_flow_ttm')
MIN_OBSERVATIONS = 3


def _display(metric, value_decimal, currency):
    if metric in PERCENTAGES:
        return number_text(value_decimal, Decimal(100)) + '%'
    if metric in MULTIPLES:
        return number_text(value_decimal, places=3) + '倍'
    if currency:
        unit = '亿' + CURRENCIES.get(currency, currency)
        if currency == 'CNY':
            unit = '亿元人民币'
        return number_text(value_decimal, Decimal('0.00000001')) + unit
    return number_text(value_decimal) + '（原币单位）'


def _series(report, metric, latest):
    """Verified (state=available) values of one metric across all saved
    periods, chronological; None unless the latest period is present and at
    least MIN_OBSERVATIONS observations exist."""
    rows = []
    for period in sorted(report.get('periods', []), key=lambda p: p['period_end']):
        entry = (period.get('metrics') or {}).get(metric)
        if not isinstance(entry, dict) or entry.get('state') != 'available':
            continue
        value = entry.get('value_decimal')
        if not isinstance(value, str) or not value:
            continue
        rows.append((period['period_end'], value, entry.get('currency')))
    if len(rows) < MIN_OBSERVATIONS or rows[-1][0] != latest:
        return None
    return rows


def position_claims(report, latest):
    """Deterministic position texts for the 对照与位置 section; [] when the
    frozen data has no comparable series (e.g. two-period sample runs)."""
    claims = []
    for metric in INSTANT_METRICS:
        rows = _series(report, metric, latest)
        if rows is None:
            continue
        values = [(end, text, Decimal(text)) for end, text, _ in rows]
        latest_value = values[-1][2]
        higher = sum(1 for _, _, value in values if value > latest_value)
        peak = max(values, key=lambda row: row[2])
        floor = min(values, key=lambda row: row[2])
        claims.append(
            '截至' + latest + '，' + metric_label(metric) + '为' + _display(metric, rows[-1][1], rows[-1][2])
            + '，在已保存的' + str(len(values)) + '个报告日中列第' + str(higher + 1) + '高'
            + '（最高为' + peak[0] + '的' + _display(metric, peak[1], rows[-1][2])
            + '，最低为' + floor[0] + '的' + _display(metric, floor[1], rows[-1][2])
            + '；按未舍入原值比较，不推断经营原因）。')
    for metric in TTM_FAMILIES:
        rows = _series(report, metric, latest)
        if rows is None:
            continue
        values = [(end, text, Decimal(text)) for end, text, _ in rows]
        latest_value = values[-1][2]
        higher = sum(1 for _, _, value in values if value > latest_value)
        lower = sum(1 for _, _, value in values if value < latest_value)
        claims.append(
            '截至' + latest + '的最近12个月' + metric_label(metric).replace(' TTM', '')
            + '为' + _display(metric, rows[-1][1], rows[-1][2])
            + '，在已保存的' + str(len(values)) + '个报告期中列第' + str(higher + 1) + '高'
            + '（高于本期的' + str(higher) + '期、低于本期的' + str(lower) + '期'
            + '；按未舍入原值比较，不推断经营原因）。')
    return claims
