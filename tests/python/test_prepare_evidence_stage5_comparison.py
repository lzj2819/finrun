import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('stage5', ROOT / 'scripts/prepare_evidence_stage5_comparison.py')
stage5 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(stage5)


class Stage5Tests(unittest.TestCase):
    def test_development_questions_only(self):
        questions = stage5.development_questions()
        self.assertEqual(len(questions), 20)
        self.assertEqual({q['cik'] for q in questions}, set(stage5.COMPANIES.values()))
        self.assertTrue(all('answer' not in q for q in questions))

    def test_verify_tamper_extra_and_unauthorized(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            root = Path(tmp)
            stage5.put(root, 'data.json', {'value': 1})
            data = (root / 'data.json').read_bytes()
            manifest = {'live_execution_allowed': False, 'strict_pair_ready': False, 'files': [{'path': 'data.json', 'bytes': len(data), 'sha256': stage5.digest(data)}]}
            def seal():
                for name in ('manifest.json', 'seal.json'):
                    if (root / name).exists():
                        (root / name).unlink()
                stage5.put(root, 'manifest.json', manifest)
                stage5.put(root, 'seal.json', {'manifest_sha256': stage5.digest((root / 'manifest.json').read_bytes())})
            seal()
            self.assertTrue(stage5.verify(root))
            (root / 'extra').write_text('x')
            with self.assertRaises(ValueError): stage5.verify(root)
            (root / 'extra').unlink()
            (root / 'data.json').write_text('changed')
            with self.assertRaises(ValueError): stage5.verify(root)
            (root / 'data.json').write_bytes(data)
            manifest['live_execution_allowed'] = True
            seal()
            with self.assertRaises(ValueError): stage5.verify(root)
            manifest['live_execution_allowed'] = False
            manifest['files'][0]['path'] = '../escape'
            seal()
            with self.assertRaises(ValueError): stage5.verify(root)

    def test_full_inventory_preserves_unattempted_without_answers(self):
        rows = stage5.question_inventory()
        self.assertEqual(len(rows), 50)
        self.assertEqual(sum(r['status'] == 'held_out_not_attempted' for r in rows), 20)
        self.assertEqual(sum(r['status'] == 'numeric_alignment_not_prepared' for r in rows), 10)
        self.assertTrue(all(set(r) == {'id', 'ticker', 'cik', 'split', 'status'} for r in rows))

    def test_complete_content_blocks_capacity_without_truncation_or_fake_tokens(self):
        block = {'source_text': 'a' * (512 * 1024 + 1), 'document_sha256': 's', 'block_id': 'b'}
        payload, capacity = stage5.candidate({'budget': stage5.BUDGET}, [block])
        self.assertEqual(payload['evidence'][0]['source_text'], block['source_text'])
        self.assertEqual(capacity['capacity'], 'blocked_byte_limit')
        self.assertEqual(capacity['canonical_candidate_bytes'], len(stage5.canonical(payload)))
        self.assertIsNone(capacity['tokens'])
        self.assertFalse(capacity['truncated'])

    def test_section_header_variants_and_table_context_retained(self):
        self.assertEqual(stage5.item_number('Item 7'), '7')
        self.assertEqual(stage5.item_number('ITEM 7. MANAGEMENT DISCUSSION'), '7')
        self.assertEqual(stage5.item_number('Item 7 A.'), '7a')
        block = {'document_sha256': 's', 'block_id': 'b', 'source_text': 'full text',
                 'table_context': {'raw_html': '<table>audit</table>', 'headers': ['2024', '2025'], 'units': ['USD']},
                 'unit_context': ['candidate'], 'period_context': ['unknown'], 'footnote_context': ['link']}
        projected = stage5.project(block)
        self.assertNotIn('raw_html', projected['table_context'])
        self.assertEqual(projected['table_context']['headers'], ['2024', '2025'])
        self.assertEqual(projected['unit_context'], ['candidate'])
        self.assertEqual(stage5.unique_blocks([block, block]), [block])

    def test_changed_index_and_input_rejected_and_output_exclusive(self):
        with self.assertRaisesRegex(ValueError, 'index hash mismatch'):
            stage5.checked_index(b'{}', '0' * 64)
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            root = Path(tmp)
            source = root / 'source.json'
            source.write_bytes(b'original')
            package = root / 'package'
            package.mkdir()
            manifest = {'live_execution_allowed': False, 'strict_pair_ready': False, 'files': [],
                        'input_hashes': {source.relative_to(ROOT).as_posix(): {'bytes': 8, 'sha256': stage5.digest(b'original')}}}
            stage5.put(package, 'manifest.json', manifest)
            stage5.put(package, 'seal.json', {'manifest_sha256': stage5.digest((package / 'manifest.json').read_bytes())})
            self.assertTrue(stage5.verify(package))
            source.write_bytes(b'tampered')
            with self.assertRaisesRegex(ValueError, 'input changed'):
                stage5.verify(package)
            with self.assertRaises(FileExistsError):
                stage5.put(package, 'manifest.json', manifest)


if __name__ == '__main__':
    unittest.main()
