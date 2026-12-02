import unittest
from types import SimpleNamespace
from finrun_agent.evidence_terminology_checks_v1 import margin_label_flags
from finrun_agent.evidence_bc_candidate_workflow_v2 import AcceptanceWorkflow
from finrun_agent.evidence_research_experimental import ResearchError


class MarginLabelTests(unittest.TestCase):
    def setUp(self):
        self.catalog = {
            'amount': {'block': {'source_text': 'Products gross margin increased primarily due to favorable costs.'}},
            'percent': {'block': {'source_text': 'Products gross margin percentage decreased due to mix.'}},
            'table': {'block': {'source_text': 'Gross margin: Products $ 112,887 Services 82,314'}},
            'mixed': {'block': {'source_text': 'Gross margin increased; gross margin percentage decreased.'}},
        }

    def claim(self, text, refs):
        return [{'claim_id': 'c', 'text_zh': text, 'evidence_refs': refs}]

    def test_actual_failure_pattern_requires_review_and_explicit_correction_clears_it(self):
        bad = self.claim('公司披露产品毛利率上升，毛利率百分比下降。', ['amount', 'percent'])
        self.assertEqual(margin_label_flags(bad, self.catalog), [
            {'claim_id': 'c', 'code': 'MARGIN_AMOUNT_LABEL_AMBIGUOUS'}])
        good = self.claim('公司披露产品毛利额上升，毛利率下降。', ['amount', 'percent'])
        self.assertEqual(margin_label_flags(good, self.catalog), [])
        narrower = self.claim('公司披露产品毛利率下降。', ['percent'])
        self.assertEqual(margin_label_flags(narrower, self.catalog), [])

    def test_amount_table_is_flagged_but_unknown_or_mixed_sources_are_not_guessed(self):
        self.assertTrue(margin_label_flags(self.claim('产品毛利率增长。', ['table']), self.catalog))
        self.assertEqual(margin_label_flags(self.claim('产品毛利率下降。', ['mixed']), self.catalog), [])
        self.assertEqual(margin_label_flags(self.claim('产品毛利率下降。', ['missing']), self.catalog), [])

    def test_reviewer_pass_is_rejected_until_wording_or_citation_is_fixed(self):
        workflow = AcceptanceWorkflow.__new__(AcceptanceWorkflow)
        workflow.state = {'claims': [{**self.claim('产品毛利率上升，毛利率百分比下降。', ['amount', 'percent'])[0],
                                     'type': 'company_explanation'}]}
        workflow.frozen = {'model_version': 'test-only'}
        workflow.retrieval = SimpleNamespace(catalog=lambda: self.catalog)
        review = {'decision': 'pass', 'omissions': [], 'reviews': [{
            'claim_id': 'c', 'support': 'supported', 'contradiction': False,
            'causal_strength': 'appropriate', 'notes': 'synthetic protocol check'}]}
        with self.assertRaisesRegex(ResearchError, 'REVIEW_MARGIN_LABEL_UNRESOLVED'):
            workflow.validate_review(review)
        review['decision'] = 'revise'
        self.assertEqual(workflow.validate_review(review)['decision'], 'revise')
        workflow.state['claims'][0]['text_zh'] = '产品毛利额上升，毛利率下降。'
        review['decision'] = 'pass'
        self.assertEqual(workflow.validate_review(review)['decision'], 'pass')


if __name__ == '__main__':
    unittest.main()
