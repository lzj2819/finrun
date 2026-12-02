"""Storage capacity and immutable-version behavior, independent of sources."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'python'))
from finrun_data.errors import DataError
from finrun_data.history_cache import HistoryService
from finrun_data.quota import DirectoryQuota


class HistoryQuotaTests(unittest.TestCase):
    def test_full_cache_keeps_existing_versions_and_counts_pending(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            service = HistoryService(root)
            service.quota = DirectoryQuota(root, 16)
            service._save(root / 'key', 'one.json', {'x': 1})
            (root / '.pending-crash').write_bytes(b'123456789')
            with self.assertRaises(DataError) as caught:
                service._save(root / 'key', 'two.json', {'x': 2})
            self.assertEqual(caught.exception.code, 'HISTORY_CACHE_FULL')
            self.assertEqual(json.loads((root / 'key/one.json').read_bytes()), {'x': 1})
            self.assertFalse((root / 'key/two.json').exists())
            self.assertTrue((root / '.pending-crash').exists())

    def test_existing_version_cannot_be_replaced(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            service = HistoryService(root)
            service._save(root / 'key', 'same.json', {'x': 1})
            with self.assertRaises(FileExistsError):
                service._save(root / 'key', 'same.json', {'x': 2})
            self.assertEqual(json.loads((root / 'key/same.json').read_bytes()), {'x': 1})

    def test_independent_instances_cannot_oversubscribe(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            def attempt(number):
                service = HistoryService(root)
                service.quota = DirectoryQuota(root, 14)
                try:
                    service._save(root / 'key', str(number) + '.json', {'x': number})
                    return True
                except DataError as exc:
                    self.assertEqual(exc.code, 'HISTORY_CACHE_FULL')
                    return False
            with ThreadPoolExecutor(max_workers=4) as pool:
                results = list(pool.map(attempt, range(8)))
            self.assertEqual(sum(results), 2)
            quota = DirectoryQuota(root, 14)
            with quota.locked():
                self.assertEqual(quota.usage(), 14)


if __name__ == '__main__':
    unittest.main()
