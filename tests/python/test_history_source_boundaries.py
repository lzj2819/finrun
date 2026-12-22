"""Regression cases for fiscal evidence, partial coverage and bounded SEC profiles."""
import base64
import copy
import gzip
import hashlib
import unittest

from test_history_data import NOW, record, us_envelope
from finrun_data.errors import DataError
from finrun_data.history_analysis import derive_metadata
from finrun_data.history_provider import normalize_hk, replay
from finrun_data.sec_profile import MAX_PROFILE_BYTES, inflate_profile, profile_body


def offset_history(**changes):
    report = dict(REPORT_DATE='2025-09-30', START_DATE='2025-04-01', REPORT_TYPE='中报',
                  FISCAL_YEAR='3-31', CURRENCY='美元', ACCOUNT_STANDARD='IFRS',
                  SECUCODE='00123.HK', SECURITY_CODE='00123')
    row = dict(report, SECURITY_NAME_ABBR='测试', ORG_TYPE='004', DATE_TYPE_CODE='002',
               CURRENCY_CODE='USD', STD_REPORT_DATE='2025-06-30', ORIG_FISCAL_YEAR='2026-03-31')
    assets = dict(row, STD_ITEM_CODE='assets', ITEM_NAME='总资产', AMOUNT='150')
    flow = dict(row, STD_ITEM_CODE='cash', ITEM_NAME='经营业务现金净额', AMOUNT='0')
    del flow['REPORT_DATE']
    flow.update(changes)
    records = [record('report_dates', {'result': {'data': [{'REPORT_LIST': [report]}]}}),
               record('balance_sheet', {'result': {'data': [assets]}}),
               record('cash_flow', {'result': {'data': [{'REPORT_DATE': report['REPORT_DATE'],
                                                        'VALUE_LIST': [flow]}]}})]
    context = dict(market='HK', code='00123', metadata=[report], observed_at=NOW.isoformat(),
                   as_of='2026-10-20')
    return normalize_hk('00123', [report], records, context)


class OffsetHistoryTests(unittest.TestCase):
    def test_nested_flow_keeps_real_dates_and_native_zero(self):
        env = offset_history()
        fields = replay(env)['dataset']['periods'][0]['fields']
        flow = fields['operating_cash_flow']
        self.assertEqual((flow['period_start'], flow['period_end'], flow['value_decimal'], flow['currency']),
                         ('2025-04-01', '2025-09-30', '0', 'USD'))
        self.assertIsNone(fields['total_assets']['period_start'])
        self.assertIsNone(fields['revenue']['value_decimal'])

    def test_real_conflicts_are_rejected(self):
        for key, value in dict(REPORT_DATE='2025-06-30', STD_REPORT_DATE='2024-06-30',
                               DATE_TYPE_CODE='003', REPORT_TYPE='年报', ORIG_FISCAL_YEAR='2027-03-31',
                               FISCAL_YEAR='12-31', ACCOUNT_STANDARD='other', CURRENCY_CODE='CNY',
                               SECURITY_CODE='99999').items():
            with self.subTest(key=key), self.assertRaises(DataError):
                offset_history(**{key: value})
        altered = copy.deepcopy(offset_history())
        altered['normalization_context']['metadata'][0]['START_DATE'] = '2024-04-01'
        with self.assertRaises(DataError):
            replay(altered)

    def test_unproven_duration_does_not_remove_balance_sheet(self):
        for start in (None, 'invalid', '2025-07-01', '2025-12-01'):
            fields = replay(offset_history(START_DATE=start))['dataset']['periods'][0]['fields']
            self.assertEqual(fields['total_assets']['value_decimal'], '150')
            self.assertEqual(fields['operating_cash_flow']['missing_reason'], 'duration_start_unconfirmed')
            self.assertIsNone(fields['operating_cash_flow']['value_decimal'])


class CompressedProfileTests(unittest.TestCase):
    def test_both_encodings_replay_and_validate_the_company(self):
        plain = record('sec_profile', dict(cik='0000000001', tickers=['TEST'], sic='6021', fiscalYearEnd='1231'))
        raw = base64.b64decode(plain['body_base64'])
        wire = gzip.compress(raw)
        encoded = dict(plain, body_base64=base64.b64encode(wire).decode(), bytes=len(wire),
                       sha256=hashlib.sha256(wire).hexdigest(), decoded_sha256=plain['sha256'], body_encoding='gzip')
        for source in (plain, encoded):
            meta = derive_metadata(us_envelope(), [source], NOW.isoformat())
            self.assertEqual(meta['eligibility']['state'], 'financial')
            self.assertEqual(meta['eligibility']['source_ref'], source['sha256'])
        for change in (dict(decoded_sha256='0'*64), dict(kind='hk_profile'), dict(body_encoding='br')):
            with self.assertRaises(DataError):
                profile_body({**encoded, **change})

    def test_reject_trailing_truncated_corrupt_and_oversize_bodies(self):
        valid = gzip.compress(b'{}')
        for raw in (valid + valid, valid[:-1], valid + b'0', b'bad', gzip.compress(b'x'*(MAX_PROFILE_BYTES+1))):
            with self.assertRaises(DataError):
                inflate_profile(raw)
        self.assertEqual(len(inflate_profile(gzip.compress(b'x'*MAX_PROFILE_BYTES))), MAX_PROFILE_BYTES)
