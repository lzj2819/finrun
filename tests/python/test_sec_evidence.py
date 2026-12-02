import hashlib
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "python"))
from finrun_data.sec_evidence import parse_html, resolve_locator


class SecEvidenceTests(unittest.TestCase):
    def parse(self, value):
        raw = value.encode("utf-8")
        return parse_html(raw, hashlib.sha256(raw).hexdigest())

    def test_locators_footnote_and_complex_table(self):
        source = '<html><body><h1>Item 7. Discussion</h1><p>Revenue increased.</p><table><tr><th>Millions 2024</th><th>2023</th></tr><tr><td colspan="2">123<sup>1</sup></td></tr></table><p class="footnote">1. Adjustment</p><script>ignore this</script><ix:hidden><p>hidden metadata</p></ix:hidden></body></html>'
        result = self.parse(source)
        self.assertEqual(result["alignment"], "unaligned")
        table = next(b for b in result["blocks"] if b["type"] == "table")
        self.assertEqual(table["parse_status"], "partial")
        self.assertEqual(table["table_context"]["headers"], ["Millions 2024", "2023"])
        self.assertEqual(table["table_context"]["years"], ["2023", "2024"])
        self.assertEqual(table["table_context"]["notes"], ["1"])
        self.assertEqual(table["table_context"]["footnote_association"], "unverified")
        self.assertEqual(source[table["source_start"]:table["source_end"]], table["table_context"]["raw_html"])
        resolved = resolve_locator(source.encode(), result["document_sha256"], table["dom_locator"])
        self.assertEqual(resolved["raw_html"], table["table_context"]["raw_html"])
        self.assertEqual(table["section_path"], ["Item 7. Discussion"])
        self.assertTrue(any(b["type"] == "footnote" for b in result["blocks"]))
        self.assertFalse(any("ignore this" in b["source_text"] for b in result["blocks"]))
        self.assertFalse(any("hidden metadata" in b["source_text"] for b in result["blocks"]))

    def test_hash_and_decoding_fail_closed(self):
        with self.assertRaisesRegex(ValueError, "DOCUMENT_HASH_MISMATCH"):
            parse_html(b"abc", "0" * 64)
        bad = b'<meta charset="made-up">text'
        with self.assertRaisesRegex(ValueError, "HTML_ENCODING_UNSUPPORTED"):
            parse_html(bad, hashlib.sha256(bad).hexdigest())

    def test_sec_div_heading_and_text(self):
        result = self.parse('<html><body><div>Item 7. Management Discussion</div><div>Plain text <b>here</b>.</div></body></html>')
        self.assertEqual([b["type"] for b in result["blocks"]], ["heading", "paragraph"])
        self.assertEqual(result["blocks"][1]["section_path"], ["Item 7. Management Discussion"])

    def test_blocks_match_draft_schema(self):
        try:
            import jsonschema
        except ImportError:
            self.skipTest("jsonschema unavailable")
        result = self.parse('<h1>Item 7</h1><p>Revenue increased.</p><table><tr><td>2024</td></tr></table>')
        path = Path(__file__).resolve().parents[2] / "contracts/schemas/evidence-research-evidence-block.draft.schema.json"
        schema = json.loads(path.read_text(encoding="utf-8"))
        for block in result["blocks"]:
            jsonschema.validate(block, schema)


if __name__ == "__main__":
    unittest.main()
