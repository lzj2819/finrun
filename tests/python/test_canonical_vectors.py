"""Tri-language canonicalization vectors: Python side of the pinned contract.

The reading tree hashes must agree across Python, Go and the browser. These
vectors pin current behavior (not JCS); floats never enter the tree — the
Python-side assertion below is the explicit counterpart of Go's integer
whitelist.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'python'))

ROOT = Path(__file__).resolve().parents[2]
VECTORS = ROOT / 'contracts/fixtures/canonical-vectors.json'


def canonical(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False)


def no_floats(value, path='$'):
    if isinstance(value, float):
        raise AssertionError(f'float at {path}: reading trees allow strings and integers only')
    if isinstance(value, dict):
        for key, item in value.items():
            no_floats(item, path + '.' + str(key))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            no_floats(item, f'{path}[{index}]')


class CanonicalVectorTests(unittest.TestCase):
    def test_python_matches_pinned_vectors(self):
        data = json.loads(VECTORS.read_text(encoding='utf-8'))
        for case in data['cases']:
            with self.subTest(case=case['name']):
                self.assertEqual(canonical(case['value']).encode('utf-8').hex(),
                                 case['canonical_utf8_hex'])

    def test_floats_are_rejected_before_hashing(self):
        for value in (1.0, {'a': [2.5]}, {'a': {'b': float(3)}}):
            with self.assertRaises(AssertionError):
                no_floats(value)
        no_floats({'a': 1, 'b': 'x', 'c': [1, 2], 'd': None, 'e': True})


if __name__ == '__main__':
    unittest.main()
