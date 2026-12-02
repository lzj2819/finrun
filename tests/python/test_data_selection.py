"""Financial period and revision semantics, independent of transport."""
import datetime as dt
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "python"))
from finrun_data.errors import DataError
from finrun_data.selection import normalize_code, period_from_title, select_latest_announcement


def announcement(title, identity="100", disclosed="2026-08-15", code="600519"):
    stamp = dt.datetime.fromisoformat(disclosed).replace(tzinfo=dt.timezone(dt.timedelta(hours=8)))
    return {"secCode": code, "orgId": "gssh0600519", "announcementId": identity,
            "announcementTitle": title, "announcementTime": int(stamp.timestamp()*1000),
            "adjunctUrl": f"finalpage/{disclosed}/{identity}.PDF"}


class SelectionTests(unittest.TestCase):
    def select(self, rows, complete=True):
        return select_latest_announcement(rows, "600519", "gssh0600519", dt.date(2026, 10, 15), pagination_complete=complete)

    def test_code_keeps_zero_and_rejects_conflicting_exchange(self):
        for value in ("000858", "SZ000858", "000858.SZ"):
            self.assertEqual(normalize_code(value)[0], "000858")
        for value in (858, "SH000858.SZ", "600519;rm", "600519.BJ"):
            with self.assertRaises(DataError): normalize_code(value)

    def test_four_period_types_and_filtered_nonreports(self):
        for title, expected in (("2026年第一季度报告", "2026-03-31"), ("2026年半年度报告", "2026-06-30"),
                                ("2026年第三季度报告", "2026-09-30"), ("2025年年度报告", "2025-12-31")):
            self.assertEqual(period_from_title(title)["end"], expected)
        for title in ("2026年半年度报告摘要", "2026年半年度报告（英文版）", "2026年半年度业绩快报", "2026年业绩预告"):
            self.assertIsNone(period_from_title(title))

    def test_late_old_revision_does_not_replace_new_period(self):
        selected = self.select([announcement("2026年半年度报告"), announcement("2025年半年度报告（更新后）", "101", "2026-10-10")])
        self.assertEqual(selected["period"]["end"], "2026-06-30")
        self.assertFalse(selected["is_revision"])

    def test_unbound_financial_corrections_stop_but_charter_changes_do_not(self):
        for title in ("关于前期会计差错更正及追溯调整的公告", "关于财务报表更正的公告", "关于更正部分财务信息的公告"):
            selected = self.select([announcement("2026年半年度报告"), announcement(title, "101", "2026-09-01")])
            self.assertTrue(selected["is_revision"])
            self.assertEqual(selected["revision_scope"], "report_period_unconfirmed")
            self.assertIn("101", selected["revision_announcement_ids"])
        selected = self.select([announcement("2026年半年度报告"), announcement("关于修订公司章程的公告", "101", "2026-09-01")])
        self.assertFalse(selected["is_revision"])

    def test_historical_unbound_revision_before_period_end_keeps_provenance(self):
        # Actual 000858 dates/IDs: April correction precedes the June period
        # end; the H1 full filing was disclosed in August. No code exception.
        full = announcement("2026年半年度报告", "1225531252", "2026-08-29", code="000858")
        old = announcement("关于前期会计差错更正的公告", "1225273122", "2026-04-30", code="000858")
        old["announcementTime"] = 1777544427000
        for row in (full, old): row["orgId"] = "gssz0000858"
        selected = select_latest_announcement([full, old], "000858", "gssz0000858", dt.date(2026, 10, 15), pagination_complete=True)
        self.assertFalse(selected["is_revision"])
        self.assertEqual(selected["latest_status"], "source_confirmed_latest")
        self.assertEqual(selected["historical_unbound_revision_ids"], ["1225273122"])
        self.assertEqual(selected["announcement_id"], "1225531252")

    def test_unbound_revision_on_period_end_still_blocks(self):
        selected = self.select([announcement("2026年半年度报告"),
                                announcement("关于前期会计差错更正的公告", "101", "2026-06-30")])
        self.assertTrue(selected["is_revision"])
        self.assertIn("101", selected["revision_announcement_ids"])

    def test_same_period_correction_not_proven_synchronized(self):
        rows = [announcement("2026年半年度报告"), announcement("关于2026年半年度报告及摘要的更正公告", "101", "2026-09-01")]
        selected = self.select(rows)
        self.assertTrue(selected["is_revision"])
        self.assertEqual(selected["announcement_id"], "100")
        self.assertEqual(selected["latest_status"], "revision_data_unconfirmed")

    def test_new_report_type_wins_summary_english_do_not(self):
        result = self.select([announcement("2026年半年度报告"), announcement("2026年第三季度报告", "102", "2026-10-14"),
                              announcement("2026年第三季度报告摘要", "103", "2026-10-15")])
        self.assertEqual(result["period"]["type"], "Q3")
        self.assertEqual(result["announcement_id"], "102")

    def test_report_related_audit_and_board_opinions_are_not_full_reports(self):
        result = self.select([announcement("2026年半年度报告"),
                              announcement("关于2026年第三季度报告的董事会意见", "102", "2026-10-14"),
                              announcement("2026年第三季度报告内部控制评价报告", "103", "2026-10-15")])
        self.assertEqual(result["period"]["type"], "H1")

    def test_fulltext_suffix_supported_and_unknown_new_format_blocks_fallback(self):
        result = self.select([announcement("2026年半年度报告"), announcement("2026年第三季度报告全文", "102", "2026-10-14")])
        self.assertEqual(result["period"]["type"], "Q3")
        with self.assertRaises(DataError) as caught:
            self.select([announcement("2026年半年度报告"), announcement("2026年第三季度报告新格式完整版", "102", "2026-10-14")])
        self.assertEqual(caught.exception.code, "ANNOUNCEMENT_FETCH_FAILED")

    def test_identity_pagination_and_date_fail_closed(self):
        for rows, complete in (([announcement("2026年半年度报告", code="000858")], True),
                               ([announcement("2026年半年度报告")], False),
                               ([announcement("2026年第三季度报告", disclosed="2026-08-15")], True)):
            with self.assertRaises(DataError): self.select(rows, complete)

    def test_future_disclosure_excluded(self):
        result = self.select([announcement("2026年半年度报告"), announcement("2026年第三季度报告", "102", "2026-10-20")])
        self.assertEqual(result["period"]["type"], "H1")


if __name__ == "__main__": unittest.main()
