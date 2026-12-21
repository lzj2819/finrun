"""Operator registry preparation uses only the downloaded publication and filing."""
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))

from prepare_report_investigation_evidence import prepare

PERIOD = '2025-12-31'
SNAPSHOT = 'a' * 64


def formal_report(market, code, mode):
    evidence = {}
    for field, amount in [('net_profit', '21.135'), ('operating_cash_flow', '-4.25')]:
        ref = 'field:' + field
        evidence[ref] = {'evidence_id': ref, 'field': field, 'state': 'available', 'value_decimal': amount,
                         'source_ref': 'b' * 64, 'period_start': '2025-01-01', 'period_end': PERIOD,
                         'currency': {'CN': 'CNY', 'US': 'USD'}[market], 'unit': 'native_currency_unit',
                         'basis': 'year_to_date', 'scope': 'consolidated'}
    return {'schema_version': 'history-report.2.8', 'formal_report': True, 'status': 'published',
            'published_at': '2026-01-05T09:00:00Z', 'source_mode': mode, 'input_hash': SNAPSHOT,
            'reading': {'schema_version': 'research-reading.5.0', 'snapshot_hash': SNAPSHOT,
                        'latest_period_end': PERIOD},
            'metadata': {'workflow_version': 'finrun-research-agent.2.8', 'prompt_version': 'research-nodes.3.2'},
            'company': {'market': market, 'code': code, 'name': 'Synthetic Co',
                        'exchange': 'SH' if market == 'CN' else 'TEST', 'source_company_id': 'synthetic-co'},
            'rules': [{'rule_id': 'R-03', 'state': 'triggered', 'period_end': PERIOD, 'dependencies': list(evidence),
                       'domain': [{key: fact[key] for key in ('field', 'currency', 'unit', 'basis', 'scope')}
                                  for fact in evidence.values()]}],
            'field_evidence': evidence}


class PrepareReportEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.report = self.directory / 'parent.json'
        self.filing = self.directory / 'filing.html'
        self.raw = b'<html><body><h1>Item 7 Discussion</h1><p>Management explained the timing of cash payments.</p></body></html>'
        self.filing.write_bytes(self.raw)

    def arguments(self, report):
        self.report.write_text(json.dumps(report), encoding='utf-8')
        return SimpleNamespace(report=self.report, output_dir=self.directory, sec_html=self.filing,
                               pdf=None, official_url='https://www.sec.gov/Archives/edgar/data/example.htm',
                               filing_period=PERIOD, page_start=None, page_end=None, ocr=False)

    def test_sec_pack_names_snapshot_preserves_sample_and_never_overwrites(self):
        report = formal_report('US', 'SYNTH', 'sample')
        args = self.arguments(report)
        path, mode = prepare(args)
        self.assertEqual(path.name, f'US-SYNTH-{PERIOD}-{SNAPSHOT}.json')
        self.assertEqual(mode, 'sample')
        original = path.read_bytes()
        pack = json.loads(original)
        self.assertNotIn('report_anchor', pack)
        self.assertEqual(pack['provenance']['source_mode'], 'sample')
        manifest = pack['manifests'][0]
        self.assertEqual(manifest['document_sha256'], sha256(self.raw).hexdigest())
        self.assertEqual(manifest['source']['official_url'], args.official_url)
        self.assertTrue(manifest['sections'])
        self.assertEqual(pack['snapshot']['periods'][0]['metrics']['net_profit']['value_decimal'], '21.135')
        with self.assertRaises(FileExistsError):
            prepare(args)
        self.assertEqual(path.read_bytes(), original)

    def test_pdf_pack_preserves_online_source_scope_and_page(self):
        try:
            import pymupdf
        except ImportError:
            self.skipTest('PyMuPDF is not installed')
        args = self.arguments(formal_report('CN', '600001', 'online'))
        args.sec_html = None
        args.pdf = self.directory / 'filing.pdf'
        args.page_start, args.page_end = 1, 1
        args.official_url = 'https://static.cninfo.com.cn/finalpage/example.pdf'
        with pymupdf.open() as document:
            document.new_page().insert_text((60, 80), 'Management discussed operating cash flow changes.')
            document.save(args.pdf)
        path, mode = prepare(args)
        self.assertEqual(path.name, f'CN-600001-{PERIOD}-{SNAPSHOT}.json')
        self.assertEqual(mode, 'online')
        pack = json.loads(path.read_bytes())
        self.assertEqual(pack['manifests'][0]['retrieval_profile'], 'bilingual')
        self.assertEqual(pack['documents'][0]['blocks'][0]['page_number'], 1)
        self.assertEqual(pack['manifests'][0]['coverage']['page_end'], 1)

    def test_rejects_mismatched_filing_period_untriggered_rule_and_wrong_interval(self):
        args = self.arguments(formal_report('US', 'SYNTH', 'online'))
        args.filing_period = '2024-12-31'
        with self.assertRaisesRegex(ValueError, '报告期'):
            prepare(args)
        report = formal_report('US', 'SYNTH', 'online')
        report['rules'][0]['state'] = 'not_triggered'
        with self.assertRaisesRegex(ValueError, 'R-03'):
            prepare(self.arguments(report))
        report['rules'][0]['state'] = 'triggered'
        report['field_evidence']['field:operating_cash_flow']['period_start'] = '2025-02-01'
        with self.assertRaisesRegex(ValueError, '同期同口径'):
            prepare(self.arguments(report))
        self.assertEqual({path.name for path in self.directory.iterdir()}, {'parent.json', 'filing.html'})


if __name__ == '__main__':
    unittest.main()
