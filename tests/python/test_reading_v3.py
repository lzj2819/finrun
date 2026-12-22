"""Offline regression against the retained successful CN report."""
from archive_support import require_archive
from copy import deepcopy
from html import unescape
from html.parser import HTMLParser
import io
import json
from pathlib import Path
import re
import sys
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'python'))
from finrun_agent.reading_v3 import build_projection, validate_projection, html, markdown, bundle, narrative


class TextCollector(HTMLParser):
    def __init__(self): super().__init__(); self.text = []
    def handle_data(self, data): self.text.append(data)


class Reading3Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        require_archive(ROOT / 'artifacts/validation/agent-a28-reader-recovery-live-20261026T031812Z-68d41c')
        cls.source = ROOT / 'artifacts/validation/agent-a28-reader-recovery-live-20261026T031812Z-68d41c/CN-report.json'
        cls.report = json.loads(cls.source.read_text(encoding='utf8'))
        cls.projection = build_projection(cls.report)

    def test_every_approved_block_and_fact_remains_locatable(self):
        p = self.projection; old = self.report['reading']
        self.assertEqual(set(p['block_locations']), {b['block_id'] for b in old['blocks']})
        self.assertEqual({e['fact_id'] for e in p['evidence']}, set(old['evidence_index']))
        accepted = {d['target_id'] for d in self.report['research']['reviewer']['decisions'] if d['decision'] == 'accept'}
        for c in p['claims']: self.assertTrue(set(c['source_statement_ids']) <= accepted)
        claims = {c['claim_id']: c for c in p['claims']}
        for b in old['blocks']:
            c = claims[p['block_locations'][b['block_id']]]
            self.assertIn(b['block_id'], c['block_ids'])
            self.assertTrue(set(b['source_statement_ids']) <= set(c['source_statement_ids']))
        relation = next(c for c in p['claims'] if '现金流利润覆盖率' in c['text'])
        self.assertEqual(len(relation['block_ids']), 4)
        self.assertEqual(len({c['claim_id'] for c in p['claims']}), len(p['claims']))
        self.assertEqual({c['claim_id'] for kind, c in narrative(p) if kind == 'claim'}, {c['claim_id'] for c in p['claims']})

    def test_restored_values_and_periods_are_faithful(self):
        md = markdown(self.projection)
        for value in ('89.56%', '843.57', '-9.43%', '535.19', '469.54', '0.57'):
            self.assertIn(value, md)
        self.assertEqual(len(self.projection['historical']), 2)
        self.assertEqual(sum('period_' in b['predicate'] for b in self.report['reading']['blocks']), 6)
        body = ' '.join(c['text'] for s in self.projection['sections'] for c in s['claims'])
        self.assertNotIn('TTM', body)
        self.assertNotIn('不推断经营原因', body)
        raw = {f['fact_id']: f['value_decimal'] for f in self.report['research']['analyst']['facts']}
        for e in self.projection['evidence']: self.assertEqual(e['raw_value'], raw[e['fact_id']])
        gross = next(e for e in self.projection['evidence'] if e['label'] == '毛利率')
        self.assertIn('2026-01-01至2026-06-30', gross['period'])
        self.assertNotIn('最近12个月', gross['period'])
        for e in self.projection['evidence']:
            if e['label'] in ('流动比率', '现金流利润覆盖率'): self.assertEqual(e['raw_unit'], '倍')

    def test_parent_and_projection_tamper_rejected(self):
        for mutate in ('fact', 'text', 'review'):
            report = deepcopy(self.report)
            if mutate == 'fact': report['research']['analyst']['facts'][0]['value_decimal'] = '999'
            elif mutate == 'text': report['reading']['reader']['sections'][0]['summary'] = 'changed'
            else: report['research']['reviewer']['status'] = 'fail'
            with self.assertRaises(ValueError): build_projection(report)
        p = deepcopy(self.projection); p['sections'][0]['claims'][0]['text'] = 'changed'
        with self.assertRaises(ValueError): validate_projection(self.report, p)

    def test_exports_share_exact_narrative_and_zip_assets(self):
        p = self.projection; rendered = html(p); md = markdown(p)
        collector = TextCollector(); collector.feed(rendered); text = ''.join(collector.text)
        for kind, value in narrative(p):
            if kind == 'claim': self.assertIn(value['text'], text)
            if kind in ('p', 'h1', 'h2', 'h3'): self.assertIn(value, text)
        # Markdown escaping only protects markup; every human claim remains identical.
        plain_md = unescape(re.sub(r'\\([\\`*_{}\[\]()#!|])', r'\1', md))
        for c in p['claims']: self.assertIn(c['text'], plain_md)
        for c in p['claims']:
            self.assertIn('data-evidence="' + ' '.join(c['evidence_anchors']) + '"', rendered)
            for anchor in c['evidence_anchors']: self.assertIn('](#' + anchor + ')', md)
        with zipfile.ZipFile(io.BytesIO(bundle(p))) as z:
            self.assertEqual(z.read('report.md').decode(), md)
            self.assertEqual(set(z.namelist()), {'report.md'} | {c['mobile_asset_name'] for c in p['charts']})
            for c in p['charts']: self.assertEqual(z.read(c['mobile_asset_name']).decode(), c['mobile_svg'])
        for word in ('真实模型选择', '验收报告', 'Planner后失败'):
            self.assertNotIn(word, text)

    def test_original_report_unchanged_and_old_reader_rebuilds(self):
        before = self.source.read_bytes(); report = deepcopy(self.report)
        build_projection(report)
        self.assertEqual(report, self.report); self.assertEqual(self.source.read_bytes(), before)
        from finrun_agent.research_v28.reader import reader_markdown
        self.assertEqual(reader_markdown(report, report['reading']), self.source.with_suffix('.markdown').read_text(encoding='utf8'))


if __name__ == '__main__': unittest.main()
