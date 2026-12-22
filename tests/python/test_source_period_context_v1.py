from archive_support import require_archive
import hashlib
import json
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'python'))
from finrun_data.source_period_context_v1 import resolve

class SourcePeriodContextTests(unittest.TestCase):
    def test_real_contexts_and_source_identity(self):
        require_archive(ROOT / 'artifacts/validation/source-period-context-offline-20261103')
        diagnostics = json.loads((ROOT / 'artifacts/validation/source-period-context-offline-20261103/diagnostics.json').read_text(encoding='utf8'))
        self.assertEqual(len(diagnostics), 8)
        for company in ('MSFT', 'AAPL'):
            case = ROOT / f'artifacts/acceptance/evidence-current-mda-bc-corrected-20261103-r3/{company}-C_current_MDA/frozen-requests/2-original.json'
            request = json.loads(case.read_text(encoding='utf8'))
            index = (ROOT / f'artifacts/validation/financial-evidence-stages234-20261101-r3/{company}-run/assets/index-1.json').read_bytes()
            for saved in (x for x in diagnostics if x['company'] == company):
                actual = resolve(index, request['frozen']['index_hashes'], request['payload']['documents'], saved['target']['evidence_id'])
                self.assertEqual(actual, {k:v for k,v in saved.items() if k != 'company'})
                for witness in [actual['target'], *actual['context']]:
                    self.assertEqual(witness['source_text_sha256'], hashlib.sha256(witness['source_text'].encode()).hexdigest())
                with self.assertRaisesRegex(ValueError, 'UNTRUSTED_INDEX'):
                    resolve(index + b' ', request['frozen']['index_hashes'], request['payload']['documents'], saved['target']['evidence_id'])
        by_locator = {x['target']['dom_locator']: x for x in diagnostics if x['company'] == 'MSFT'}
        for locator in ('/html[1]/body[1]/div[114]/p[8]', '/html[1]/body[1]/div[114]/p[9]', '/html[1]/body[1]/div[123]/p[14]'):
            self.assertEqual(by_locator[locator]['period_candidates'], ['2024-06-30', '2025-06-30'])
            self.assertEqual(by_locator[locator]['kind'], 'section-comparison')
        self.assertEqual(by_locator['/html[1]/body[1]/div[129]/p[9]']['period_candidates'], ['2025-06-30'])
        self.assertEqual(by_locator['/html[1]/body[1]/div[129]/p[2]']['period_candidates'], [])
        self.assertEqual(by_locator['/html[1]/body[1]/div[129]/p[2]']['kind'], 'disclosure-only')
        for row in (x for x in diagnostics if x['company'] == 'AAPL'):
            self.assertEqual(row['period_candidates'], ['2024-09-28', '2025-09-27'])

if __name__ == '__main__': unittest.main()
