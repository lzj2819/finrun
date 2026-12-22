"""Offline checks for dependency preparation. No index or Docker access."""
from hashlib import sha256
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
import prepare_history_wheels as wheels


class HistoryWheelTests(unittest.TestCase):
    def test_all_three_locks_parse_and_include_required_components(self):
        for group, package in [('s2-wheels', 'fastapi'), ('s4-agent-wheels', 'langgraph'),
                               ('history-linux-wheels', 'jsonpath')]:
            pinned = wheels.requirements(wheels.LOCKS[group])
            self.assertIn(package, {key.split('==')[0] for key in pinned})

    def test_recognizes_either_build_and_rejects_duplicate_or_changed_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            lock = directory / 'deps.lock'
            expected = [b'old build', b'reproducible build']
            lock.write_text('pkg==1' + ''.join(' --hash=sha256:' + sha256(b).hexdigest()
                                              for b in expected), encoding='utf-8')
            self.assertIn('pkg==1', wheels.missing_wheels(directory, lock))
            for data in expected:
                (directory / 'pkg.whl').write_bytes(data)
                self.assertFalse(wheels.missing_wheels(directory, lock))
            (directory / 'other.whl').write_bytes(expected[0])
            with self.assertRaises(ValueError):
                wheels.missing_wheels(directory, lock)
            (directory / 'other.whl').write_bytes(b'untrusted')
            with self.assertRaises(ValueError):
                wheels.missing_wheels(directory, lock)

    def test_complete_cache_needs_no_download_or_build(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'group').mkdir()
            (root / 'group/pkg.whl').write_bytes(b'cached')
            lock = root / 'deps.lock'
            lock.write_text('pkg==1 --hash=sha256:' + sha256(b'cached').hexdigest(), encoding='utf-8')
            with patch.object(wheels, 'CACHE', root), patch.dict(wheels.LOCKS, {'group': lock}), \
                    patch.object(wheels, 'download') as download, patch.object(wheels, 'build_jsonpath') as build:
                wheels.prepare(['group'], [])
                download.assert_not_called()
                build.assert_not_called()
