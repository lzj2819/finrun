"""Frozen announcement/HK-independent A-share evidence preparation."""
from datetime import date, datetime
from hashlib import sha256
import base64
import json
from pathlib import Path
from types import SimpleNamespace
import sys
import tempfile
import unittest
from unittest.mock import patch

import httpx

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
sys.path.insert(0, str(ROOT / 'python'))

from finrun_data.cninfo_filing import FilingPreparationError, fetch_pdf, filing_json, frozen_filing
from finrun_data.selection import SHANGHAI, select_latest_announcement
from finrun_data.sources import ANNOUNCEMENT_URL, CATEGORIES
from finrun_agent.investigation import InvestigationError
from finrun_agent.investigation_v1.cashflow import source_scope
from finrun_agent.investigation_v1.effects import projection
from finrun_agent.investigation_v1.report_scope import compact_pages
from prepare_cninfo_investigation_queue import FINGERPRINT, REQUEST_SCHEMA, STATUS_SCHEMA, process_job, published_job_report
from test_prepare_report_investigation_evidence import PERIOD, SNAPSHOT, formal_report

AS_OF = date.fromisoformat('2026-04-30')
HISTORY = 'b' * 64
IDENTITY = {'market': 'CN', 'code': '600001', 'company': '示例公司', 'exchange': 'SH', 'source_company_id': '1000000001'}
ATTACHMENT = 'finalpage/2026-04-27/1200560001.PDF'
OFFICIAL_URL = 'https://static.cninfo.com.cn/' + ATTACHMENT


def captured_disclosure(*, title='示例公司2025年年度报告', attachment=ATTACHMENT):
    row = {'secCode': IDENTITY['code'], 'orgId': IDENTITY['source_company_id'],
           'announcementTitle': title, 'announcementId': '1200560001', 'adjunctUrl': attachment,
           'announcementTime': int(datetime(2026, 4, 27, tzinfo=SHANGHAI).timestamp() * 1000)}
    records = []
    for index, category in enumerate(CATEGORIES):
        items = [row] if category == 'category_ndbg_szsh' else []
        raw = filing_json({'totalAnnouncement': len(items), 'announcements': items, 'hasMore': False})
        form = {'pageNum': '1', 'pageSize': '30', 'column': 'szse', 'tabName': 'fulltext', 'plate': '',
                'stock': '600001,1000000001', 'searchkey': '', 'secid': '', 'category': category, 'trade': '',
                'seDate': '2025-01-01~2026-04-30', 'sortName': '', 'sortType': '', 'isHLtitle': 'true'}
        records.append({'id': f'raw.{index + 1:03d}', 'kind': 'periodic_announcements', 'provider': 'cninfo',
                        'request': {'method': 'POST', 'url': ANNOUNCEMENT_URL, 'params': {}, 'form': form},
                        'sha256': sha256(raw).hexdigest(), 'bytes': len(raw), 'http_status': 200,
                        'body_base64': base64.b64encode(raw).decode()})
    announcement = select_latest_announcement([row], IDENTITY['code'], IDENTITY['source_company_id'], AS_OF,
                                              pagination_complete=True)
    announcement.update(pagination_complete=True, query_start='2025-01-01', query_end='2026-04-30',
                        queried_categories=list(CATEGORIES), source_response_ids=[row['id'] for row in records])
    company = {**{key: value for key, value in IDENTITY.items() if key != 'company'}, 'name': IDENTITY['company']}
    return {'metadata': {'eligibility': {'state': 'nonfinancial'}}, 'history': {'input_hash': HISTORY, 'raw_responses': records,
                        'dataset': {'company': company, 'source_mode': 'online', 'display_periods': [PERIOD]},
                        'normalization_context': {'announcement': announcement, 'as_of': AS_OF.isoformat(),
                                                  'company': {'org_id': IDENTITY['source_company_id']}}}}


def pdf_bytes(test, *, code='600001', company='示例公司', title='2025年年度报告', label='证券'):
    try:
        import pymupdf
    except ImportError:
        test.skipTest('PyMuPDF is not installed')
    with pymupdf.open() as document:
        page = document.new_page()
        for index, text in enumerate((label + '代码：' + code, label + '简称：' + company, title,
                                      '经营活动现金流变化主要因为公司加强收款。')):
            page.insert_text((60, 65 + index * 24), text, fontname='china-s', fontsize=13)
        return document.tobytes()


class CNInfoFilingPreparationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.cache = self.directory / 'cache'
        self.registry = self.directory / 'registry'
        self.cache.mkdir()
        self.registry.mkdir()
        # Source replay tests construct the relevant envelope contract. Full
        # financial replay is exercised separately from the existing fixtures.
        validation = patch('finrun_data.cninfo_filing.validate_analysis', side_effect=lambda value: value)
        validation.start()
        self.addCleanup(validation.stop)

    async def resolve(self, captured, *, report_period=PERIOD, history=HISTORY):
        raw = filing_json(captured)
        return await frozen_filing(raw, sha256(raw).hexdigest(), IDENTITY, report_period, history)

    def request(self, captured, *, keep_formal=True):
        report = formal_report('CN', IDENTITY['code'], 'online')
        report.update(history_input_hash=HISTORY, company={'name': IDENTITY['company'], **{
            key: value for key, value in IDENTITY.items() if key != 'company'}})
        published_at = report['published_at']
        if not keep_formal:
            report.update(status='validated_candidate', formal_report=False, published_at=None)
        report_raw, analysis_raw = filing_json(report), filing_json(captured)
        parent_report = sha256(report_raw).hexdigest()
        key = SNAPSHOT + '-' + parent_report
        request = self.directory / (key + '.request.json')
        job = dict(zip(FINGERPRINT, (SNAPSHOT, parent_report, sha256(analysis_raw).hexdigest())))
        for kind, raw in (('report', report_raw), ('analysis', analysis_raw),
                          ('request', filing_json({'schema_version': REQUEST_SCHEMA, 'published_at': published_at, **job}))):
            (self.directory / (key + '.' + kind + '.json')).write_bytes(raw)
        return request, key

    async def test_replays_frozen_official_version_and_rejects_substitution(self):
        captured = captured_disclosure()
        filing = await self.resolve(captured)
        self.assertEqual((filing.announcement_id, filing.official_url), ('1200560001', OFFICIAL_URL))
        with self.assertRaisesRegex(FilingPreparationError, 'filing_metadata_incompatible'):
            await self.resolve(captured, history='0' * 64)
        with self.assertRaisesRegex(FilingPreparationError, 'filing_period_mismatch'):
            await self.resolve(captured, report_period='2026-03-31')
        captured['history']['normalization_context']['announcement']['document_url'] = OFFICIAL_URL.replace('1200560001', '1200560002')
        with self.assertRaisesRegex(FilingPreparationError, 'filing_metadata_incompatible'):
            await self.resolve(captured)
        with self.assertRaisesRegex(FilingPreparationError, 'filing_revision_unconfirmed'):
            await self.resolve(captured_disclosure(title='示例公司2025年年度报告（修订版）'))
        with self.assertRaisesRegex(FilingPreparationError, 'filing_url_incompatible'):
            await self.resolve(captured_disclosure(attachment='finalpage/2026-23-40/1200560001.PDF'))

    async def test_requires_issuer_and_period_in_actual_pdf_bytes(self):
        from finrun_data.cninfo_filing import verify_pdf
        filing = await self.resolve(captured_disclosure())
        self.assertEqual(verify_pdf(pdf_bytes(self), filing), 1)
        self.assertEqual(verify_pdf(pdf_bytes(self, label='公司'), filing), 1)
        for value, reason in ((pdf_bytes(self, code='600002'), 'filing_issuer_mismatch'),
                              (pdf_bytes(self, company='其他公司', label='公司'), 'filing_issuer_mismatch'),
                              (pdf_bytes(self, title='2026年第一季度报告'), 'filing_period_mismatch'),
                              (pdf_bytes(self, title='2025年年度报告（更正）'), 'filing_revision_unconfirmed')):
            with self.subTest(reason=reason), self.assertRaisesRegex(FilingPreparationError, reason):
                verify_pdf(value, filing)

    async def test_redirect_is_not_followed_and_unofficial_host_is_not_sent(self):
        seen = []

        def redirect(request):
            seen.append(str(request.url))
            return httpx.Response(302, headers={'Location': 'https://other.example/new.pdf'})

        async with httpx.AsyncClient(transport=httpx.MockTransport(redirect), follow_redirects=True) as client:
            with self.assertRaisesRegex(FilingPreparationError, 'filing_download_unavailable'):
                await fetch_pdf(OFFICIAL_URL, client)
            with self.assertRaisesRegex(FilingPreparationError, 'filing_url_incompatible'):
                await fetch_pdf(OFFICIAL_URL.replace('cninfo.com.cn', 'cninfo.com.cn.other.example'), client)
        self.assertEqual(seen, [OFFICIAL_URL])

    async def test_queue_hashes_exact_bytes_and_never_retries_terminal_mismatch(self):
        request, key = self.request(captured_disclosure())
        (self.directory / (key + '.analysis.json')).write_text('{}', encoding='utf-8')
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: self.fail('unexpected HTTP request'))) as client:
            status = await process_job(request, self.cache, self.registry, client=client)
            self.assertIsNone(await process_job(request, self.cache, self.registry, client=client))
        self.assertEqual((status['status'], status['reason'], status['network_requests']),
                         ('unavailable', 'filing_request_incompatible', 0))
        self.assertEqual(status, json.loads((self.directory / (key + '.status.json')).read_text()))
        self.assertEqual(list(self.registry.iterdir()), [])

    async def test_downloaded_wrong_period_is_not_cached_or_published(self):
        request, _ = self.request(captured_disclosure())
        raw = pdf_bytes(self, title='2026年第一季度报告')
        seen = []

        def response(request):
            seen.append(str(request.url))
            return httpx.Response(200, headers={'Content-Type': 'application/pdf'}, content=raw)

        async with httpx.AsyncClient(transport=httpx.MockTransport(response)) as client:
            failed = await process_job(request, self.cache, self.registry, client=client)
            self.assertIsNone(await process_job(request, self.cache, self.registry, client=client))
        self.assertEqual(seen, [OFFICIAL_URL])
        self.assertEqual((failed['status'], failed['reason'], failed['network_requests']),
                         ('unavailable', 'filing_period_mismatch', 1))
        self.assertEqual(list(self.cache.iterdir()), [])
        self.assertEqual(list(self.registry.iterdir()), [])

    async def test_materializes_authorized_publication_without_touching_raw_bytes(self):
        request, key = self.request(captured_disclosure(), keep_formal=False)
        descriptor = json.loads(request.read_bytes())
        original = (self.directory / (key + '.report.json')).read_bytes()
        materialized = published_job_report(original, descriptor)
        self.assertEqual((materialized['status'], materialized['formal_report'], materialized['published_at']),
                         ('published', True, descriptor['published_at']))
        self.assertEqual(json.loads(original)['status'], 'validated_candidate')
        with self.assertRaisesRegex(FilingPreparationError, 'filing_request_incompatible'):
            published_job_report(original + b' ', descriptor)
        with self.assertRaisesRegex(FilingPreparationError, 'filing_parent_incompatible'):
            published_job_report(original, {**descriptor, 'published_at': '2026-01-02'})

    async def test_queue_writes_ready_only_after_pdf_and_pack_are_frozen(self):
        captured = captured_disclosure()
        request, key = self.request(captured, keep_formal=False)
        raw = pdf_bytes(self)
        seen = []

        def response(request):
            seen.append(str(request.url))
            return httpx.Response(200, headers={'Content-Type': 'application/pdf'}, content=raw)

        async with httpx.AsyncClient(transport=httpx.MockTransport(response)) as client:
            status = await process_job(request, self.cache, self.registry, client=client)
            self.assertIsNone(await process_job(request, self.cache, self.registry, client=client))
            another, _ = self.request(captured, keep_formal=True)
            cached = await process_job(another, self.cache, self.registry, client=client)
        self.assertEqual(seen, [OFFICIAL_URL])
        self.assertEqual((status['schema_version'], status['status'], status['network_requests']), (STATUS_SCHEMA, 'ready', 1))
        self.assertEqual((cached['status'], cached['network_requests']), ('ready', 0))
        self.assertEqual(status['document_sha256'], sha256(raw).hexdigest())
        self.assertEqual(json.loads((self.directory / (key + '.status.json')).read_bytes()), status)
        output = next(self.registry.iterdir())
        manifest = json.loads(output.read_bytes())['manifests'][0]
        self.assertEqual(output.name, f"CN-600001-{PERIOD}-{SNAPSHOT}.json")
        self.assertEqual(manifest['source']['announcement_id'], '1200560001')
        self.assertEqual(manifest['source']['official_url'], OFFICIAL_URL)
        self.assertNotIn('prepared_pages', manifest['coverage'])

    async def test_long_filing_prepares_discontinuous_pages_with_native_bridge(self):
        try:
            import pymupdf
        except ImportError:
            self.skipTest('PyMuPDF is not installed')
        with pymupdf.open(stream=pdf_bytes(self, label='公司'), filetype='pdf') as document:
            for _ in range(159):
                document.new_page()
            for page, text in ((50, '请参阅现金流量表补充资料等附注'),
                               (63, '合并利润表'), (67, '合并现金流量表'),
                               (100, '19、现金流量表补充资料'),
                               (147, '1．将净利润调节为经营活动现金流量')):
                document[page - 1].insert_text((60, 70), text, fontname='china-s', fontsize=13)
            raw = document.tobytes()
        request, _ = self.request(captured_disclosure())
        async with httpx.AsyncClient(transport=httpx.MockTransport(
                lambda _: httpx.Response(200, headers={'Content-Type': 'application/pdf'}, content=raw))) as client:
            state = await process_job(request, self.cache, self.registry, client=client)
        self.assertEqual(state['status'], 'ready', state)
        result = json.loads(next(self.registry.iterdir()).read_bytes())
        prepared = result['manifests'][0]['coverage']['prepared_pages']
        expected = [*range(1, 29), 62, 63, 64, 66, 67, 68, 99, 100, 101, 146, 147, 148]
        self.assertEqual(prepared, expected)
        document = result['documents'][0]
        self.assertEqual(document['coverage']['prepared_pages'], expected)
        self.assertIn(147, {row['page_number'] for row in document['blocks']})
        self.assertNotIn(50, prepared)
        scope, = source_scope(SimpleNamespace(document_sha256=document['document_sha256']), result['manifests'],
                             {'log': []}, [], [])
        self.assertEqual(scope['prepared_pages'], expected)
        self.assertEqual(compact_pages(expected), '1–28、62–64、66–68、99–101、146–148')
        document['blocks'][0]['page_number'] = 50
        with self.assertRaisesRegex(InvestigationError, 'INVESTIGATION_PREPARED_PAGE_SCOPE'):
            projection(result)


if __name__ == '__main__':
    unittest.main()
