import sys, json, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
sys.path.insert(0, 'python')
from finrun_agent.evidence_bc_candidate_workflow_v2 import AcceptanceWorkflow
from finrun_agent.evidence_research_experimental import ResearchError

class BoundaryTests(unittest.TestCase):
    def make(self, root, arm='B', prepared=True):
        w=AcceptanceWorkflow.__new__(AcceptanceWorkflow)
        w.manifest={'run_id':'X-'+arm+'_current_MDA','documents':[{'report_period':'2025','raw_sha256':'sha'}], 'comparability':{}}
        w.state={'b_prepared':prepared,'ledger':{'sends':0,'active_seconds':0},'reply_ready':None,'claims':[]}
        block={'document_sha256':'sha','block':{'block_id':'b'}}
        w.retrieval=SimpleNamespace(allowed={('sha','b')},inner=SimpleNamespace(read_ids={('sha','b')}),catalog=lambda:{'E':block})
        w.full_catalog=None; w.frozen={'document_periods':{}}; w.facts={'f1':{}}; w.calculations={'c1':{}}
        w.store=SimpleNamespace(directory=Path(root));w.scope=SimpleNamespace(reserve=lambda *a: self.fail('reserve called'))
        w.counter_obj=None;w.projector=lambda x:(x,{})
        return w
    def test_missing_corpus_before_send(self):
        with tempfile.TemporaryDirectory(dir='artifacts') as d:
            w=self.make(d,prepared=False)
            with self.assertRaisesRegex(ResearchError,'COMPLETE_MDA_NOT_PREPARED'):w.call_model('planner',{})
    def test_redundant_analyst_recovery(self):
        with tempfile.TemporaryDirectory(dir='artifacts') as d:
            w=self.make(d);w.state['reply_ready']={'role':'analyst','reply':{'action':'request_evidence','operations':[{}]}}
            with patch('finrun_agent.evidence_bc_candidate_workflow_v2.numeric_claim_templates', return_value=[]):
                with self.assertRaisesRegex(ResearchError,'COMPLETE_MDA_REDUNDANT_REQUEST'):w.call_model('analyst',{})
            with self.assertRaisesRegex(ResearchError,'COMPLETE_MDA_REDUNDANT_REQUEST'):w.execute([{}])
    def test_c_operations_remain_allowed(self):
        with tempfile.TemporaryDirectory(dir='artifacts') as d:
            w=self.make(d,arm='C')
            with patch('finrun_agent.evidence_workflow_v4.EvidenceWorkflow.execute', return_value='executed') as execute:
                self.assertEqual(w.execute([{'operation':'search'}]),'executed')
                execute.assert_called_once()
    def test_capacity_before_reservation_archived(self):
        with tempfile.TemporaryDirectory(dir='artifacts') as d:
            w=self.make(d)
            with patch('finrun_agent.evidence_bc_candidate_workflow_v2.capture',return_value=(b'wire',{'offline_tokens':23900,'safety_headroom_tokens':128,'capacity_passed_locally':False})):
                with self.assertRaisesRegex(ResearchError,'EXACT_WIRE_OR_TOKEN_CAPACITY_EXCEEDED'):w.call_model('reviewer',{})
            files=list((Path(d)/'capacity-failures').glob('*.json'));self.assertEqual(len(files),1)
            saved=json.loads(files[0].read_text(encoding='utf8'));self.assertFalse(saved['transmitted']);self.assertEqual(saved['measurement']['offline_tokens'],23900)
            self.assertEqual((files[0].parent/saved['wire_file']).read_bytes(),b'wire')
            self.assertEqual(w.state['ledger']['sends'],0)
if __name__=='__main__':unittest.main()

