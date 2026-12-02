"""Companion source metadata is replayed; classification never guesses values."""
from __future__ import annotations

import base64
import copy
import datetime as dt
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'python'))
from finrun_data.errors import DataError
from finrun_data.history_analysis import analysis_bundle, classify_hk, classify_us, derive_metadata, validate_analysis, year_end
from finrun_data.history_cache import HistoryService
from finrun_data.history_model import digest
from test_history_data import cn_envelope, hk_envelope, us_envelope, record, NOW


def cn_with_type():
    value = cn_envelope()
    raw = b'<input id="hidctype" value="3"><input id="secuCode123" value="600036.SH"><input id="sCode123" value="SH600036">'
    value['raw_responses'].append({'id': 'controlled.type', 'kind': 'company_type', 'provider': 'controlled', 'request': {'url': 'https://example.invalid'}, 'body_base64': base64.b64encode(raw).decode(), 'sha256': hashlib.sha256(raw).hexdigest(), 'bytes': len(raw)})
    value['request_count'] = 4
    return value


def hk_profile(code='00005', label='软件服务'):
    return record('hk_profile', {'result': {'data': [{'SECUCODE': code + '.HK', 'SECURITY_CODE': code, 'BELONG_INDUSTRY': label, 'YEAR_SETTLE_DAY': '12-31'}]}})


class MetadataTests(unittest.TestCase):
    def test_classification_is_taxonomy_based_not_security_whitelist(self):
        self.assertEqual(classify_us('3571'), 'nonfinancial')
        self.assertEqual(classify_us('6021'), 'financial')
        self.assertEqual(classify_us('6311'), 'financial')
        for code in ('6798', '6770', '9999', 'unknown'):
            self.assertEqual(classify_us(code), 'unconfirmed')
        self.assertEqual(classify_hk('软件服务'), 'nonfinancial')
        self.assertEqual(classify_hk('银行'), 'financial')
        self.assertEqual(classify_hk('房地产投资信托'), 'unconfirmed')
        self.assertEqual(classify_hk('软件服务-猜测'), 'unconfirmed')

    def test_cn_type_replayed_from_original_html(self):
        env = cn_with_type()
        meta = derive_metadata(env, [], NOW.isoformat())
        self.assertEqual(meta['eligibility']['state'], 'financial')
        env['dataset']['company']['sector_template'] = '4'
        with self.assertRaises(DataError):
            derive_metadata(env, [], NOW.isoformat())

    def test_hk_and_us_metadata_identity_is_authoritative(self):
        env = hk_envelope()
        meta = derive_metadata(env, [hk_profile()], NOW.isoformat())
        self.assertEqual(meta['eligibility']['state'], 'nonfinancial')
        with self.assertRaises(DataError):
            derive_metadata(env, [hk_profile(code='00700')], NOW.isoformat())
        env = us_envelope()
        profile = record('sec_profile', {'cik': '0000000001', 'tickers': ['TEST'], 'sic': '3571', 'fiscalYearEnd': '0928'})
        meta = derive_metadata(env, [profile], NOW.isoformat())
        self.assertEqual(meta['fiscal_profile']['year_end'], '09-28')
        self.assertEqual(meta['fiscal_profile']['policy'], 'current_profile_not_historical_proof')

    def test_year_end_does_not_invent_missing_dates(self):
        self.assertEqual(year_end('12月31日'), '12-31')
        self.assertIsNone(year_end('not-known'))
        self.assertIsNone(year_end('0230'))


class AnalysisCacheTests(unittest.IsolatedAsyncioTestCase):
    async def test_metadata_cache_and_force_failure_preserve_old_version(self):
        with tempfile.TemporaryDirectory() as directory:
            provider = type('Controlled', (), {'fetch': AsyncMock(return_value=cn_with_type())})()
            service = HistoryService(Path(directory), provider, clock=lambda: NOW)
            first = await analysis_bundle({'market': 'CN', 'code': '600036'}, service)
            second = await analysis_bundle({'market': 'CN', 'code': '600036'}, service)
            self.assertEqual(second['cache']['state'], 'hit')
            self.assertEqual(second['cache']['requests_this_call'], 0)
            self.assertEqual(first['analysis_input_hash'], second['analysis_input_hash'])
            self.assertEqual(provider.fetch.await_count, 1)
            forged = copy.deepcopy(first)
            forged['metadata']['eligibility']['state'] = 'nonfinancial'
            forged['metadata_hash'] = digest(forged['metadata'])
            forged['analysis_input_hash'] = digest({'history_input_hash': forged['history']['input_hash'], 'metadata_hash': forged['metadata_hash'], 'policy_version': forged['metadata']['policy_version']})
            with self.assertRaises(DataError):
                validate_analysis(forged)
            provider.fetch.side_effect = DataError('SOURCE_HTTP_ERROR', 'controlled')
            with self.assertRaises(DataError):
                await analysis_bundle({'market': 'CN', 'code': '600036', 'refresh': True}, service)
            explicit = await analysis_bundle({'market': 'CN', 'code': '600036', 'version': first['history']['input_hash']}, service)
            self.assertEqual(explicit['cache']['state'], 'explicit_version')

    async def test_extra_metadata_shares_original_raw_and_request_budgets(self):
        with tempfile.TemporaryDirectory() as directory:
            env = hk_envelope()
            service = HistoryService(Path(directory), type('Controlled', (), {'fetch': AsyncMock(return_value=env)})(), clock=lambda: NOW)
            acquired = {'records': [hk_profile()], 'request_count': 1}
            with patch('finrun_data.history_analysis.acquire', new=AsyncMock(return_value=acquired)) as sdk:
                result = await analysis_bundle({'market': 'HK', 'code': '00005'}, service)
            query = sdk.await_args.args[0]
            self.assertEqual(query['purpose'], 'identity')
            self.assertEqual(query['max_requests'], 32 - env['request_count'])
            self.assertEqual(query['max_raw_bytes'], 12 * 1024 * 1024 - sum(r['bytes'] for r in env['raw_responses']))
            self.assertEqual(result['metadata']['eligibility']['state'], 'nonfinancial')


if __name__ == '__main__':
    unittest.main()
