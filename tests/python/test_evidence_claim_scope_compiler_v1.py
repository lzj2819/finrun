from archive_support import require_archive
import json
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / 'python'))
from finrun_agent.evidence_claim_scope_compiler_v1 import compile_draft, migrate_legacy_draft, validate_compiled, ResearchError
from finrun_agent.evidence_research_experimental import digest

ROOT = pathlib.Path(__file__).resolve().parents[2]
CASES = ROOT / 'artifacts/acceptance/evidence-current-mda-bc-corrected-20261103-r3'

class ScopeCompilerActualTests(unittest.TestCase):
    def test_saved_responses(self):
        require_archive(CASES)
        cases = sorted(CASES.glob('*_current_MDA'))
        self.assertEqual(len(cases), 4)
        outcomes = {}
        for p in cases:
            x = json.loads((p / 'frozen-requests/2-original.json').read_text(encoding='utf-8'))
            q, frozen = x['payload'], x['frozen']
            aliases = json.loads((p / 'frozen-requests/2-aliases.json').read_text(encoding='utf-8'))
            evidence = {a: q['evidence'][v] for a, v in aliases.items()}
            raw = (p / 'provider/2-raw-response.json').read_bytes()
            alignment = json.loads((ROOT / f'artifacts/validation/financial-evidence-parser-20261028-r5/{p.name.split("-")[0].lower()}-alignment-v3.json').read_bytes())
            rows = {digest(row): row for filing in alignment['filings'] for row in filing['results']}
            try:
                result = migrate_legacy_draft(raw, q['facts'], q['calculations'], evidence, frozen, alignment_rows=rows)
                original = json.loads(json.loads(raw)['choices'][0]['message']['content'])['claims']
                for old, new in zip(original, result['claims']):
                    self.assertEqual({k:v for k,v in old.items() if k != 'scope'}, {k:v for k,v in new.items() if k != 'scope'})
                import hashlib
                self.assertEqual(result['raw_response_sha256'], hashlib.sha256(raw).hexdigest())
                periods = set(frozen['document_periods'].values()) | {v for fact in q['facts'].values() for v in fact.get('periods', [])}
                validate_compiled(result['claims'], q['facts'], q['calculations'], evidence, q['questions'], periods, q['numeric_claim_templates'], q['comparability'])
                outcomes[p.name] = 'OK'
                with self.assertRaises(ResearchError): compile_draft(result['claims'], q['facts'], q['calculations'], evidence)
                with self.assertRaises(ResearchError): migrate_legacy_draft(raw, q['facts'], q['calculations'], evidence, frozen, 'wrong')
            except ResearchError as e:
                outcomes[p.name] = str(e)
        self.assertEqual(outcomes, {'AAPL-B_current_MDA':'SOURCE_SCOPE_UNDETERMINED','AAPL-C_current_MDA':'OK','MSFT-B_current_MDA':'UNSUPPORTED_EVIDENCE_PERIOD','MSFT-C_current_MDA':'UNSUPPORTED_EVIDENCE_PERIOD'})

if __name__ == '__main__': unittest.main()
