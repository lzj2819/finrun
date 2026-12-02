"""Deterministic, explicitly synthetic monitor fixtures; never an online fallback.

The Go deployment chooses one of these fixed cases privately. FinanceProvider
does not import this module and the public source API accepts no fixture case.
"""
from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path

from finrun_tools.protocol import FIELDS, snapshot_hash, validate_snapshot

from .normalization import comparison_period, effective_hash

FIXTURE_VERSION = "monitor-sample.1"
CASE_NAMES = ("V1", "V2", "V3", "partial", "waiting", "revision", "failure")
COMPANY = {"code": "000000", "exchange": "SH", "name": "合成非金融监测演示公司（非真实证券）"}


def _period(kind: str) -> dict:
    return {"start": "2026-01-01", "end": {"H1": "2026-06-30", "Q3": "2026-09-30"}[kind], "type": kind}


def _announcement(kind: str, *, revision: bool = False) -> dict:
    identity = "sample.2026." + kind.lower() + (".revision" if revision else "")
    return {"announcement_id": identity, "period": _period(kind), "is_revision": revision,
            "is_full_report": True, "latest_status": "controlled_sample",
            "source_url": "sample://monitor/" + identity,
            "disclosed_at": "2026-10-15T09:00:00+08:00" if revision else
                            "2026-08-20T09:00:00+08:00" if kind == "H1" else "2026-10-14T09:00:00+08:00"}


def _snapshot(case: str, kind: str, current: tuple, previous: tuple) -> dict:
    result = {"snapshot_id": "sample.monitor." + case, "source_mode": "sample", "company": copy.deepcopy(COMPANY)}
    for side, values, period in (("current", current, _period(kind)),
                                 ("previous", previous, comparison_period(_period(kind)))):
        fields = {}
        for name, value in zip(FIELDS, values, strict=True):
            fields[name] = {"value_decimal": value,
                            "missing_reason": "controlled_sample_statement_missing" if value is None else None,
                            "source_ref": None if value is None else f"sample.monitor.{case}.{side}.{name}"}
        result[side] = {"period": period, "currency": "CNY", "amount_unit": "yuan",
                        "consolidation": "consolidated", "flow_basis": "year_to_date", "fields": fields}
    validate_snapshot(result)
    return result


def _ready(case: str, kind: str, current: tuple, previous: tuple) -> dict:
    snapshot = _snapshot(case, kind, current, previous)
    return {"availability": "ready", "announcement": _announcement(kind), "snapshot": snapshot,
            "quality": "partial" if any(value is None for value in current + previous) else "complete",
            "input_hash": snapshot_hash(snapshot), "effective_hash": effective_hash(snapshot)}


def build_monitor_samples() -> dict:
    """Return a fresh, fixed case catalog with decimal strings and source marks.

    V1 -> V2 proves a data change under the same announcement identity. V3 is a
    newer report period. Partial keeps that newer period but loses cash flow;
    consumers must not advance a complete baseline or clear risks from it.
    Waiting/revision/failure are selectable outcomes, not a simulated timeline.
    """
    h1_previous = ("1000", "100", "120", "150", "900", "360")
    q3_previous = ("1600", "160", "180", "250", "1100", "440")
    cases = {
        "V1": _ready("V1", "H1", ("1000", "110", "120", "200", "1000", "400"), h1_previous),
        "V2": _ready("V2", "H1", ("800", "110", "120", "-20", "1000", "400"), h1_previous),
        "V3": _ready("V3", "Q3", ("1800", "180", "200", "300", "1200", "450"), q3_previous),
        "partial": _ready("partial", "Q3", ("1800", "180", "200", None, "1200", "450"), q3_previous),
        "waiting": {"availability": "waiting_data", "announcement": _announcement("Q3"),
                    "error_code": "LATEST_DATA_PENDING"},
        "revision": {"availability": "revision_unconfirmed", "announcement": _announcement("Q3", revision=True),
                     "error_code": "REVISION_DATA_UNCONFIRMED"},
        "failure": {"availability": "failure", "error_code": "SOURCE_TRANSPORT_FAILED"},
    }
    return {"schema_version": "0.1.0", "fixture_version": FIXTURE_VERSION, "source_mode": "sample",
            "code": "000000", "sequence": list(CASE_NAMES), "cases": cases}


def main() -> None:
    parser = argparse.ArgumentParser(description="Write the fixed synthetic S6 monitor catalog; no source access")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.write_text(json.dumps(build_monitor_samples(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
