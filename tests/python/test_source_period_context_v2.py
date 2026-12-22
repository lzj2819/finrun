from archive_support import require_archive
import hashlib
import json
import pathlib
import sys
import unittest
ROOT=pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'python'))
from finrun_data.source_period_context_v2 import resolve

DOC='a'*64
DOCS=[{'fiscal_year':2025,'report_period':'2025-06-30','raw_sha256':DOC},{'fiscal_year':2024,'report_period':'2024-06-30','raw_sha256':'b'*64}]

def block(path,text,section='Item 7',parent=None):
    return {'document_sha256':DOC,'block_id':path,'dom_locator':path,'source_text':text,'chunk_sha256':hashlib.sha256(text.encode()).hexdigest(), 'parent_locator':parent if parent is not None else path.rsplit('/',1)[0], 'section_path':[section],'type':'paragraph'}

def check(blocks):
    raw=json.dumps({'blocks':blocks}).encode(); return resolve(raw,[hashlib.sha256(raw).hexdigest()],DOCS,DOC+':'+blocks[-1]['block_id'])

class ContextV2Tests(unittest.TestCase):
    def test_guarded_page_transition(self):
        root='/html[1]/body[1]'
        head=block(root+'/div[1]/p[1]','Fiscal Year 2025 Compared with Fiscal Year 2024')
        part=block(root+'/div[2]/p[1]','PART II')
        item=block(root+'/div[2]/p[2]','Item 7')
        target=block(root+'/div[3]/div[1]/div[1]','Revenue increased in the current period.')
        valid=check([head,part,item,target]);self.assertEqual(valid['period_candidates'],['2024-06-30','2025-06-30']);self.assertEqual(valid['relation'],'repeated_item7_page_header')
        for boundary in ('LIQUIDITY AND CAPITAL RESOURCES','Item 7A','Fiscal Year 2023 compared with Fiscal Year 2022'):
            with self.subTest(boundary=boundary):
                self.assertEqual(check([head,part,item,block(root+'/div[3]/p[1]',boundary),target])['period_candidates'],[])
        self.assertEqual(check([head,target])['period_candidates'],[])
        target['parent_locator']=None
        self.assertEqual(check([head,part,item,target])['period_candidates'],[])
    def test_tax_and_future(self):
        root='/html[1]/body[1]/div[1]'
        for text, periods in [('The effective tax rate for 2025 was lower than the federal rate.', ['2025-06-30']),('The effective tax rate for 2025 was lower compared to 2024.', ['2024-06-30','2025-06-30']),('We expect cash for the next 12 months to be sufficient.',[])]:
            result=check([block(root+'/p[1]',text)])
            self.assertEqual(result['period_candidates'],periods)
        self.assertEqual(check([block(root+'/p[1]','A tax law enacted in 2025 affects future policy.')])['period_candidates'],[])
    def test_real_seven_gaps(self):
        require_archive(ROOT / 'artifacts/validation/evidence-draft-v2-offline-20261103')
        source=ROOT/'artifacts/validation/evidence-draft-v2-offline-20261103/blocked-source-context.json'
        for row in json.loads(source.read_bytes()):
            company=row['case'].split('-')[0];case=ROOT/'artifacts/acceptance/evidence-current-mda-bc-corrected-20261103-r3'/row['case'];req=json.loads((case/'frozen-requests/2-original.json').read_bytes());raw=(ROOT/f'artifacts/validation/financial-evidence-stages234-20261101-r4/{company}-run/assets/index-1.json').read_bytes()
            result=resolve(raw,req['frozen']['index_hashes'],req['payload']['documents'],row['evidence_id'])
            self.assertEqual(len(result['period_candidates']),1 if row['alias']=='E0080' else 2)
            self.assertTrue(result['context'])

if __name__=='__main__': unittest.main()
