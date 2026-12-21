"""Verify that offline comparison distinguishes results, citations and sends."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))

import compare_cashflow_investigation as comparison

FILING = 'b' * 64
SNAPSHOT = 'a' * 64
URL = 'https://static.cninfo.com.cn/finalpage/2026-10-31/1225650391.PDF'
PERIOD = '2026-09-30'
BLOCK = '/page[4]/block[1]'
REF = FILING + ':' + BLOCK
TEXT = '常态化推进收款攻坚。'
SAMPLE = {'case': 'test', 'period_start': '2026-01-01', 'period_end': PERIOD, 'currency': 'CNY',
          'net_profit_yuan': '3000', 'operating_cash_flow_yuan': '-4000', 'external_model_attempt_limit': 5,
          'filing': {'sha256': FILING, 'url': URL},
          'pre_model_labels': {'sha256': 'c' * 64, 'answer': 'partially_answered',
                               'cashflow_change': True, 'profit_divergence': False}}
PACK = {'identity': {'code': '601668', 'market': 'CN'},
        'documents': [{'blocks': [{'block_id': BLOCK, 'page_number': 4, 'source_text': TEXT}]}]}
SEAL = {'snapshot_sha256': SNAPSHOT}


def published_report(*, mode='mock', source_text=TEXT, read=True):
    facts = {field: {'value_decimal': value, 'currency': 'CNY', 'period_start': '2026-01-01',
                     'period_end': PERIOD, 'unit': 'native_currency_unit', 'state': 'available'}
             for field, value in [('net_profit', '3000'), ('operating_cash_flow', '-4000')]}
    body = {'schema_version': 'investigation-report.2', 'status': 'succeeded', 'model_mode': mode,
            'metadata': {'model_mode': mode, 'run_id': 'test'}, 'identity': PACK['identity'], 'model_calls': 3,
            'provenance': {'source_mode': 'online'},
            'report_anchor': {'question_id': 'cashflow_r03', 'report_period': PERIOD, 'parent_snapshot_hash': SNAPSHOT},
            'cashflow_facts': facts, 'source_scope': [{'document_sha256': FILING, 'official_url': URL, 'report_period': PERIOD}],
            'tool_ledger': {'read_ids': [[FILING, BLOCK]] if read else [],
                            'log': [{'operation': 'read_context', 'status': 'read',
                                     'document_sha256': FILING, 'block_ids': [BLOCK]}] if read else []},
            'claims': [{'claim_id': 'claim_test', 'answered_aspect': 'cashflow_change', 'evidence_refs': [REF],
                        'claim_type': 'company_explanation', 'statement': TEXT}],
            'evidence_index': {REF: {'source_text': source_text, 'page_number': 4, 'locator': BLOCK,
                                     'report_period': PERIOD, 'official_url': URL}},
            'questions': [{'question_id': 'cashflow_r03', 'status': 'partially_answered',
                           'coverage': {'cashflow_change': True, 'profit_divergence': False}}]}
    body['content_hash'] = sha256(comparison.canonical(body)).hexdigest()
    return dict(body, formal_report=True, status='published', investigation_status='succeeded')


class CashflowPilotComparisonTests(unittest.TestCase):
    def test_verifies_matched_citations_and_labels_but_not_semantics(self):
        verdict = comparison.verify_report(published_report(), 'mock', SAMPLE, PACK, SEAL)
        self.assertEqual(verdict['cited_refs'], [REF])
        self.assertEqual(verdict['read_pages'], [4])
        self.assertEqual(verdict['matches_expected_aspect'], {'cashflow_change': True, 'profit_divergence': True})
        self.assertTrue(verdict['conservative_refusal'])
        self.assertIsNone(verdict['claim_semantics_human_review'])
        self.assertEqual(verdict['model_operations_in_report'], 3)

    def test_never_accepts_wrong_mode_unread_or_incompatible_citation(self):
        for report, mode, reason in ((published_report(), 'live', 'model mode mismatch'),
                                     (published_report(read=False), 'mock', 'unread'),
                                     (published_report(source_text='伪造原文'), 'mock', 'quotation does not match')):
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                comparison.verify_report(report, mode, SAMPLE, PACK, SEAL)

    def test_published_unresolved_uses_exact_go_archive_bytes(self):
        body = published_report(mode='live')
        for key in ('formal_report', 'investigation_status', 'content_hash'):
            body.pop(key)
        body.update(status='unresolved', input_hash='snapshot', claims=[], evidence_index={})
        body['questions'][0].update(status='unresolved', coverage={'cashflow_change': False, 'profit_divergence': False})
        body['report_anchor']['parent_run_id'] = 'parent'
        body['provenance']['source_registry'] = [{'url': 'https://example.test/?company=1&report=2'}]
        body['content_hash'] = sha256(comparison.canonical(body)).hexdigest()
        canonical = comparison.canonical(body)
        stored = canonical.replace(b'&', b'\\u0026')
        self.assertNotEqual(sha256(stored).hexdigest(), sha256(canonical).hexdigest())
        with BytesIO() as container:
            with ZipFile(container, 'w') as archive:
                archive.writestr('report.json', stored)
                archive.writestr('report.md', 'test report')
            archived = comparison.archive_report(container.getvalue())
        status = {'status': 'succeeded', 'snapshot_ref': 'snapshot', 'model_sends_reserved': 3,
                  'report_ref': sha256(stored).hexdigest(), 'parent_run_id': 'parent', 'run_id': 'test', 'source_mode': 'online'}
        report = dict(body, status='published', formal_report=True, investigation_status='unresolved')
        verified = comparison.verify_report(report, 'live', SAMPLE, PACK, SEAL, status, archived)
        self.assertEqual(verified['analysis_status'], 'unresolved')
        self.assertEqual(verified['report_hash_basis'], 'archived_report_bytes')
        self.assertTrue(verified['conservative_refusal'])
        self.assertFalse(verified['matches_expected_aspect']['cashflow_change'])
        with self.assertRaisesRegex(ValueError, 'archived report does not match'):
            comparison.verify_report(report, 'live', SAMPLE, PACK, SEAL, status, archived.replace(b'report=2', b'report=3'))
        with self.assertRaisesRegex(ValueError, 'not bound to the recorded run status'):
            comparison.verify_report(report, 'live', SAMPLE, PACK, SEAL, status, canonical)

    def test_failed_live_run_keeps_accounting_and_null_outcomes(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            status = {'status': 'failed', 'terminal_error': 'REVISION_NO_CHANGE', 'model_sends_reserved': 4}
            (path / 'cashflow-live-status.json').write_text(json.dumps(status), encoding='utf-8')
            (path / 'cashflow-live-dispatch.json').write_text('{"provider_https_attempts":4}', encoding='utf-8')
            baseline = {'read_refs': [REF], 'gold_support_read_refs': [REF], 'answer': None}
            with (patch.object(comparison, 'sample_context', return_value=(SAMPLE, PACK, SEAL)),
                  patch.object(comparison, 'fixed_retrieval', return_value=baseline)):
                result = comparison.compare(path)
        live = result['runs']['live']
        self.assertEqual(live['model_sends_reserved'], 4)
        self.assertEqual(live['external_model_https_attempts'], 4)
        self.assertIsNone(live['published_report'])
        self.assertIsNone(live['gold_support_cited_refs'])
        self.assertIsNone(result['human_efficiency'])
        self.assertIsNone(result['model_superiority'])


if __name__ == '__main__':
    unittest.main()
