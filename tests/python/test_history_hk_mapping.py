"""HK direct total mapping, immutable legacy replay and cache namespace policy."""
import copy
import tempfile
from pathlib import Path
import unittest
from unittest.mock import AsyncMock
from test_history_data import record,NOW
from finrun_data.history_model import HK_MAPPING_VERSION,MAPPING_VERSION,json_bytes
from finrun_data.history_provider import normalize_hk,replay
from finrun_data.history_cache import HistoryService

def envelope(mapping=HK_MAPPING_VERSION,*,missing=False,duplicate=False,wrong_code=False):
    metadata=[];income=[]
    for year,total,turnover,others in [(2025,'751766000000','743689000000','8077000000'),(2024,'660257000000','652498000000','7759000000')]:
        end=f'{year}-12-31';metadata.append({'REPORT_DATE':end,'REPORT_TYPE':'年报','ACCOUNT_STANDARD':'IFRS','CURRENCY':'人民币'})
        base={'SECUCODE':'00700.HK','SECURITY_CODE':'00700','SECURITY_NAME_ABBR':'Controlled HK total','ORG_TYPE':'001','REPORT_DATE':end,'STD_REPORT_DATE':end,'REPORT_TYPE':'年报','START_DATE':f'{year}-01-01','CURRENCY_CODE':'CNY','ACCOUNT_STANDARD':'IFRS','FISCAL_YEAR':'12-31','ORIG_FISCAL_YEAR':end,'DATE_TYPE_CODE':'001'}
        income.extend([{**base,'ITEM_NAME':'营业额','STD_ITEM_CODE':'004001001','AMOUNT':turnover},{**base,'ITEM_NAME':'其他营业收入','STD_ITEM_CODE':'004001002','AMOUNT':others}])
        if not missing:income.append({**base,'ITEM_NAME':'营运收入','STD_ITEM_CODE':'wrong' if wrong_code else '004001999','AMOUNT':total})
    if duplicate:income.append(copy.deepcopy(income[-1]))
    records=[record('income_statement',{'result':{'data':income}})]
    context={'market':'HK','code':'00700','metadata':metadata,'observed_at':NOW.isoformat(),'as_of':'2026-10-20'}
    return normalize_hk('00700',metadata,records,context,mapping=mapping)

class HKMappingTests(unittest.IsolatedAsyncioTestCase):
    def test_total_is_direct_source_fact_and_old_mapping_replays_without_change(self):
        new=envelope();old=envelope(MAPPING_VERSION)
        f=new['dataset']['periods'][0]['fields']['revenue']
        self.assertEqual((f['value_decimal'],f['source_field'],f['source_label']),('751766000000','004001999','营运收入'))
        self.assertEqual(old['dataset']['periods'][0]['fields']['revenue']['value_decimal'],'743689000000')
        for value in (old,new):self.assertEqual(replay(value)['dataset'],value['dataset'])
        self.assertNotEqual(new['input_hash'],old['input_hash'])
    def test_missing_or_wrong_total_code_does_not_sum_or_fall_back(self):
        for kwargs in ({'missing':True},{'wrong_code':True}):
            f=envelope(**kwargs)['dataset']['periods'][0]['fields']['revenue']
            self.assertIsNone(f['value_decimal']);self.assertEqual(f['missing_reason'],'total_revenue_unconfirmed')
        self.assertEqual(envelope(duplicate=True)['dataset']['periods'][1]['fields']['revenue']['missing_reason'],'source_field_ambiguous')
    async def test_current_cache_never_reuses_legacy_but_explicit_old_is_readable(self):
        with tempfile.TemporaryDirectory() as directory:
            old=envelope(MAPPING_VERSION);new=envelope();provider=AsyncMock();provider.fetch.return_value=new
            service=HistoryService(Path(directory),provider,clock=lambda:NOW)
            old_dir=service.directory/service.key('HK','00700',mapping=MAPPING_VERSION)
            service._save(old_dir,'old.json',old);before=(old_dir/'old.json').read_bytes()
            explicit=await service.run({'market':'HK','code':'00700','version':old['input_hash']})
            self.assertEqual(explicit['input_hash'],old['input_hash']);provider.fetch.assert_not_called()
            current=await service.run({'market':'HK','code':'00700'})
            self.assertEqual(current['dataset']['mapping_version'],HK_MAPPING_VERSION);provider.fetch.assert_awaited_once()
            self.assertEqual((old_dir/'old.json').read_bytes(),before)
            self.assertEqual(len(service.versions('HK','00700')),2)
            self.assertEqual((await service.run({'market':'HK','code':'00700'}))['cache']['state'],'hit')
