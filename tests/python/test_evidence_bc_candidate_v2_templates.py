from archive_support import require_archive
import copy, json, re, sys, unittest
from pathlib import Path
sys.path.insert(0, 'python')
from finrun_agent.evidence_bc_candidate_workflow_v2 import numeric_claim_templates, validate_numeric_templates
from finrun_agent.evidence_reading_experimental import display_number
from finrun_agent.evidence_research_experimental import ResearchError, validate_claims, baseline_questions

class NumericTemplatesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base = Path(__file__).resolve().parents[2] / 'artifacts/acceptance/evidence-current-mda-bc-continuation-20261103-r1-mock'
        require_archive(base)
        path = base / 'MSFT-B_current_MDA/manifest.json'
        cls.m=json.loads(path.read_text(encoding='utf8'));cls.facts=cls.m['facts'];cls.calcs=cls.m['calculations']
        cls.templates=numeric_claim_templates(cls.facts,cls.calcs,cls.m['frozen']['document_periods'])
    def test_templates_validate_and_render_actual_numbers(self):
        claims=copy.deepcopy(self.templates);validate_numeric_templates({'action':'submit','claims':claims},self.templates)
        questions=baseline_questions(self.facts,self.m['frozen']['document_periods'])
        validate_claims(claims,self.facts,self.calcs,{},questions,set(self.m['frozen']['document_periods'].values()))
        for claim in claims:
            rendered=re.sub(r'\{\{(fact|calculation):([^}]+)\}\}',lambda m:display_number((self.facts if m[1]=='fact' else self.calcs)[m[2]],m[1]=='calculation'),claim['text_zh'])
            self.assertNotIn('{{',rendered)
            for ref in claim['fact_refs']:self.assertIn(display_number(self.facts[ref]),rendered)
            self.assertIn(display_number(self.calcs[claim['calculation_refs'][0]],True),rendered)
    def test_tampering_rejected(self):
        for key,value in [('text_zh','收入为123'),('fact_refs',['wrong']),('periods',['2020-01-01'])]:
            claims=copy.deepcopy(self.templates);claims[0][key]=value
            with self.subTest(key=key),self.assertRaisesRegex(ResearchError,'BASE_NUMERIC_TEMPLATE_MISMATCH'):
                validate_numeric_templates({'action':'submit','claims':claims},self.templates)
    def test_supplementary_questions_and_c_request(self):
        claims=copy.deepcopy(self.templates);claims[0]['question_refs'].append('extra')
        validate_numeric_templates({'action':'submit','claims':claims},self.templates)
        validate_numeric_templates({'action':'request_evidence','operations':[{'operation':'search'}]},self.templates)

    def test_annotation_cannot_smuggle_unbound_numbers(self):
        claims = copy.deepcopy(self.templates)
        claims[0]['limitations'] = ['该变化发生于2025年']
        with self.assertRaisesRegex(ResearchError, 'UNBOUND_ANNOTATION_NUMBER'):
            validate_numeric_templates({'action': 'submit', 'claims': claims}, self.templates)

    def test_additional_numeric_claim_cannot_expand_the_three_metric_scope(self):
        claims = copy.deepcopy(self.templates)
        extra = copy.deepcopy(claims[0])
        extra['claim_id'] = 'additional_numeric'
        claims.append(extra)
        with self.assertRaisesRegex(ResearchError, 'UNEXPECTED_NUMERIC_CLAIM'):
            validate_numeric_templates({'action': 'submit', 'claims': claims}, self.templates)
if __name__=='__main__':unittest.main()
