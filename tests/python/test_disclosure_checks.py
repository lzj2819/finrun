"""Amount, period, provenance and ambiguity checks for public-filing extracts."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch, AsyncMock
import asyncio
import tempfile
from hashlib import sha256

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'python'), str(ROOT / 'scripts')]
from finrun_data.disclosure_checks import verified_changes, amount_matches, rate_matches
from finrun_data.disclosure_notes import TOPICS, FOOT
import prepare_cninfo_investigation_queue as queue
from decimal import Decimal


def fact(year, value, end='09-30', **overrides):
    data = dict(period_start=f'{year}-01-01', period_end=f'{year}-{end}', currency='CNY',
                amount_unit='native_currency_unit', value_decimal=value, period_basis='duration')
    return dict(data, **overrides)


def verify(pages, current=None, previous=None, key='operating_cash_flow', end='09-30'):
    return verified_changes(pages, '2026-' + end, {key:current or fact(2026, '12500000', end)},
                            {key:previous or fact(2025, '10000000', end)}, TOPICS, FOOT, None)


class DisclosureCheckTests(unittest.TestCase):
    table = ('单位：万元币种：人民币\n本报告期\n本报告期比上年同期增减\n年初至报告期末\n年初至报告期末比上年同期增减\n'
             '经营活动产生的现金流量净额\n不适用\n不适用\n1,250.00\n25.00')
    reason = ('主要会计数据、财务指标发生变动的情况、原因\n√适用□不适用\n项目名称 变动比例 主要原因\n'
              '经营活动产生的现金流量净额_年初至报告期末\n25.00\n主要系销售回款\n增加所致。')

    def test_split_pages_native_precision_and_exact_spans(self):
        pages = {1:self.table, 6:self.reason}
        items, gaps = verify(pages, fact(2026,'12500000.41'))
        self.assertEqual(len(items),1)
        row = items[0]
        self.assertEqual((row['amount_page'],row['page']), (1,6))
        self.assertIn(row['amount_quote'],pages[1])
        self.assertEqual(row['quote'],'主要系销售回款\n增加所致。')
        self.assertEqual(len(gaps),2)
        self.assertIn('万元',row['note'])
        self.assertIn('不能解释同期',row['note'])

    def test_wrong_scope_unit_period_direction_and_ambiguous_candidates_fail_closed(self):
        for wrong in (self.table.replace('万元','千元'),self.table.replace('25.00','-25.00'),
                      self.table.replace('1,250.00','1,250.01'), '母公司报表\n'+self.table,
                      self.table.replace('年初至报告期末','单季度')):
            self.assertFalse(verify({1:wrong,2:self.reason})[0])
        for wrong in (self.reason.replace('25.00','25.001'),self.reason.replace('_年初至报告期末','_本报告期'),
                      self.reason.replace('主要系','预计主要系'),self.reason.replace('25.00','-25.00'),
                      self.reason.replace('主要系','经营活动产生的现金流量净额同比下降主要系')):
            self.assertFalse(verify({1:self.table,2:wrong})[0])
        self.assertFalse(verify({1:self.table,2:self.reason,3:self.reason})[0])
        for change in [dict(period_start='2026-07-01'),dict(period_end='2026-06-30'),dict(currency='USD'),
                       dict(period_basis='instant'),dict(scope='parent'),dict(missing_reason='not_provided')]:
            self.assertFalse(verify({1:self.table,2:self.reason},fact(2026,'12500000',**change))[0])
        self.assertFalse(verify({1:self.table,2:self.reason},previous=fact(2025,'9000000'))[0])

    def test_quarter_note_does_not_leak_into_cumulative_column(self):
        table = self.table.replace('经营活动产生的现金流量净额','归属于上市公司股东的净利润').replace(
            '不适用\n不适用','300.00\n-50.00%（注1）')
        notes = '\n注1：主要系单季度市场需求下滑。\n注2：主要系本年产品销量增长所致。'
        self.assertFalse(verify({2:table + notes},key='parent_net_profit')[0])
        self.assertFalse(verify({2:table + '%（注1）' + notes},key='parent_net_profit')[0])
        row = verify({2:table + '%（注2）' + notes},key='parent_net_profit')[0][0]
        self.assertEqual(row['quote'],'注2：主要系本年产品销量增长所致。')

    def test_prior_adjusted_column_is_required(self):
        table = self.table.replace('经营活动产生的现金流量净额\n不适用\n不适用\n1,250.00',
            '调整前\n调整后\n调整后\n经营活动产生的现金流量净额\n2\n3\n4\n不适用\n1,250.00\n999.00\n1,000.00')
        self.assertTrue(verify({1:table,2:self.reason})[0])
        self.assertFalse(verify({1:table.replace('1,000.00','999.00'),2:self.reason})[0])

    def test_reported_unit_and_sign_boundaries(self):
        self.assertTrue(amount_matches('-1.25', Decimal('-12500.11'), '万元'))
        self.assertFalse(amount_matches('-1.25', Decimal('-12550'), '万元'))
        self.assertFalse(rate_matches('不适用',Decimal(1),Decimal(2)))
        self.assertFalse(rate_matches('0',Decimal(0),Decimal(0)))
        self.assertTrue(rate_matches('-150.00',Decimal(-5),Decimal(10)))

    def test_annual_statement_requires_two_amounts_and_cny(self):
        table = ('单位：元币种：人民币\n科目 本期数 上年同期数 变动比例（%）\n'
                 '营业收入\n12,500,000.00\n10,000,000.00\n25.00\n营业收入变动原因说明：主要系销量增加所致。')
        self.assertTrue(verify({21:table},key='revenue',end='12-31')[0])
        self.assertFalse(verify({21:table.replace('10,000','11,000')},key='revenue',end='12-31')[0])

    def test_legacy_receipt_is_immutable_and_upgrade_explicit(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            raw = b'controlled'
            key = sha256(raw).hexdigest()
            request = root / (key + '.notes.request')
            ready = root / (key + '.disclosures-v1.json')
            request.write_bytes(raw)
            ready.write_bytes(b'legacy')
            with patch.object(queue,'prepare_notes',new_callable=AsyncMock,return_value={'items':[]}) as prepare:
                self.assertIsNone(asyncio.run(queue.process_notes(request,root)))
                prepare.assert_not_awaited()
                upgraded = root / (key + '.notes-v2.request')
                upgraded.write_bytes(raw)
                self.assertEqual(asyncio.run(queue.process_notes(upgraded,root)),{'status':'ready','items':0})
                prepare.assert_awaited_once()
                self.assertEqual(ready.read_bytes(),b'legacy')
