from archive_support import require_archive
import copy
import hashlib
import json
import pathlib
import sys
import unittest
from unittest.mock import patch
ROOT=pathlib.Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT/'python'))
import finrun_agent.evidence_draft_compiler_v2 as compiler
from finrun_agent.evidence_research_experimental import digest

class ContextNoteTests(unittest.TestCase):
    def test_explicit_binding_and_coverage(self):
        require_archive(ROOT / 'artifacts/validation/evidence-draft-v2-offline-20261103-r3')
        case=ROOT/'artifacts/acceptance/evidence-current-mda-bc-corrected-20261103-r3/AAPL-B_current_MDA'
        req=json.loads((case/'frozen-requests/2-original.json').read_bytes());aliases=json.loads((case/'frozen-requests/2-aliases.json').read_bytes()); manifest=json.loads((case/'manifest.json').read_bytes());indices=[(ROOT/r['path']).read_bytes() for r in manifest['indices']];raw=(case/'provider/2-raw-response.json').read_bytes();alignment=json.loads((ROOT/'artifacts/validation/financial-evidence-parser-20261028-r5/aapl-alignment-v3.json').read_bytes())
        saved=json.loads((ROOT/'artifacts/validation/evidence-draft-v2-offline-20261103-r3/AAPL-B_current_MDA.json').read_bytes());decision=saved['context_notes'][0]['decision']
        args={'expected_raw_sha256':hashlib.sha256(raw).hexdigest(),'request':req,'expected_request_sha256':digest(req),'aliases':aliases,'index_bytes':indices,'alignment':alignment,'context_note_decisions':[decision]}
        prepared=compiler._context(req,aliases,indices,alignment)
        with patch.object(compiler,'_context',return_value=prepared):
            result=compiler.migrate_legacy_draft(raw,**args)
            self.assertEqual(result['context_notes'][0]['original_claim'],saved['context_notes'][0]['original_claim'])
            for key in ('expected_original_claim_sha256','source_witness_hashes'):
                bad=copy.deepcopy(decision);bad[key]='bad' if key=='expected_original_claim_sha256' else {}
                with self.assertRaisesRegex(compiler.ResearchError,'CONTEXT_NOTE_BINDING_MISMATCH'):
                    compiler.migrate_legacy_draft(raw,**{**args,'context_note_decisions':[bad]})
            bad=copy.deepcopy(decision);bad['claim_id']='numeric_revenue'
            with self.assertRaisesRegex(compiler.ResearchError,'NUMERIC_CONTEXT_NOTE_FORBIDDEN'):
                compiler.migrate_legacy_draft(raw,**{**args,'context_note_decisions':[bad]})
            data=json.loads(raw);reply=json.loads(data['choices'][0]['message']['content'])
            for c in reply['claims']:
                if c['claim_id']=='numeric_revenue': c['question_refs'].remove('q1')
                if c['claim_id']=='revenue_drivers_company': c['question_refs']=['q2']
            data['choices'][0]['message']['content']=json.dumps(reply,ensure_ascii=False)
            mutated=json.dumps(data,ensure_ascii=False).encode()
            with self.assertRaisesRegex(compiler.ResearchError,'QUESTION_COVERAGE_INCOMPLETE'):
                compiler.migrate_legacy_draft(mutated,**{**args,'expected_raw_sha256':hashlib.sha256(mutated).hexdigest()})

if __name__=='__main__': unittest.main()
