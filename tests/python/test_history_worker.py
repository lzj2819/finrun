import io
import json
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'python'))
from finrun_worker import history
from finrun_worker.driver import WorkerError

class HistoryWorkerTests(unittest.TestCase):
    def boot(self,**extra):
        return {'protocol_version':3,'run_id':'h-one','attempt_id':'a-one','epoch':1,'attempt_token':'x'*40,'go_url':'http://runtime:8080',**extra}
    def read(self,value):
        return history.read_bootstrap(io.BytesIO(json.dumps(value).encode()+b'\n'))
    def test_only_fetch_and_no_credentials(self):
        calls=[]
        def sender(boot,step,body):
            calls.append((step,body));return {'snapshot_id':boot.run_id,'snapshot_hash':'a'*64}
        out=history.run(self.read(self.boot()),sender)
        self.assertEqual(calls,[('fetch',{})]);self.assertEqual(out['status'],'history_ready');self.assertNotIn('attempt_token',out)
        for key in ('model_key','checkpoint_dsn','model_name','model_proxy'):
            with self.subTest(key=key),self.assertRaises(WorkerError):self.read(self.boot(**{key:'forbidden'}))
    def test_no_legacy_or_forged_identity(self):
        with self.assertRaises(WorkerError):self.read(self.boot(protocol_version=1))
        with self.assertRaises(WorkerError):history.run(self.read(self.boot()),lambda *args:{'snapshot_id':'other','snapshot_hash':'a'*64})
