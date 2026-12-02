"""Raw decimal precision, required fields and source scope checks."""
import copy
import hashlib
from decimal import Decimal
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "python"))
from finrun_data.errors import DataError
from finrun_data.normalization import decimal_value, effective_hash, normalize_financials
from finrun_data.sources import parse_source_json
from finrun_tools.metrics import calculate


def normalized_inputs():
    company = {"code": "600519", "exchange": "SH", "name": "受控测试公司"}
    announcement = {"announcement_id": "100", "period": {"start": "2026-01-01", "end": "2026-06-30", "type": "H1"}, "is_revision": False}
    statements = {}
    maps = {"income_statement": {"OPERATE_INCOME": Decimal("9007199254740993.0100"), "PARENT_NETPROFIT": Decimal("80.10"), "NETPROFIT": Decimal("100.25")},
            "balance_sheet": {"TOTAL_ASSETS": Decimal("1000.00"), "TOTAL_LIABILITIES": Decimal("700.00")},
            "cash_flow": {"NETCASH_OPERATE": Decimal("-20.00")}}
    for statement, fields in maps.items():
        rows = []
        for year in (2026, 2025):
            rows.append({"SECURITY_CODE": "600519", "SECUCODE": "600519.SH", "REPORT_DATE": f"{year}-06-30 00:00:00",
                         "REPORT_TYPE": "中报", "CURRENCY": "CNY", "UPDATE_DATE": "2026-08-15 00:00:00", **fields})
        record = {"sha256": hashlib.sha256(statement.encode()).hexdigest(), "request": {"url": "https://emweb.securities.eastmoney.com/PC_HSF10/NewFinanceAnalysis/test"}}
        statements[statement] = rows, record
    return company, announcement, statements


class NormalizationTests(unittest.TestCase):
    def test_decimal_json_precision_never_crosses_float(self):
        obj = parse_source_json(b'{"amount":9007199254740993.0100}')
        self.assertEqual(decimal_value(obj["amount"]), ("9007199254740993.01", None))
        self.assertEqual(decimal_value(Decimal("1.0000000000000000000000000001"))[0], "1.0000000000000000000000000001")
        for value in (1, "1", "1.0", Decimal("1.00")):
            self.assertEqual(decimal_value(value), ("1", None))
        for value in (0, "0.00", "-0", Decimal("-0.000")):
            self.assertEqual(decimal_value(value), ("0", None))
        for value in (float("nan"), 1.1, True, "NaN", "Infinity"):
            with self.assertRaises(DataError): decimal_value(value)
        for raw in (b'{"x":NaN}', b'{"x":1,"x":2}'):
            with self.assertRaises(DataError): parse_source_json(raw)

    def test_normalized_amounts_unchanged_source_yuan_and_tool_compatible(self):
        result = normalize_financials(*normalized_inputs(), "online.controlled")
        self.assertEqual(result["snapshot"]["current"]["fields"]["revenue"]["value_decimal"], "9007199254740993.01")
        self.assertEqual(result["snapshot"]["current"]["amount_unit"], "yuan")
        self.assertEqual(len(result["evidence"]), 12)
        # The consumer accepts the snapshot unchanged; no new tool protocol.
        self.assertEqual(result["quality"], "complete")
        self.assertIsInstance(calculate(result["snapshot"]), dict)

    def test_effective_hash_ignores_snapshot_and_evidence_but_detects_value(self):
        result = normalize_financials(*normalized_inputs(), "online.a")
        snapshot = copy.deepcopy(result["snapshot"])
        snapshot["snapshot_id"] = "online.b"
        snapshot["current"]["fields"]["revenue"]["source_ref"] = "other.evidence"
        self.assertEqual(effective_hash(snapshot), result["effective_hash"])
        snapshot["current"]["fields"]["revenue"]["value_decimal"] = "2"
        self.assertNotEqual(effective_hash(snapshot), result["effective_hash"])

    def test_required_current_missing_stops_and_never_uses_previous(self):
        company, announcement, statements = normalized_inputs()
        statements["income_statement"][0][0]["OPERATE_INCOME"] = None
        with self.assertRaises(DataError) as caught:
            normalize_financials(company, announcement, statements, "online.a")
        self.assertEqual(caught.exception.code, "LATEST_DATA_PENDING")

    def test_noncore_and_comparison_missing_are_partial_and_unknown(self):
        company, announcement, statements = normalized_inputs()
        statements["cash_flow"] = [], statements["cash_flow"][1]
        statements["balance_sheet"][0].pop()
        result = normalize_financials(company, announcement, statements, "online.a")
        self.assertEqual(result["quality"], "partial")
        self.assertIsNone(result["snapshot"]["current"]["fields"]["operating_cash_flow"]["value_decimal"])
        self.assertIsNone(result["snapshot"]["previous"]["fields"]["total_assets"]["value_decimal"])

    def test_identity_currency_period_duplicates_and_unit_fail_closed(self):
        changes = ({"CURRENCY": "USD"}, {"SECUCODE": "600519.SZ"}, {"REPORT_TYPE": "一季报"},
                   {"AMOUNT_UNIT": "万元"}, {"CONSOLIDATION": "母公司"}, {"REPORT_DATE": "2025-12-31"})
        for change in changes:
            company, announcement, statements = normalized_inputs()
            statements["income_statement"][0][0].update(change)
            with self.assertRaises(DataError): normalize_financials(company, announcement, statements, "online.a")
        company, announcement, statements = normalized_inputs()
        statements["income_statement"][0].append(statements["income_statement"][0][0].copy())
        with self.assertRaises(DataError): normalize_financials(company, announcement, statements, "online.a")

    def test_revision_even_late_update_never_means_synced(self):
        company, announcement, statements = normalized_inputs()
        announcement["is_revision"] = True
        with self.assertRaises(DataError) as caught: normalize_financials(company, announcement, statements, "online.a")
        self.assertEqual(caught.exception.code, "REVISION_DATA_UNCONFIRMED")


if __name__ == "__main__": unittest.main()
