"""Evidence aggregation rejects tampering and a selected/duplicate denominator."""
from archive_support import require_archive
from copy import deepcopy
import json
from pathlib import Path
import sys,tempfile,unittest
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT/'scripts'))
from evaluate_live_reports import CATALOG,load_evaluation,new_descriptor,provider_usage
class EvaluationEvidenceTests(unittest.TestCase):
 def test_all_failures_and_zero_send_batch_remain_in_denominator(self):
  require_archive((ROOT / json.loads(CATALOG.read_bytes())['batches'][0]['manifest']).parent)
  rows,_=load_evaluation(json.loads(CATALOG.read_text(encoding='utf8'))['batches'])
  self.assertEqual(len(rows),9);self.assertEqual(sum(r['formal_report_success'] for r in rows),4)
  zero=[r for r in rows if r['batch']=='agent-a28-reader-live-20261026']
  self.assertEqual(len(zero),3);self.assertTrue(all(r['send_reservations']==0 and not r['formal_report_success'] for r in zero))
 def test_hash_tamper_missing_market_and_repeated_batch_rejected(self):
  require_archive((ROOT / json.loads(CATALOG.read_bytes())['batches'][0]['manifest']).parent)
  d=json.loads(CATALOG.read_text(encoding='utf8'))['batches'][0]
  with self.assertRaisesRegex(ValueError,'Duplicate batch'):load_evaluation([d,d])
  missing=deepcopy(d);missing['markets']=['CN','HK']
  with self.assertRaisesRegex(ValueError,'three market'):load_evaluation([missing])
  with tempfile.TemporaryDirectory() as folder:
   root=Path(folder);manifest=ROOT/d['manifest'];target=root/d['manifest'];target.parent.mkdir(parents=True)
   target.write_bytes(manifest.read_bytes())
   for market in d['markets']:
    p=manifest.parent/(market+'-detail.json');(target.parent/p.name).write_bytes(p.read_bytes())
   (target.parent/'CN-detail.json').write_bytes(b'{}')
   with self.assertRaisesRegex(ValueError,'Detail hash'):load_evaluation([d],root)
  with self.assertRaisesRegex(ValueError,'reading3 scope'):new_descriptor(ROOT/d['manifest'])
 def test_incomplete_or_invalid_supplier_usage_does_not_become_zero(self):
  for usage in ({'total_tokens':5},{'prompt_tokens':True,'completion_tokens':0,'total_tokens':1},{'prompt_tokens':0,'completion_tokens':-1,'total_tokens':1}):
   complete,totals=provider_usage([{'usage':usage}]);self.assertFalse(complete);self.assertTrue(all(x is None for x in totals.values()))
  complete,totals=provider_usage([]);self.assertTrue(complete);self.assertEqual(totals['total_tokens'],0)
if __name__=='__main__':unittest.main()

