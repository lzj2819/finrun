import hashlib
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "python"))
from finrun_data.sec_fact_alignment import align_filing


def data(extra="", displayed="123", fmt="ixt:num-dot-decimal"):
    raw = f'''<html><body><xbrli:context id="c"><xbrli:entity><xbrli:identifier scheme="http://www.sec.gov/CIK">0000000001</xbrli:identifier>{extra}</xbrli:entity><xbrli:period><xbrli:startdate>2023-01-01</xbrli:startdate><xbrli:enddate>2023-12-31</xbrli:enddate></xbrli:period></xbrli:context><xbrli:unit id="usd"><xbrli:measure>iso4217:USD</xbrli:measure></xbrli:unit><ix:nonFraction name="us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax" contextRef="c" unitRef="usd" format="{fmt}" scale="6" id="v">{displayed}</ix:nonFraction></body></html>'''.encode()
    row = {"start": "2023-01-01", "end": "2023-12-31", "val": 123000000, "accn": "0000000001-24-000001", "form": "10-K", "filed": "2024-02-01", "fp": "FY", "fy": 2024}
    facts = json.dumps({"cik": 1, "facts": {"us-gaap": {"RevenueFromContractWithCustomerExcludingAssessedTax": {"units": {"USD": [row]}}}}}).encode()
    manifest = {"cik": "0000000001", "form": "10-K", "accession": row["accn"], "filed_at": row["filed"],
                "report_period": "2024-12-31", "raw_sha256": hashlib.sha256(raw).hexdigest()}
    return manifest, raw, facts


class AlignmentTests(unittest.TestCase):
    def test_exact_period_not_row_fiscal_year_and_unknown_profit(self):
        m, raw, facts = data()
        out = align_filing(m, raw, facts, hashlib.sha256(facts).hexdigest())
        revenue = next(r for r in out["results"] if r["field"] == "revenue")
        self.assertEqual(revenue["status"], "aligned")
        self.assertEqual(revenue["period_end"], "2023-12-31")
        self.assertEqual(revenue["source_row"]["fy"], 2024)
        self.assertEqual(next(r for r in out["results"] if r["field"] == "net_profit")["status"], "unknown")

    def test_dimension_format_value_and_hash_fail_closed(self):
        for kwargs in ({"extra": "<xbrli:segment><xbrldi:explicitMember>dim</xbrldi:explicitMember></xbrli:segment>"},
                       {"fmt": "ixt:unsupported"}, {"displayed": "124"}):
            m, raw, facts = data(**kwargs)
            r = align_filing(m, raw, facts, hashlib.sha256(facts).hexdigest())["results"][0]
            self.assertEqual(r["status"], "unaligned")
        m, raw, facts = data()
        with self.assertRaisesRegex(ValueError, "SOURCE_HASH_MISMATCH"):
            align_filing(m, raw + b"x", facts, hashlib.sha256(facts).hexdigest())

    def test_wrong_accession_filing_date_or_entity_is_not_aligned(self):
        m, raw, facts = data()
        for change in (lambda r: r.update(accn="wrong"), lambda r: r.update(filed="2024-02-02")):
            payload = json.loads(facts)
            row = payload["facts"]["us-gaap"]["RevenueFromContractWithCustomerExcludingAssessedTax"]["units"]["USD"][0]
            change(row)
            encoded = json.dumps(payload).encode()
            result = align_filing(m, raw, encoded, hashlib.sha256(encoded).hexdigest())
            self.assertEqual(result["results"][0]["status"], "unknown")
        payload = json.loads(facts); payload["cik"] = 2; encoded = json.dumps(payload).encode()
        with self.assertRaisesRegex(ValueError, "CIK_MISMATCH"):
            align_filing(m, raw, encoded, hashlib.sha256(encoded).hexdigest())

    def test_duplicate_inline_conflicting_value_is_unaligned(self):
        m, raw, facts = data()
        fragment = b'<ix:nonFraction name="us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax" contextRef="c" unitRef="usd" format="ixt:num-dot-decimal" scale="6" id="other">124</ix:nonFraction>'
        raw = raw.replace(b'</body>', fragment + b'</body>')
        m["raw_sha256"] = hashlib.sha256(raw).hexdigest()
        revenue = align_filing(m, raw, facts, hashlib.sha256(facts).hexdigest())["results"][0]
        self.assertEqual((revenue["status"], revenue["reason"]), ("unaligned", "inline_value_conflict"))

    def test_unsupported_duplicate_cannot_be_ignored(self):
        m, raw, facts = data()
        fragment = b'<ix:nonFraction name="us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax" contextRef="c" unitRef="usd" format="ixt:unsupported" scale="6" id="other">123</ix:nonFraction>'
        raw = raw.replace(b'</body>', fragment + b'</body>')
        m["raw_sha256"] = hashlib.sha256(raw).hexdigest()
        revenue = align_filing(m, raw, facts, hashlib.sha256(facts).hexdigest())["results"][0]
        self.assertEqual((revenue["status"], revenue["reason"]), ("unaligned", "unsupported_inline_candidate"))

    def test_duration_over_380_days_is_unknown(self):
        m, raw, facts = data()
        payload = json.loads(facts)
        payload["facts"]["us-gaap"]["RevenueFromContractWithCustomerExcludingAssessedTax"]["units"]["USD"][0]["start"] = "2022-12-01"
        facts = json.dumps(payload).encode()
        revenue = align_filing(m, raw, facts, hashlib.sha256(facts).hexdigest())["results"][0]
        self.assertEqual(revenue["status"], "unknown")


if __name__ == "__main__": unittest.main()
