import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from compact_evidence_stage5 import pack, unpack

class CompactEvidenceTest(unittest.TestCase):
    def test_roundtrip_nested_semantics(self):
        evidence = [{'source_text': '正文', 'table_structure': {'rows': [[{'value': '合计', 'rowspan': 2, 'colspan': 1}, {'value': '12'}]], 'headers': ['期间'], 'footnote': None}, 'unit_context': {'status': 'unknown'}, 'dom_locator': '/html/table[1]'}, {'source_text': '正文', 'dom_locator': '/html/table[1]'}]
        self.assertEqual(unpack(pack(evidence)), evidence)
    def test_edge_values(self):
        value = {'~': {'0': [True, False, None, 0, '', {}, []]}, 'unicode': '单位：万元'}
        self.assertEqual(unpack(pack(value)), value)

if __name__ == '__main__': unittest.main()
