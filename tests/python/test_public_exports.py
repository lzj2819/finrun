"""Public checkouts must exercise export validation without local experiments."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from archive_support import require_archive

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))

import build_public_export_fixtures as exports
import build_research28_fixtures as reports


class PublicExportTests(unittest.TestCase):
    def test_python_regeneration_matches_go_vectors_byte_for_byte(self):
        self.assertEqual(exports.OUTPUT.read_bytes(), exports.fixture_bytes())
        vectors = json.loads(exports.OUTPUT.read_bytes())
        for market in ('CN', 'HK', 'US'):
            self.assertEqual(vectors['canary'][market]['document']['provenance']['source_mode'], 'sample')
            report = vectors['reader1'][market]['report']
            self.assertEqual(report['company']['market'], market)
            self.assertTrue(report['reading']['charts'])
            self.assertEqual(report['metadata']['model_mode'], 'mock')
        self.assertEqual(vectors['reader3']['report']['reading']['schema_version'], 'research-reading.3.0')

    def test_absent_archive_and_partial_archive_are_distinct(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict('os.environ', {}, clear=True):
            folder = Path(folder) / 'absent'
            with self.assertRaises(unittest.SkipTest):
                require_archive(folder)
            with patch.dict('os.environ', {'FINRUN_REQUIRE_ARCHIVES': '1'}):
                with self.assertRaises(FileNotFoundError):
                    require_archive(folder)
            with patch.object(reports, 'FROZEN', folder / 'frozen-inputs'):
                for market in ('CN', 'HK', 'US'):
                    self.assertEqual(reports.frozen_input(market)['company']['market'], market)
                with patch.dict('os.environ', {'FINRUN_B28_FROZEN_DIR': str(folder)}):
                    with self.assertRaises(FileNotFoundError):
                        reports.frozen_input('CN')
                folder.mkdir()
                with self.assertRaises(FileNotFoundError):
                    reports.frozen_input('CN')
