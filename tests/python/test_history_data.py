"""History data contracts, native currency, replay, cache and isolated SDK use."""
from __future__ import annotations

import asyncio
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
from finrun_data.history_cache import HistoryService
from finrun_data.history_model import FIELD_MAP, digest, effective_hash, signal_hash, symbol, validate_envelope
from finrun_data.history_provider import normalize_cn, normalize_hk, normalize_us, replay
from finrun_data.history_provider import sec_objects
from finrun_data.operations import OperationManager

END = '2026-06-30'
NOW = dt.datetime(2026,10,20,tzinfo=dt.timezone.utc)


def record(kind, obj):
    raw = json.dumps(obj,ensure_ascii=False,separators=(',',':')).encode()
    return {'id':'test.'+kind,'provider':'controlled','kind':kind,'request':{'url':'https://example.invalid'},
            'body_base64':base64.b64encode(raw).decode(),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw)}


def cn_envelope():
    company = {'code':'600036','exchange':'SH','name':'受控测试银行','org_id':'controlled', 'industry':'银行','company_type':'3'}
    records = []
    for kind in ('balance_sheet','income_statement','cash_flow'):
        row = {'SECURITY_CODE':'600036','SECUCODE':'600036.SH','REPORT_DATE':END,'CURRENCY':'CNY','REPORT_TYPE':'中报'}
        row.update({raw:'9007199254740993.01' for field,(table,raw) in FIELD_MAP.items() if table==kind})
        records.append(record(kind,{'data':[row]}))
    context={'market':'CN','code':'600036','company':company,'ends':[END],'observed_at':NOW.isoformat(),'as_of':'2026-10-20','sdk':{'akshare':'1.19.1'}}
    return normalize_cn(company,[END],records,context)


def hk_envelope(currency='USD', duplicate=False):
    meta=[{'REPORT_DATE':END,'REPORT_TYPE':'中报','CURRENCY':'美元','ACCOUNT_STANDARD':'国际会计准则'}]
    row={'SECUCODE':'00005.HK','SECURITY_CODE':'00005','SECURITY_NAME_ABBR':'受控测试港股','ORG_TYPE':'001',
         'REPORT_DATE':END,'STD_REPORT_DATE':END,'CURRENCY_CODE':currency,'STD_ITEM_CODE':'001001999','ITEM_NAME':'总资产','AMOUNT':'123.45'}
    data=[row,copy.deepcopy(row)] if duplicate else [row]
    records=[record('balance_sheet',{'result':{'data':data}})]
    context={'market':'HK','code':'00005','metadata':meta,'observed_at':NOW.isoformat(),'as_of':'2026-10-20'}
    return normalize_hk('00005',meta,records,context)


def us_envelope(ambiguous=False):
    submissions={'cik':'1','tickers':['TEST'],'name':'Controlled SEC Company','exchanges':['NYSE'],'filings':{'recent':{'form':['10-Q'],'reportDate':[END],'filingDate':['2026-07-20']}}}
    values=[{'start':'2026-01-01','end':END,'filed':'2026-07-20','form':'10-Q','val':200},
            {'start':'2026-04-01','end':END,'filed':'2026-07-20','form':'10-Q','val':120}]
    if ambiguous:
        values.append({**values[0],'val':201})
    facts={'cik':1,'facts':{'us-gaap':{'Revenues':{'label':'Revenue','units':{'USD':values}},
                                  'NetIncomeLoss':{'label':'Parent profit','units':{'USD':[{**values[0],'val':20}]}}}}}
    context={'market':'US','code':'TEST','cik':'0000000001','observed_at':NOW.isoformat(),'as_of':'2026-10-20'}
    records=[record('submissions',submissions),record('companyfacts',facts)]
    return normalize_us('TEST','0000000001',submissions,facts,records,context)


