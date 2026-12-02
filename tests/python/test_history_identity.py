from pathlib import Path
import sys
import unittest
import tempfile
from unittest.mock import AsyncMock,patch
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'python'))
from finrun_data.history_identity import identity,validate
from finrun_data.errors import DataError
from finrun_data.history_cache import HistoryService
from finrun_data.quota import DirectoryQuota

class HistoryIdentityTests(unittest.IsolatedAsyncioTestCase):
    def payload(self):return {'market':'HK','code':'00700','source_company_id':'00700.HK','history_input_hash':'a'*64,'previous_requests':29,'previous_raw_bytes':11*1024*1024,'remaining_seconds':19}
    async def test_metadata_has_only_remaining_budget_and_no_financial_requery(self):
        provider=AsyncMock(return_value={'records':[],'request_count':1})
        with tempfile.TemporaryDirectory() as directory:
            service=HistoryService(Path(directory))
            with patch('finrun_data.history_identity.acquire',provider),patch('finrun_data.history_identity.default_service',return_value=service):out=await identity(self.payload())
        query=provider.call_args.args[0];self.assertEqual(query['purpose'],'identity');self.assertEqual(query['max_requests'],3);self.assertEqual(query['max_raw_bytes'],1024*1024);self.assertEqual(query['max_seconds'],19);self.assertEqual(out['history_input_hash'],'a'*64)
    async def test_full_cache_preserves_terminal_source_diagnostics(self):
        records=[{'id':'profile','body':'retained-source-diagnostic'}]
        with tempfile.TemporaryDirectory() as directory:
            service=HistoryService(Path(directory));service.quota=DirectoryQuota(Path(directory),1)
            with patch('finrun_data.history_identity.acquire',AsyncMock(return_value={'records':records,'request_count':1})),patch('finrun_data.history_identity.default_service',return_value=service):
                with self.assertRaises(DataError) as caught:await identity(self.payload())
            self.assertEqual(caught.exception.code,'HISTORY_CACHE_FULL')
            self.assertEqual(caught.exception.details['raw_responses'][0]['body'],'retained-source-diagnostic')
            self.assertFalse(list(Path(directory).rglob('*.json')))
    async def test_exhausted_or_unproven_time_cannot_expand_budget(self):
        for field,value in [('previous_requests',32),('previous_raw_bytes',12*1024*1024),('remaining_seconds',0),('remaining_seconds',121)]:
            p=self.payload();p[field]=value
            with self.assertRaises(DataError):validate(p)
