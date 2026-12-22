from archive_support import require_archive
import json
from pathlib import Path
import sys
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'python'))
from finrun_agent.evidence_semantic_projection import project_evidence

class SemanticProjectionTests(unittest.TestCase):
    def test_spans_and_unknown_cells(self):
        cell = {'row':0,'column':0,'rowspan':2,'colspan':1,'text':'','tag':'td','is_explicit_header':False,'header_refs':[],'status':'mapped','locator':'/x'}
        b = {'document_sha256':'abc','block_id':'/b','chunk_sha256':'def','source_text':'text','table_structure':{'cells':[cell], 'grid':[[0]]}}
        p = project_evidence([b])[0]
        self.assertEqual(p['table_structure']['semantic_cells'][0], [0,0,''])
        self.assertEqual(p['table_structure']['semantic_exceptions'], [[0,0,{'rowspan': 2}]])
        self.assertEqual(p['evidence_ref'], 'abc:/b')
        self.assertEqual(p['chunk_sha256'], 'def')
        self.assertIn('grid', b['table_structure'])

    def test_actual_catalog_raw_html_and_identity(self):
        require_archive(Path(__file__).resolve().parents[2] / 'artifacts/validation/financial-evidence-stages234-20261101-r4')
        root = Path(__file__).resolve().parents[2]
        found = False
        for ticker in ('AAPL','MSFT'):
            path = root / 'artifacts/validation/financial-evidence-stages234-20261101-r4' / (ticker+'-run') / 'run-bundle.json'
            evidence = json.loads(path.read_text(encoding='utf8'))['evidence']
            for ref, entry in evidence.items():
                block = entry['block']
                p = project_evidence([block])[0]
                self.assertEqual(p['evidence_ref'], ref)
                self.assertEqual(p['source_text'], block['source_text'])
                if 'raw_html' in (block.get('table_context') or {}):
                    found = True
                    self.assertNotIn('raw_html', p['table_context'])
        self.assertTrue(found)

if __name__ == '__main__': unittest.main()

