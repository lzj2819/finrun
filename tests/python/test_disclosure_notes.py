import asyncio
import json
import shutil
from hashlib import sha256
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'python'))
sys.path.insert(0, str(ROOT / 'scripts'))

from finrun_data.cninfo_filing import cover_values
from finrun_data.disclosure_notes import quarterly_cash_note, excerpts, reconcile, FOOT, matches_frozen_amounts
import prepare_cninfo_investigation_queue as queue


class DisclosureTests(unittest.TestCase):
    def test_cover_announcement_number_does_not_mask_competing_name(self):
        line = '证券代码：000001 证券简称：甲 乙 公告编号：2026/第045 号'
        self.assertEqual(cover_values(line)[:2], ({'000001'}, {'甲乙'}))
        self.assertEqual(cover_values(line + ' 证券简称：丙')[1], {'甲乙', '丙'})

    def test_cumulative_cash_footnote_must_be_unique_and_tied_to_frozen_row(self):
        fact = dict(period_start='2026-01-01', period_end='2026-09-30', currency='CNY',
                    amount_unit='native_currency_unit', value_decimal='1250')
        row = '经营活动产生的现金流量净额（元）——1,250.00-25.00%'
        quote = '注3：主要系本期收款\n减少所致。'
        raw = '年初至报告期末比上年同期增减' + row + '（注3）' + quote

        def extract(text, **changes):
            return quarterly_cash_note({2: text}, '2026-09-30', dict(fact, **changes))

        self.assertEqual(extract(raw)['quote'], quote)
        for change in [dict(currency='USD'), dict(period_end='2025-09-30'), dict(value_decimal='1251')]:
            self.assertIsNone(extract(raw, **change))
        for invalid in [raw.replace('（注3）', '（注2）'), raw + quote, raw + row.replace('-', '+'),
                        raw.replace('年初至报告期末', '本季度'), raw + '母公司', raw + '其他指标（注3）']:
            self.assertIsNone(extract(invalid))

    def test_cash_table_and_adjusted_narrative_keep_period_and_sign(self):
        fact = dict(period_start='2026-01-01', period_end='2026-09-30', currency='CNY',
                    amount_unit='native_currency_unit', value_decimal='100000000')
        header = '年初至报告期末比上年同期增减经营活动产生的现金流量净额（元）——100,000,000.00-50.00%'
        table = ('现金流量表单位：元科目名称2026年1-9月2025年1-9月变动率变动原因'
                 '经营活动产生的现金流量净额100,000,000.00200,000,000.00-50.00%'
                 '主要系本期采购支出增加所致投资活动产生的现金流量净额')
        narrative = ('2026年前三季度，公司经营活动产生的现金流量净额1.00亿元，同比下降50.00%。'
                     '2026年前三季度，公司保证金变动，剔除该影响后，'
                     '2026年前三季度经营活动产生的现金流量净额同比下降10%，主要系采购支出增加所致。')

        def extract(text):
            return quarterly_cash_note({2: header, 3: text}, '2026-09-30', fact)

        self.assertEqual(extract(table)['quote'], '主要系本期采购支出增加所致')
        self.assertEqual(extract(narrative)['quote'], narrative)
        for invalid in [table.replace('2025年', '2024年'), table.replace('-50', '50'),
                        narrative.replace('下降', '增长'), narrative.split('剔除')[1], table + narrative]:
            self.assertIsNone(extract(invalid))

    def test_exact_quote_and_limits(self):
        header = '主要会计数据、财务指标发生变动的情况、原因'
        quote = '受市场变化影响，\n公司营业收入下降。'
        text = header + '\n营业收入\n-12.5\n' + quote + '\n' + FOOT
        notes = list(excerpts(text, 7))
        self.assertEqual([(n['topic'], n['page'], n['quote']) for n in notes], [('revenue', 7, quote)])
        for invalid in [text.replace(FOOT, ''), text.replace('受市场', '预计受市场'),
                        text.replace('公司营业', '母公司单体营业'), text.replace('下降。', '下降')]:
            self.assertFalse(list(excerpts(invalid, 7)))

    def test_change_does_not_answer_bridge(self):
        text = '经营活动产生的现金流量净额变动原因说明:销售回款减少，本期支付货款增加。'
        self.assertEqual([n['topic'] for n in excerpts(text, 3)], ['cash'])

    def test_reconciliation(self):
        text = ('单位：元币种：人民币补充资料本期金额上期金额将净利润调节为经营活动现金流量：'
                '净利润10.009.00存货的减少（增加以负号填列）-15.002.00折旧2.002.00摊销1.001.00'
                '经营活动产生的现金流量净额-2.0014.00')
        self.assertIn('-12.00', reconcile(text)[0])
        for invalid in [text.replace('-2.00', '-3.00'), '母公司' + text, text.replace('人民币', '美元'),
                        text.replace('本期金额上期金额', '上期金额本期金额')]:
            self.assertIsNone(reconcile(invalid))

    def test_bridge_binding(self):
        fields = {key: dict(amount_unit='native_currency_unit', currency='CNY', period_start='2026-01-01',
                            period_end='2026-06-30', value_decimal=value)
                  for key, value in [('net_profit', '10'), ('operating_cash_flow', '-2')]}
        text = '净利润\n10.00\n9.00\n经营活动产生的现金流量净额\n-2.00\n14.00'
        self.assertTrue(matches_frozen_amounts(text, fields, '2026-06-30'))
        self.assertFalse(matches_frozen_amounts(text.replace('10.00', '11.00'), fields, '2026-06-30'))
        fields['net_profit']['currency'] = 'USD'
        self.assertFalse(matches_frozen_amounts(text, fields, '2026-06-30'))

    def test_pinned_offline_request(self):
        root = ROOT / 'artifacts/validation/agent-a1-acceptance-20261203T014754Z-d23262'
        source = root / 'verified-history-analysis-envelope.json'
        if not source.exists() or not (root / 'preparation-cache').is_dir():
            self.skipTest('local frozen replay absent')
        raw = source.read_bytes()
        key = sha256(raw).hexdigest()
        with tempfile.TemporaryDirectory() as path:
            directory = Path(path)
            cache = directory / 'cache'
            shutil.copytree(root / 'preparation-cache', cache)
            request = directory / (key + '.notes.request')
            request.write_bytes(raw)
            with patch('finrun_data.cninfo_filing.fetch_pdf', side_effect=AssertionError('unexpected network')):
                self.assertEqual(asyncio.run(queue.process_notes(request, cache)), {'status':'ready', 'items':3})
                self.assertIsNone(asyncio.run(queue.process_notes(request, cache)))
            result = json.loads((directory / (key + '.disclosures-v1.json')).read_bytes())
            self.assertEqual([(i['topic'], i['page']) for i in result['items']],
                             [('revenue', 4), ('profit', 4), ('cash', 4)])

    def test_job_hash_and_idempotence(self):
        with tempfile.TemporaryDirectory() as path:
            directory = Path(path)
            key = sha256(b'original').hexdigest()
            request = directory / (key + '.notes.request')
            request.write_bytes(b'other')
            with patch.object(queue, 'prepare_notes', new_callable=AsyncMock) as prepare:
                self.assertEqual(asyncio.run(queue.process_notes(request, directory))['status'], 'unavailable')
                self.assertIsNone(asyncio.run(queue.process_notes(request, directory)))
                prepare.assert_not_awaited()


if __name__ == '__main__':
    unittest.main()
