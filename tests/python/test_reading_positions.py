"""对照层 (ADR-0032): program-computed position claims in the reading tree.

The position section is the enumerable+verifiable quadrant done by program:
instant ratios and TTM families across the metrics engine's per-period series.
Under test: correct ranks/counts (ints only), comparable-family discipline
(never YTD amounts across stages), honest wording (position, not inference),
graceful absence for short series, and the full validate_reader round trip.
"""
from __future__ import annotations

import asyncio
from copy import deepcopy
from functools import lru_cache
import json
import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'python'))

from finrun_agent.research_v28.positions import MIN_OBSERVATIONS, position_claims
from finrun_agent.research_v28.reader_v3 import build_reader, markdown, validate_reader

ROOT = Path(__file__).resolve().parents[2]
ARCHIVE = Path(os.environ.get('FINRUN_READING_ARCHIVE', ROOT / 'artifacts/validation/agent-a28-reading3-live-20261026T083756Z-132e59'))


@lru_cache(maxsize=3)
def public_report(market):
    sys.path.insert(0, str(ROOT / 'scripts'))
    from build_research28_fixtures import build
    return asyncio.run(build(market, reading_version='research-reading.3.0'))[6]['report']


def position_report(market='CN'):
    if not ARCHIVE.exists() and 'FINRUN_READING_ARCHIVE' not in os.environ and os.getenv('FINRUN_REQUIRE_ARCHIVES') != '1':
        return deepcopy(public_report(market))
    return json.loads((ARCHIVE / f'{market}-report.json').read_text(encoding='utf-8'))


def metric_series(report, metric):
    return [(p['period_end'], p['metrics'][metric]['value_decimal'])
            for p in sorted(report['periods'], key=lambda p: p['period_end'])
            if (p.get('metrics') or {}).get(metric, {}).get('state') == 'available'
            and p['metrics'][metric].get('value_decimal')]


class PositionClaimTests(unittest.TestCase):
    def test_rank_counts_match_the_decimal_series(self):
        report = position_report('CN')
        claims = position_claims(report, max(p['period_end'] for p in report['periods']))
        self.assertTrue(claims)
        for text in claims:
            self.assertIn('第', text)
            self.assertIn('按未舍入原值比较，不推断经营原因', text)
            self.assertNotIn('预计', text)
            self.assertNotIn('因为', text)
        # Cross-check one family against the raw series.
        series = metric_series(report, 'debt_ratio')
        latest = Decimal_(series[-1][1])
        expected_rank = 1 + sum(1 for _, value in series if Decimal_(value) > latest)
        self.assertTrue(any(f'列第{expected_rank}高' in text and '资产负债率' in text for text in claims))

    def test_only_comparable_families_are_used(self):
        report = position_report('CN')
        claims = position_claims(report, max(p['period_end'] for p in report['periods']))
        joined = '\n'.join(claims)
        for label in ('资产负债率', '流动比率', '营业收入', '经营活动净现金流'):
            self.assertIn(label, joined)
        # Cumulative YTD amounts never appear: no raw cumulative metric names.
        for forbidden in ('累计营业收入', '累计归母净利润', '单季'):
            self.assertNotIn(forbidden, joined)

    def test_short_series_produces_no_claims(self):
        report = position_report('CN')
        report['periods'] = sorted(report['periods'], key=lambda p: p['period_end'])[-2:]
        self.assertEqual(position_claims(report, max(p['period_end'] for p in report['periods'])), [])

    def test_minimum_observation_threshold_is_three(self):
        self.assertEqual(MIN_OBSERVATIONS, 3)

    def test_full_reader_round_trip_and_section_shape(self):
        for market in ('CN', 'HK', 'US'):
            with self.subTest(market=market):
                report = position_report(market)
                reading = build_reader(report)
                self.assertEqual(reading['policy_version'], 'reading-policy.3.2')
                section = next(s for s in reading['reader']['sections'] if s['topic'] == 'position_context')
                self.assertEqual(section['chart_ids'], [])
                for c in section['claims']:
                    self.assertEqual(c['source_statement_ids'], [])
                    self.assertEqual(c['block_ids'], [])
                    self.assertEqual(c['evidence_anchors'], [])
                    self.assertEqual(c['location'], 'position_context')
                validate_reader(report, reading)
                md = markdown(reading['reader'])
                self.assertIn('## 对照与位置', md)
                for c in section['claims']:
                    self.assertIn(c['text'].split('（')[0], md)

    def test_tampered_series_changes_the_hash(self):
        from finrun_agent.model import AgentError
        report = position_report('CN')
        reading = build_reader(report)
        tampered = json.loads(json.dumps(report))
        series = sorted(tampered['periods'], key=lambda p: p['period_end'])
        series[-2]['metrics']['debt_ratio']['value_decimal'] = '0.01'
        with self.assertRaises(AgentError):
            validate_reader(tampered, reading)


def Decimal_(text):
    from decimal import Decimal
    return Decimal(text)


if __name__ == '__main__':
    unittest.main()
