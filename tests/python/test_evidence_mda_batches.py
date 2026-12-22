from archive_support import require_archive
import json,sys,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path[:0]=[str(ROOT/'python'),str(ROOT/'scripts')]
from compact_evidence_stage5 import unpack
from finrun_agent.evidence_semantic_projection import project_evidence
class BatchTest(unittest.TestCase):
 def test_full_coverage_and_independent_reconstruction(self):
  require_archive(ROOT / 'artifacts/validation/financial-evidence-b-admission-20261102-r6')
  for ticker in ('AAPL','MSFT'):
   dest=ROOT/'artifacts/validation/financial-evidence-b-admission-20261102-r6'/ticker
   read=lambda p:json.loads(p.read_text(encoding='utf8'))
   aliases=read(dest/'aliases.json')['evidence_refs']; view=read(dest/'model-evidence.json')
   blocks=read(ROOT/'artifacts/validation/financial-evidence-stage5-preparation-20261102-r1/comparison-pack-r7'/ticker/'B_candidate.json')['evidence']
   originals={b['document_sha256']+':'+b['block_id']:b for b in blocks}
   for row in view:
    source=project_evidence([originals[aliases[row['ref']]]])[0]
    for k in row:
     if k!='ref': self.assertEqual(row[k],source[k])
   parts=[unpack(read(dest/f'analyst{i}-request.json')['payload']['packed'])['evidence'] for i in (1,2)]
   self.assertEqual(parts[0]+parts[1],view)
   self.assertEqual(len(aliases),len(view))
if __name__=='__main__': unittest.main()
