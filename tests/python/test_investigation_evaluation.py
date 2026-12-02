"""M5 离线评测工具：自动结构不等于人工语义支持，Mock不得发布。"""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'python'), str(ROOT / 'tests/python')]

from finrun_agent.investigation_evaluation import (EvaluationError, evaluate_artifact,
                                                   finalize_scorecard)
from finrun_agent.research_validation import document_hash
from test_investigation import run


def artifact(mode='normal', case_id=None):
    result = run(mode)
    return evaluate_artifact(result['report'], result['replay'], case_id or mode)


def combine(rows):
    automatic = {'schema_version': 'investigation-automatic.1',
                 'cases': [row[0] for row in rows]}
    worksheet = {'schema_version': 'investigation-annotation.1',
                 'cases': [row[1] for row in rows]}
    automatic['content_hash'] = document_hash(automatic)
    worksheet['content_hash'] = document_hash(worksheet)
    return automatic, worksheet


class InvestigationEvaluationTests(unittest.TestCase):
    def test_normal_artifact_exports_real_evidence_for_annotation(self):
        automatic, worksheet = artifact()
        self.assertTrue(automatic['valid'])
        self.assertEqual(len(worksheet['claims']), 1)
        self.assertEqual(worksheet['claims'][0]['model_decision'], 'accept')
        self.assertIn('Management attributed', worksheet['claims'][0]['evidence'][0]['source_text'])
        self.assertEqual(len(automatic['annotation_targets']), 2)

    def test_followup_without_new_reads_is_not_incremental_evidence(self):
        automatic, worksheet = artifact('search_more')
        self.assertTrue(automatic['valid'])
        self.assertEqual(automatic['model_calls'], 4)
        self.assertEqual(automatic['followups'][0]['structural_result'], 'no_new_read_evidence')
        self.assertFalse(automatic['followups'][0]['new_read_refs'])
        self.assertIsNone(worksheet['followups'][0]['contribution'])

    def test_rejected_and_revised_drafts_remain_annotation_targets(self):
        rejected = artifact('reject')[1]
        revised = artifact('revise')[1]
        self.assertEqual(rejected['claims'][0]['model_decision'], 'reject')
        self.assertEqual([row['model_decision'] for row in revised['claims']], ['revise', 'accept'])

    def test_report_tampering_and_budget_tampering_fail_automatic_checks(self):
        result = run()
        report = deepcopy(result['report'])
        report['claims'][0]['statement'] += '篡改'
        automatic, _ = evaluate_artifact(report, result['replay'], 'tampered')
        self.assertFalse(automatic['checks']['content_hash_valid'])
        self.assertFalse(automatic['checks']['report_replay_equal'])
        self.assertFalse(automatic['valid'])
        report = deepcopy(result['report'])
        report['tool_ledger']['counts']['tools'] = 33
        automatic, _ = evaluate_artifact(report, result['replay'], 'budget-tampered')
        self.assertFalse(automatic['checks']['budget_valid'])

    def test_blank_annotations_are_incomplete_and_hold(self):
        automatic, worksheet = combine([artifact('normal'), artifact('search_more')])
        result = finalize_scorecard(automatic, worksheet)
        self.assertEqual(result['release_decision'], 'hold')
        self.assertFalse(result['annotation_summary']['annotation_complete'])
        self.assertIn('HUMAN_ANNOTATION_INCOMPLETE', result['release_reasons'])
        self.assertIn('LIVE_EVALUATION_NOT_RUN', result['release_reasons'])
        self.assertFalse(result['production_dispatch'])

    def test_unsupported_accepted_claim_is_false_pass(self):
        automatic, worksheet = combine([artifact()])
        claim = worksheet['cases'][0]['claims'][0]
        claim.update(should_flag=True, evidence_support='unsupported', effective_new_finding=False)
        worksheet['cases'][0]['questions'][0]['effective_new_question'] = True
        result = finalize_scorecard(automatic, worksheet)
        score = result['annotation_summary']
        self.assertTrue(score['annotation_complete'])
        self.assertEqual(score['unsupported_accepted'], 1)
        self.assertEqual(score['false_passes'], 1)
        self.assertEqual(score['false_pass_rate'], 1)
        self.assertIn('UNSUPPORTED_ACCEPTED_CLAIM', result['release_reasons'])

    def test_no_positive_targets_has_no_false_pass_proof(self):
        automatic, worksheet = combine([artifact()])
        claim = worksheet['cases'][0]['claims'][0]
        claim.update(should_flag=False, evidence_support='supported', effective_new_finding=True)
        worksheet['cases'][0]['questions'][0]['effective_new_question'] = True
        result = finalize_scorecard(automatic, worksheet)
        self.assertIsNone(result['annotation_summary']['false_pass_rate'])
        self.assertEqual(result['release_decision'], 'hold')
        self.assertIn('SYNTHETIC_OR_NONLIVE_INPUT', result['release_reasons'])

    def test_invalid_or_fabricated_annotation_targets_are_rejected(self):
        automatic, worksheet = combine([artifact()])
        worksheet['cases'][0]['claims'][0]['evidence_support'] = 'invented'
        with self.assertRaises(EvaluationError) as caught:
            finalize_scorecard(automatic, worksheet)
        self.assertEqual(caught.exception.code, 'ANNOTATION_SUPPORT_INVALID')
        automatic, worksheet = combine([artifact()])
        fake = deepcopy(worksheet['cases'][0]['questions'][0])
        fake['target_id'] = 'fabricated'
        worksheet['cases'][0]['questions'].append(fake)
        with self.assertRaises(EvaluationError) as caught:
            finalize_scorecard(automatic, worksheet)
        self.assertEqual(caught.exception.code, 'ANNOTATION_TARGET_SET_MISMATCH')

    def test_completed_user_task_is_recorded_without_opening_other_gates(self):
        automatic, worksheet = combine([artifact('search_more')])
        user_task = {'status': 'completed', 'completed_tasks': 2, 'total_errors': 0, 'rows': []}
        result = finalize_scorecard(automatic, worksheet, 'completed', user_task)
        self.assertEqual(result['user_task_status'], 'completed')
        self.assertEqual(result['user_task']['completed_tasks'], 2)
        self.assertNotIn('USER_TASK_EVALUATION_NOT_RUN', result['release_reasons'])
        self.assertIn('NO_VALIDATED_FOLLOWUP_CONTRIBUTION', result['release_reasons'])
        schema = json.loads((ROOT / 'contracts/schemas/investigation-evaluation.schema.json').read_text(encoding='utf-8'))
        import jsonschema
        jsonschema.validate(result, schema)

    def test_completed_comparison_and_no_followup_does_not_create_fake_gate(self):
        automatic, worksheet = combine([artifact()])
        claim = worksheet['cases'][0]['claims'][0]
        claim.update(should_flag=False, evidence_support='supported', effective_new_finding=True)
        worksheet['cases'][0]['questions'][0]['effective_new_question'] = True
        result = finalize_scorecard(automatic, worksheet, 'completed', {'status': 'completed'}, 'completed')
        self.assertNotIn('NO_VALIDATED_FOLLOWUP_CONTRIBUTION', result['release_reasons'])
        self.assertNotIn('COMPARISON_NOT_RUN', result['release_reasons'])
        self.assertEqual(result['release_decision'], 'hold')

    def test_scorecard_schema_and_hash(self):
        import jsonschema
        automatic, worksheet = combine([artifact('normal'), artifact('reject'), artifact('unresolved')])
        result = finalize_scorecard(automatic, worksheet)
        schema = json.loads((ROOT / 'contracts/schemas/investigation-evaluation.schema.json').read_text(encoding='utf-8'))
        jsonschema.validate(result, schema)
        unsigned = {key: value for key, value in result.items() if key != 'content_hash'}
        self.assertEqual(result['content_hash'], document_hash(unsigned))


if __name__ == '__main__':
    unittest.main()
