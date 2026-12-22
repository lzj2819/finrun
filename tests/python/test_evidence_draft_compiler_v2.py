from archive_support import require_archive
import hashlib
import json
import pathlib
import sys
import unittest
import jsonschema

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'python'))
from finrun_agent.evidence_draft_compiler_v2 import migrate_legacy_draft, SCHEMA, ResearchError
from finrun_agent.evidence_research_experimental import digest

class DraftCompilerV2Tests(unittest.TestCase):
    def test_model_grammar_forbids_program_fields(self):
        schema = json.loads(SCHEMA.read_bytes())
        row = {'claim_id':'x','text_zh':'尚待核验。','type':'unverified','evidence_refs':[],'question_refs':['q'],'limitations':['资料不足。'],'conflicts':[]}
        jsonschema.validate({'action':'submit','claims':[row]}, schema)
        for field in ('scope','periods','fact_refs','calculation_refs'):
            with self.assertRaises(jsonschema.ValidationError):
                jsonschema.validate({'action':'submit','claims':[{**row,field:[]}]}, schema)

    def test_four_frozen_actual_drafts(self):
        require_archive(ROOT / 'artifacts/acceptance/evidence-current-mda-bc-corrected-20261103-r3')
        base = ROOT / 'artifacts/acceptance/evidence-current-mda-bc-corrected-20261103-r3'
        outcomes = {}
        for case in sorted(base.glob('*_current_MDA')):
            req=json.loads((case/'frozen-requests/2-original.json').read_bytes())
            aliases=json.loads((case/'frozen-requests/2-aliases.json').read_bytes())
            manifest=json.loads((case/'manifest.json').read_bytes())
            indices=[(ROOT/i['path']).read_bytes() for i in manifest['indices']]
            raw=(case/'provider/2-raw-response.json').read_bytes()
            align=json.loads((ROOT/f'artifacts/validation/financial-evidence-parser-20261028-r5/{case.name.split("-")[0].lower()}-alignment-v3.json').read_bytes())
            args=dict(expected_raw_sha256=hashlib.sha256(raw).hexdigest(),request=req,expected_request_sha256=digest(req),aliases=aliases,index_bytes=indices,alignment=align)
            with self.assertRaisesRegex(ResearchError, 'PARENT_HASH_MISMATCH'):
                migrate_legacy_draft(raw,**{**args,'expected_raw_sha256':'0'*64})
            try:
                result=migrate_legacy_draft(raw,**args)
                self.assertTrue(result['body_unchanged'])
                for alias, entry in result['enriched_evidence'].items():
                    self.assertEqual(entry['block'], req['payload']['evidence'][aliases[alias]]['block'])
                    self.assertIn('version', entry['source_period_binding'])
                    self.assertEqual(entry['period_proof_v2']['original_source_period_binding'], req['payload']['evidence'][aliases[alias]]['source_period_binding'])
                self.assertEqual(result['status'],'recompiled_candidate_not_reviewed_or_accepted')
                for c in result['claims']:
                    if c['type']=='unverified': self.assertEqual(c['scope'],'unknown')
                outcomes[case.name]=f"candidate:{len(result['excluded_notes'])}"
            except ResearchError as exc:
                outcomes[case.name]=str(exc).split(':')[0]
        self.assertEqual(outcomes, {'AAPL-B_current_MDA':'EVIDENCE_PERIOD_UNKNOWN','AAPL-C_current_MDA':'candidate:0','MSFT-B_current_MDA':'candidate:0','MSFT-C_current_MDA':'candidate:1'})

if __name__=='__main__': unittest.main()
