"""Read-ledger and coverage-reason projection without external requests."""
import unittest

from test_investigation_cashflow import anchored_fixture
from test_investigation_v1 import Port, run_once

from finrun_agent.investigation_v1.effects import candidate
from finrun_agent.investigation_v1.report_scope import coverage_reasons, read_scope_fields


class ReportScopeTests(unittest.TestCase):
    def test_only_successful_document_reads_and_published_citations_count(self):
        document = 'a' * 64
        other = 'b' * 64

        def event(operation, status, *blocks, source=document):
            return {'operation': operation, 'status': status, 'document_sha256': source, 'block_ids': list(blocks)}

        def evidence(block, page, source=document):
            return {'ref': f'{source}:{block}', 'document_sha256': source, 'page_number': page}

        ledger = {'log': [
            event('search_evidence', 'found', 'parsed-page'),
            event('read_context', 'read', 'page7', 'page4'),
            event('read_context', 'cache_hit', 'page4'),
            event('read_context', 'failed', 'page12'),
            event('read_context', 'read', 'page9', source=other),
        ]}
        rows = [evidence('page7', 7), evidence('page4', 4), evidence('page12', 12),
                evidence('page9', 9, source=other), evidence('parsed-page', 15)]
        claims = [{'evidence_refs': [f'{document}:page4', f'{document}:page12', f'{other}:page9']}]
        self.assertEqual(read_scope_fields(document, ledger, rows, claims), {
            'read_block_count': 2, 'read_pages': [4, 7], 'cited_pages': [4],
        })

    def test_html_has_actual_read_blocks_without_pdf_pages(self):
        document = 'a' * 64
        ledger = {'log': [{'operation': 'read_context', 'status': 'read',
                           'document_sha256': document, 'block_ids': ['Item 7:p1']}]}
        rows = [{'ref': f'{document}:Item 7:p1', 'document_sha256': document}]
        self.assertEqual(read_scope_fields(document, ledger, rows, [{'evidence_refs': [rows[0]['ref']]}]),
                         {'read_block_count': 1, 'read_pages': [], 'cited_pages': []})

    def test_report_exposes_distinct_unresolved_reasons(self):
        coverage = {'cashflow_change': True, 'profit_divergence': False}
        unresolved = {'claim_type': 'unresolved', 'answered_aspect': 'profit_divergence', 'claim_id': 'gap'}
        claim = {'claim_type': 'company_explanation', 'answered_aspect': 'profit_divergence', 'claim_id': 'claim'}
        rejected = [{'claim_id': 'claim', 'decision': 'reject'}]
        self.assertEqual(coverage_reasons(coverage, 1, [unresolved], [], []),
                         {'cashflow_change': 'supported', 'profit_divergence': 'insufficient_evidence'})
        self.assertEqual(coverage_reasons(coverage, 1, [claim], rejected, [])['profit_divergence'], 'claim_rejected')
        self.assertEqual(coverage_reasons(coverage, 1, [claim], [], [{'claim_id': 'claim'}])['profit_divergence'], 'claim_rejected')
        self.assertEqual(coverage_reasons(coverage, 0, [claim], rejected, [])['profit_divergence'], 'no_read_evidence')


class ReportScopeWorkflowTests(unittest.IsolatedAsyncioTestCase):
    async def test_bound_json_and_markdown_distinguish_reads_from_citations(self):
        for market in ('CN', 'US'):
            with self.subTest(market=market):
                value = anchored_fixture(market)
                port = Port(value)
                state = await run_once(port)
                report = port.report
                scope, = report['source_scope']
                self.assertGreater(scope['read_block_count'], 0)
                expected_pages = [7] if market == 'CN' else []
                self.assertEqual(scope['read_pages'], expected_pages)
                self.assertEqual(scope['cited_pages'], expected_pages)
                self.assertEqual(report['questions'][0]['coverage_reasons'],
                                 {'cashflow_change': 'supported', 'profit_divergence': 'insufficient_evidence'})
                rendered = candidate(value, {
                    'plan': state['documents']['planner'], 'claims': state['claims'], 'decisions': state['decisions'],
                    'retrieval': state['retrieval'], 'metadata': report['metadata'],
                    'revision_budget_exhausted': state['revision_budget_exhausted'],
                })
                self.assertEqual(rendered['report'], report)
                self.assertIn('实读 ', rendered['markdown'])
                self.assertIn('已读原文不足以支持该问题的解释', rendered['markdown'])
                self.assertEqual('结论引用第 7 页' in rendered['markdown'], market == 'CN')
