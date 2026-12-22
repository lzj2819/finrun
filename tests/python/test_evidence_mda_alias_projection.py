from archive_support import require_archive
import copy,json,sys,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT/'python'))
from finrun_agent.evidence_mda_alias_projection import project_catalog,encode_refs,expand_refs
from finrun_agent.evidence_semantic_projection import project_evidence
class AliasProjectionTest(unittest.TestCase):
 def test_round_trip_source_and_semantics(self):
  require_archive(ROOT / 'artifacts/validation/financial-evidence-stage5-preparation-20261102-r1')
  base=ROOT/'artifacts/validation/financial-evidence-stage5-preparation-20261102-r1/comparison-pack-r7'
  for ticker in ('AAPL','MSFT'):
   original=json.loads((base/ticker/'B_candidate.json').read_text(encoding='utf8'))['evidence']
   catalog={b['document_sha256']+':'+b['block_id']:{'block':b,'supported_periods':['2025'],'source_period_binding':'test'} for b in original}
   rows,aliases=project_catalog(catalog)
   self.assertEqual(expand_refs(encode_refs(list(catalog),aliases),aliases),list(catalog))
   for row in rows:
    src=project_evidence([catalog[aliases[row['ref']]]['block']])[0]
    for k,v in row.items():
     if k not in ('ref','supported_periods','source_period_binding'): self.assertEqual(v,src[k])
    self.assertEqual(row['supported_periods'],['2025'])
 def test_unknown_fails(self):
  with self.assertRaises(ValueError): expand_refs(['E9999'],{})
  with self.assertRaises(ValueError): encode_refs(['bad'],{})
if __name__=='__main__': unittest.main()
