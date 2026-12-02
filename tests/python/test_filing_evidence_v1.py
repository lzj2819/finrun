"""中英文原文块与检索适配；使用合成文本，不调用模型或外部来源。"""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'python'))

from finrun_agent.evidence_research_experimental import digest
from finrun_agent.investigation import EvidencePack, PlanItem
from finrun_data.filing_evidence_v1 import (BILINGUAL_COUNTER_QUERY, BILINGUAL_INDEX_VERSION,
                                           BILINGUAL_PARSER_VERSION, SECTION_LOCATOR,
                                           bilingual_tokens, document_from_pages)
from finrun_data.sec_retrieval_v4 import RetrievalSession


def synthetic_document():
    pages = [
        {'page': 8, 'text': '公司表示，收入增长主要来自产品结构优化。\n但是，市场竞争仍然存在。', 'extraction': 'ocr'},
        {'page': 9, 'text': 'Revenue increased as enterprise demand improved.\nHowever, customer concentration remains a risk.', 'extraction': 'native'},
    ]
    return document_from_pages(
        pages, 'a' * 64, 'Synthetic Co', '2025-12-31',
        {'official_url': 'https://example.invalid/synthetic.pdf', 'provenance': 'sample'},
        {'page_start': 8, 'page_end': 9, 'extraction_method': 'mixed_test',
         'scope': 'selected pages only; not complete filing coverage'})


class BilingualEvidenceTests(unittest.TestCase):
    def test_tokenizer_supports_chinese_bigrams_and_english(self):
        self.assertIn('收入', bilingual_tokens('收入增长'))
        self.assertIn('增长', bilingual_tokens('收入增长'))
        self.assertIn('revenue', bilingual_tokens('Revenue increased'))

    def test_chinese_search_counter_evidence_and_restore(self):
        document, _ = synthetic_document()
        session = RetrievalSession([document], [digest(document)], {'a' * 64: '2025-12-31'},
                                   index_version=BILINGUAL_INDEX_VERSION,
                                   parser_versions={BILINGUAL_PARSER_VERSION}, tokenizer=bilingual_tokens)
        rows = session.search_evidence('收入 增长', document['document_sha256'], SECTION_LOCATOR)
        self.assertTrue(rows)
        session.read_context(rows[0]['document_sha256'], rows[0]['block_id'])
        counter = session.search_evidence(BILINGUAL_COUNTER_QUERY, document['document_sha256'], SECTION_LOCATOR)
        self.assertIn('/page[8]/block[1]', {row['block_id'] for row in counter})
        saved = session.snapshot()
        restored = RetrievalSession([document], [digest(document)], {'a' * 64: '2025-12-31'},
                                    index_version=BILINGUAL_INDEX_VERSION,
                                    parser_versions={BILINGUAL_PARSER_VERSION}, tokenizer=bilingual_tokens,
                                    saved=saved, minimum_counts=saved['counts'])
        self.assertEqual(restored.binding, session.binding)

    def test_evidence_pack_uses_bilingual_profile(self):
        document, manifest = synthetic_document()
        snapshot = {'company': {'name': 'Synthetic Co'}, 'periods': []}
        pack = EvidencePack(snapshot, [document], [manifest])
        request = PlanItem(question_id='q_growth', text='收入变化原因是什么？', metric_refs=['2025-12-31:revenue_ttm'],
                           document_sha256=document['document_sha256'], section=SECTION_LOCATOR,
                           query='收入 增长', stop_condition='answer_or_followup')
        result = pack.collect(request)
        self.assertTrue(result['read_refs'])
        self.assertIn('风险', result['counter_query'])
        self.assertEqual(pack.coverage()['index_version'], BILINGUAL_INDEX_VERSION)

    def test_short_lines_are_merged_into_semantic_blocks(self):
        document, manifest = synthetic_document()
        page_blocks = [block for block in document['blocks'] if block['page_number'] == 8]
        self.assertEqual(len(page_blocks), 1)
        self.assertIn('收入增长', page_blocks[0]['source_text'])
        self.assertIn('但是', page_blocks[0]['source_text'])
        self.assertEqual(manifest['coverage']['accepted_blocks'], len(document['blocks']))

    def test_low_confidence_ocr_is_excluded_and_counted(self):
        pages = [
            {'page': 1, 'extraction': 'ocr', 'text': '', 'segments': [
                {'text': '营业收入变动原因说明。' * 100, 'confidence': 95.0}]},
            {'page': 2, 'extraction': 'ocr', 'text': '', 'segments': [
                {'text': '无法确认的碎片', 'confidence': 10.0, 'low_confidence_words': ['碎片']}]},
        ]
        document, manifest = document_from_pages(pages, 'b' * 64, 'Synthetic Co', '2025-12-31', {}, {})
        self.assertTrue(all(block['page_number'] == 1 for block in document['blocks']))
        self.assertEqual(manifest['coverage']['excluded_low_confidence_blocks'], 1)

    def test_layout_bbox_is_preserved_when_segments_merge(self):
        pages = [{'page': 1, 'extraction': 'native', 'text': '', 'segments': [
            {'text': '第一段', 'bbox': [0, 0, 50, 10]}, {'text': '第二段', 'bbox': [10, 5, 100, 20]}]}]
        document, _ = document_from_pages(pages, 'c' * 64, 'Synthetic Co', '2025-12-31', {}, {})
        self.assertEqual(document['blocks'][0]['layout_bbox'], [0, 0, 100, 20])

    def test_bilingual_document_is_rejected_by_legacy_default(self):
        document, _ = synthetic_document()
        with self.assertRaisesRegex(ValueError, 'INDEX_VERSION_OR_HASH_MISMATCH'):
            RetrievalSession([document], [digest(document)], {'a' * 64: '2025-12-31'})


if __name__ == '__main__':
    unittest.main()