class HistoryContractTests(unittest.TestCase):
    def test_cn_source_contract_rejects_identity_scope_and_duplicate_drift(self):
        original = cn_envelope()
        context = copy.deepcopy(original['normalization_context'])
        original_rows = json.loads(base64.b64decode(original['raw_responses'][0]['body_base64']))['data']
        for mutation, expected in (
            (lambda row: row.update(SECURITY_CODE='000001'), 'DATA_IDENTITY_MISMATCH'),
            (lambda row: row.update(CURRENCY='USD'), 'DATA_SCOPE_UNCONFIRMED'),
            (lambda row: row.update(CONSOLIDATION='母公司'), 'DATA_SCOPE_UNCONFIRMED'),
            (lambda row: row.update(REPORT_TYPE='年报'), 'DATA_SCOPE_UNCONFIRMED'),
        ):
            with self.subTest(expected=expected):
                row = copy.deepcopy(original_rows[0])
                mutation(row)
                responses = copy.deepcopy(original['raw_responses'])
                responses[0] = record('balance_sheet', {'data': [row]})
                with self.assertRaises(DataError) as caught:
                    normalize_cn(context['company'], [END], responses, context)
                self.assertEqual(caught.exception.code, expected)
        responses = copy.deepcopy(original['raw_responses'])
        responses[0] = record('balance_sheet', {'data': [original_rows[0], original_rows[0]]})
        with self.assertRaises(DataError) as caught:
            normalize_cn(context['company'], [END], responses, context)
        self.assertEqual(caught.exception.code, 'DATA_VERSION_AMBIGUOUS')

    def test_three_market_codes_do_not_accept_urls_or_guess_other_markets(self):
        self.assertEqual(symbol('HK','700.HK'),'00700')
        self.assertEqual(symbol('US','aapl'),'AAPL')
        for market,code in (('HK','https://example.com'),('US','../TEST'),('CN','00005'),('BJ','123456')):
            with self.assertRaises(DataError):symbol(market,code)

    def test_seventeen_fields_and_large_decimal_round_trip(self):
        value=cn_envelope()
        fields=value['dataset']['periods'][0]['fields']
        self.assertEqual(len(fields),17)
        self.assertEqual(fields['total_assets']['value_decimal'],'9007199254740993.01')
        self.assertEqual(fields['total_assets']['period_basis'],'instant')
        self.assertIsNone(fields['total_assets']['period_start'])
        self.assertEqual(fields['revenue']['period_start'],'2026-01-01')
        self.assertEqual(replay(value)['input_hash'],value['input_hash'])

    def test_original_response_tamper_and_rehashed_wrong_value_rejected(self):
        value=cn_envelope();value['raw_responses'][0]['body_base64']=base64.b64encode(b'{}').decode()
        with self.assertRaises(DataError):validate_envelope(value)
        value=cn_envelope();value['dataset']['periods'][0]['fields']['total_assets']['value_decimal']='7'
        value['input_hash']=digest(value['dataset']);value['effective_hash']=effective_hash(value['dataset']);value['signal_hash']=signal_hash(value['dataset'])
        with self.assertRaises(DataError) as caught:replay(value)
        self.assertEqual(caught.exception.code,'HISTORY_REPLAY_MISMATCH')

    def test_effective_hash_tracks_old_period_values_not_observation_time(self):
        value=cn_envelope()['dataset'];before=effective_hash(value)
        value['observed_at']='2026-10-21T00:00:00+00:00'
        self.assertEqual(effective_hash(value),before)
        value['periods'][0]['fields']['inventory']['value_decimal']='1'
        self.assertNotEqual(effective_hash(value),before)

    def test_hk_native_usd_and_no_cash_equivalent_guess(self):
        value=hk_envelope();fields=value['dataset']['periods'][0]['fields']
        self.assertEqual(fields['total_assets']['currency'],'USD')
        self.assertEqual(fields['total_assets']['value_decimal'],'123.45')
        self.assertIsNone(fields['monetary_funds']['value_decimal'])
        with self.assertRaises(DataError):hk_envelope(currency='CNY')

    def test_hk_duplicate_item_is_unknown_not_arbitrary_choice(self):
        self.assertEqual(hk_envelope(duplicate=True)['dataset']['periods'][0]['fields']['total_assets']['missing_reason'],'source_field_ambiguous')

    def test_us_selects_ytd_and_does_not_equate_parent_to_consolidated_profit(self):
        value=us_envelope();fields=value['dataset']['periods'][0]['fields']
        self.assertEqual(fields['revenue']['value_decimal'],'200')
        self.assertEqual(fields['revenue']['period_start'],'2026-01-01')
        self.assertIsNone(fields['net_profit']['value_decimal'])
        self.assertEqual(fields['parent_net_profit']['value_decimal'],'20')
        self.assertEqual(replay(value)['input_hash'],value['input_hash'])

    def test_us_ambiguous_same_filing_date_facts_are_not_selected(self):
        fields=us_envelope(ambiguous=True)['dataset']['periods'][0]['fields']
        self.assertIsNone(fields['revenue']['value_decimal'])
        self.assertEqual(fields['revenue']['missing_reason'],'source_fact_ambiguous')

    def test_history_input_is_separate_and_strict(self):
        value=OperationManager.validate_input('history.1','history_bundle',{'market':'US','code':'AAPL'},120)
        self.assertEqual(value['payload']['code'],'AAPL')
        for payload in ({'market':'US','code':'AAPL','url':'https://example.com'}, {'market':'US','code':'AAPL','refresh':'yes'}, {'market':'US','code':'AAPL','refresh':True,'version':'a'*64}):
            with self.assertRaises(Exception):OperationManager.validate_input('h','history_bundle',payload,120)

    def test_sec_directory_and_assets_define_financial_periods_without_submission_index(self):
        value=us_envelope()
        facts=json.loads(base64.b64decode(value['raw_responses'][1]['body_base64']))
        facts['entityName']='Controlled SEC Company'
        facts['facts']['us-gaap']['Assets']={'units':{'USD':[{'end':END,'filed':'2026-07-20','form':'10-Q','val':1000}]}}
        raw=[record('sec_directory',{'fields':['cik','name','ticker','exchange'],'data':[[1,'Controlled SEC Company','TEST','NYSE']]}),record('companyfacts',facts)]
        identity,returned=sec_objects(raw,'TEST','2026-10-20')
        self.assertEqual(identity['filings']['recent']['reportDate'],[END])
        self.assertEqual(identity['tickers'],['TEST'])
        self.assertEqual(identity['exchanges'],['NYSE'])
        with self.assertRaises(DataError):sec_objects(raw,'WRONG','2026-10-20')

    def test_larger_result_budget_is_history_only_and_custom_limits_still_apply(self):
        manager=OperationManager(lambda:None)
        old=type('Operation',(),{'kind':'bundle'})()
        new=type('Operation',(),{'kind':'history_bundle'})()
        self.assertEqual(manager.result_limit(old),16*1024*1024)
        self.assertEqual(manager.result_limit(new),24*1024*1024)
        small=OperationManager(lambda:None,max_result_bytes=1024)
        self.assertEqual(small.result_limit(new),1024)


class HistoryCacheTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.provider=type('Provider',(),{})()
        self.provider.fetch=AsyncMock(side_effect=lambda *args:cn_envelope())
        self.now=NOW
        self.service=HistoryService(Path(self.temp.name),self.provider,clock=lambda:self.now)
        self.args={'market':'CN','code':'600036'}

    async def asyncTearDown(self):
        self.temp.cleanup()

    async def test_hit_does_not_fetch_again_and_preserves_time(self):
        first=await self.service.run(self.args);second=await self.service.run(self.args)
        self.assertEqual(self.provider.fetch.await_count,1)
        self.assertEqual(second['cache']['state'],'hit')
        self.assertEqual(first['dataset']['observed_at'],second['dataset']['observed_at'])

    async def test_exact_24_hour_expiry_and_forced_refresh(self):
        await self.service.run(self.args)
        self.now+=dt.timedelta(hours=24)
        await self.service.run(self.args)
        await self.service.run({**self.args,'refresh':True})
        self.assertEqual(self.provider.fetch.await_count,3)

    async def test_failed_refresh_does_not_fall_back_old_version_can_be_explicit(self):
        first=await self.service.run(self.args)
        self.provider.fetch.side_effect=DataError('SOURCE_ACCESS_DENIED','controlled')
        with self.assertRaises(DataError):await self.service.run({**self.args,'refresh':True})
        old=await self.service.run({**self.args,'version':first['input_hash']})
        self.assertEqual(old['cache']['state'],'explicit_version')
        self.assertEqual(self.provider.fetch.await_count,2)

    async def test_concurrent_cache_misses_are_coalesced(self):
        first,second=await asyncio.gather(self.service.run(self.args),self.service.run(self.args))
        self.assertEqual(self.provider.fetch.await_count,1)
        self.assertEqual({first['cache']['state'],second['cache']['state']},{'network','hit'})

    async def test_corrupted_cache_does_not_silently_refetch(self):
        await self.service.run(self.args)
        path=self.service.versions('CN','600036')[0]['path'];path.write_bytes(b'{}')
        with self.assertRaises(DataError):await self.service.run(self.args)
        self.assertEqual(self.provider.fetch.await_count,1)

    async def test_exchange_hint_cache_identity_is_validated(self):
        first=await self.service.run({'market':'CN','code':'600036.SH'})
        second=await self.service.run({'market':'CN','code':'SH600036'})
        self.assertEqual(first['input_hash'],second['input_hash'])
        self.assertEqual(self.provider.fetch.await_count,1)
        with self.assertRaises(DataError):await self.service.run({'market':'CN','code':'600036.SZ'})


