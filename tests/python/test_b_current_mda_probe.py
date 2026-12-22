from archive_support import require_archive
import json
import unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
class BAdmissionProbeTest(unittest.TestCase):
 def test_specs_bind_exact_projected_current_item7(self):
  require_archive(ROOT / 'artifacts/validation/financial-evidence-b-admission-20261102-r1')
  import sys
  sys.path.insert(0,str(ROOT/'python'))
  from finrun_data.sec_retrieval_v4 import item_number
  base=ROOT/'artifacts/validation/financial-evidence-b-admission-20261102-r1'
  for ticker in ('AAPL','MSFT'):
   spec=json.loads((base/ticker/'spec.json').read_text(encoding='utf8'))
   source=json.loads((ROOT/'artifacts/validation/financial-evidence-semantic-20261102-r3'/ticker/'B_candidate.json').read_text(encoding='utf8'))
   expected=[b for b in source['evidence'] if b['document_sha256']==spec['document_sha256'] and item_number(b['section_path'][0])=='7']
   self.assertEqual(spec['evidence'],expected)
   self.assertEqual(spec['allowed_block_ids'],[b['block_id'] for b in expected])
   self.assertFalse(spec['live_execution_allowed'])
if __name__=='__main__': unittest.main()
