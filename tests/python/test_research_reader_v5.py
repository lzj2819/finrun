"""Reading 5.0: argument-led report and evidence-bound charts, offline only."""
from __future__ import annotations

import asyncio
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'python'), str(ROOT / 'scripts'), str(ROOT / 'tests/python')]

from build_research28_fixtures import build, FROZEN
from test_research_reader_v4 import controlled_registry
from finrun_agent.model import AgentError
from finrun_agent.research_v28.reading import validate_reading
from finrun_agent.research_v28.markdown import reading_markdown, bundle
from finrun_agent.research_v28.reader_v3 import escape_reader_text


class Reader5Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = {m: asyncio.run(build(m, reading_version='research-reading.5.0')) for m in ('CN', 'HK', 'US')}

    @staticmethod
    def _semantics(result):
        from test_research_reader_v4 import Reader4Tests
        return Reader4Tests._semantics(result)

    def test_argument_structure_and_key_findings(self):
        for result in self.results.values():
            report = result[6]['report']
            reading = report['reading']
            reader = reading['reader']
            self.assertEqual(reading['schema_version'], 'research-reading.5.0')
            self.assertTrue(reader['headline'])
            self.assertEqual([s['topic'] for s in reader['sections']], ['profitability_growth', 'cashflow_quality', 'debt_liquidity'])
            self.assertEqual([s['title'] for s in reader['sections']], ['增长与盈利', '现金流与利润质量', '资产负债与流动性'])
            blocks = {b['block_id']: b for b in reading['blocks']}
            self.assertFalse(any(blocks[bid]['predicate'].startswith('period_') for s in reader['sections'] for c in s['claims'] for bid in c['block_ids']))
            self.assertLessEqual(len(reader['summary']), 5)
            for claim in reader['summary']:
                self.assertTrue(claim['implication'])
                self.assertIn('limitations', claim)
            self.assertTrue(reader['metric_table'])
            self.assertTrue(all(c['derivation'] for c in reader['omitted_claims']))
            validate_reading(report, reading, semantics=self._semantics(result))

    def test_summary_duplicates_and_restatement_only_interpretations_do_not_repeat(self):
        for result in self.results.values():
            reader = result[6]['report']['reading']['reader']
            summary_text = {c['text'] for c in reader['summary']}
            section_text = [c['text'] for s in reader['sections'] for c in s['claims']]
            self.assertFalse(summary_text & set(section_text))
            omitted = {c['claim_id']: c for c in reader['omitted_claims']}
            from finrun_agent.research_v28.interpreter import interpretation_contract_for
            relations = interpretation_contract_for(result[6]['report']['research']['analyst'])['relations']
            kinds = {r['observation']: r['kind'] for r in relations}
            for claim in reader['claims']:
                if claim['derivation'] != 'interpreter_relation':
                    continue
                if kinds[claim['text']] == 'question_profile':
                    self.assertIn(claim['claim_id'], omitted)
                    self.assertNotIn(claim['text'], section_text)
                else:
                    self.assertNotIn(claim['claim_id'], omitted)
                    self.assertEqual(section_text.count(claim['text']), 1)

    def test_repeat_of_approved_facts_is_omitted_even_with_new_financial_checks(self):
        from finrun_agent.research_v28.reader_v5 import _organize
        from finrun_agent.research_v28.interpreter import interpretation_contract_for
        report = self.results['CN'][6]['report']
        reading = deepcopy(report['reading'])
        reader = reading['reader']
        relations = interpretation_contract_for(report['research']['analyst'])['relations']
        repeat = next(r for r in relations if r['kind'] == 'question_profile')
        claim = {'text': repeat['observation'], 'claim_id': 'repeat', 'derivation': 'interpreter_relation'}
        reader['claims'].append(claim)
        reader['sections'].append({'topic': 'interpretation', 'claims': [claim]})
        _organize(reading, report)
        self.assertIn({'claim_id': 'repeat', 'derivation': 'interpreter_relation',
                       'reason': 'restatement_only'}, reader['omitted_claims'])
        visible = [c for section in reader['sections'] for c in section['claims']]
        self.assertNotIn(claim, visible)
        self.assertTrue(any(c['derivation'] == 'interpreter_relation' for c in visible))

    def test_metric_table_is_same_source_and_evidence_bound(self):
        for result in self.results.values():
            reading = result[6]['report']['reading']
            rows = reading['reader']['metric_table']
            self.assertEqual(len(rows), len(reading['key_metrics']))
            anchors = {e['anchor'] for e in reading['reader']['evidence']}
            for row, source in zip(rows, reading['key_metrics']):
                self.assertEqual(row['metric'], source['metric'])
                self.assertTrue(set(row['evidence_anchors']) <= anchors)
                self.assertTrue(row['basis'])

    def test_charts_have_bound_points_gaps_and_data_tables(self):
        for result in self.results.values():
            report = result[6]['report']
            reading = report['reading']
            self.assertLessEqual(len(reading['charts']), 6)
            self.assertTrue(reading['charts'])
            markdown = result[6]['markdown']
            for chart in reading['charts']:
                self.assertTrue(chart['rows'])
                self.assertIn('point_hash', chart['rows'][0])
                self.assertIn('source_refs', chart['rows'][0])
                self.assertIn('source_status', chart['rows'][0])
                self.assertIn(escape_reader_text(chart['label']), markdown)
                self.assertIn('同源数据表', markdown)
                if chart['kind'] == 'bar':
                    self.assertIn('零基线', chart['note'])
                else:
                    self.assertIn('纵轴按已保存范围显示', chart['note'])
                available = sum(row['state'] == 'available' for row in chart['rows'])
                self.assertEqual(chart['svg'].count('data-row='), available)
                self.assertEqual(chart['mobile_svg'].count('data-row='), available)
                for row in chart['rows']:
                    self.assertTrue(row['point_hash'])
            self.assertEqual(bundle(report), bundle(report))

    def test_chart_and_claim_tampering_fail(self):
        result = self.results['CN']
        report = result[6]['report']
        for target in ('chart', 'claim', 'metric'):
            changed = deepcopy(report)
            if target == 'chart':
                changed['reading']['charts'][0]['rows'][0]['point_hash'] = '0' * 64
            elif target == 'claim':
                changed['reading']['reader']['summary'][0]['implication'] = '未经验证的含义'
            else:
                changed['reading']['reader']['metric_table'][0]['basis'] = '未知口径'
            with self.subTest(target=target), self.assertRaises(AgentError):
                validate_reading(changed, changed['reading'], semantics=self._semantics(result))

    def test_controlled_complete_chart_sources(self):
        data = json.loads((FROZEN / 'CN.json').read_text(encoding='utf-8-sig'))
        data['source_registry'] = controlled_registry(data)
        result = asyncio.run(build(data=data, reading_version='research-reading.5.0'))
        reading = result[6]['report']['reading']
        points = [row for chart in reading['charts'] for row in chart['rows'] if row['state'] == 'available']
        self.assertTrue(points)
        self.assertTrue(all(row['source_status'] == 'complete' for row in points))

    def test_reader5_schema(self):
        import jsonschema
        schema = json.loads((ROOT / 'contracts/schemas/research-reader5.schema.json').read_text(encoding='utf-8'))
        for result in self.results.values():
            jsonschema.validate(result[6]['report']['reading'], schema)

    def test_go_controlled_fixture_matches_current_offline_builder(self):
        fixture = json.loads((ROOT / 'contracts/fixtures/research-reader5-controlled.json').read_text(encoding='utf-8'))
        current = self.results['CN'][6]['report']
        self.assertEqual(fixture, current)
        self.assertEqual(fixture['metadata']['model_mode'], 'mock')
        self.assertEqual(reading_markdown(fixture, fixture['reading']),
                         (ROOT / 'contracts/fixtures/research-reader5-controlled.md').read_bytes().decode('utf-8'))

    def test_reader4_legacy_shape_stays_unchanged(self):
        result = asyncio.run(build('CN', reading_version='research-reading.4.0'))
        reader = result[6]['report']['reading']['reader']
        self.assertNotIn('headline', reader)
        self.assertNotIn('metric_table', reader)
        self.assertNotIn('omitted_claims', reader)


if __name__ == '__main__':
    unittest.main()