class SDKOwnershipTests(unittest.IsolatedAsyncioTestCase):
    async def test_cancel_waits_for_actual_sdk_process_exit(self):
        from finrun_data.sdk_acquire import acquire
        original=asyncio.create_subprocess_exec
        ready=asyncio.Event()
        processes=[]
        async def controlled(*args,**kwargs):
            child=await original(sys.executable,'-c','import time; time.sleep(60)',**kwargs)
            processes.append(child);ready.set();return child
        with patch('finrun_data.sdk_acquire.asyncio.create_subprocess_exec',side_effect=controlled):
            task=asyncio.create_task(acquire({'market':'HK','code':'00700'}))
            await asyncio.wait_for(ready.wait(),5)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):await task
        self.assertIsNotNone(processes[0].returncode)

    async def test_history_http_auth_validation_terminal_and_ack(self):
        import httpx
        from finrun_data.app import create_app
        class Controlled:
            async def run(self,kind,payload):return cn_envelope()
        manager=OperationManager(Controlled)
        app=create_app(manager=manager,token='history-test-only-token-0123456789')
        headers={'x-finrun-token':'history-test-only-token-0123456789','x-finrun-instance':manager.instance_id}
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
            body={'operation_id':'history-http','kind':'history_bundle','payload':{'market':'CN','code':'600036'},'timeout_seconds':120}
            self.assertEqual((await client.post('/v1/operations',json=body)).status_code,401)
            self.assertEqual((await client.post('/v1/operations',json={**body,'payload':{**body['payload'],'url':'https://example.com'}},headers=headers)).status_code,422)
            self.assertEqual((await client.post('/v1/operations',json=body,headers=headers)).status_code,202)
            await asyncio.wait_for(manager.records['history-http'].ended.wait(),2)
            response=(await client.get('/v1/operations/history-http',headers=headers)).json()
            self.assertEqual(response['status'],'completed')
            self.assertEqual(response['result']['schema_version'],'history-envelope.1.0')
            ack=await client.post('/v1/operations/history-http/ack',headers=headers,json={'receipt_sha256':response['receipt_sha256']})
            self.assertEqual(ack.status_code,200)
        await manager.shutdown()


if __name__=='__main__':
    unittest.main()
