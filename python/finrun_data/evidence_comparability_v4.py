"""Version-aware comparison of already aligned facts; no new financial formulas."""
from decimal import Decimal
from finrun_agent.evidence_research_experimental import digest

VERSION = "evidence-comparability.experimental.1"


def compare_filings(alignment, documents):
    manifests = {item["accession"]: item for item in documents}
    if len(manifests) != 2 or len({item["cik"] for item in documents}) != 1:
        raise ValueError("COMPARABILITY_DOCUMENT_SCOPE")
    if set(manifests) != {item["manifest_accession"] for item in alignment["filings"]}:
        raise ValueError("COMPARABILITY_ACCESSION_MISMATCH")
    rows, unresolved = {}, []
    for filing in alignment["filings"]:
        manifest = manifests[filing["manifest_accession"]]
        selected = {}
        for row in filing["results"]:
            if row["status"] != "aligned":
                unresolved.append({"accession": manifest["accession"], "field": row["field"], "reason": row.get("reason")})
                continue
            if (row["document_sha256"] != manifest["raw_sha256"] or row["filing_accession"] != manifest["accession"] or
                    row["source_row"]["filed"] > manifest["filed_at"] or not row.get("inline_matches") or
                    row["source_row"]["accn"] != manifest["accession"] or row["period_end"] > manifest["report_period"] or
                    row["source_row"]["start"] != row["period_start"] or row["source_row"]["end"] != row["period_end"]):
                raise ValueError("FACT_NOT_BOUND_TO_DISCLOSURE")
            key = (row["field"], row["period_start"], row["period_end"], row["unit"], row["tag"])
            if key in selected and Decimal(selected[key]["value_decimal"]) != Decimal(row["value_decimal"]):
                raise ValueError("CONFLICT_WITHIN_FILING")
            selected[key] = row
        rows[manifest["accession"]] = selected
    ordered = sorted(documents, key=lambda item: (item["report_period"], item["filed_at"]))
    previous, current = [rows[item["accession"]] for item in ordered]
    comparisons = []
    for key in sorted(previous.keys() | current.keys()):
        before, after = previous.get(key), current.get(key)
        state = "not_overlapping"
        if before and after:
            state = "matched" if Decimal(before["value_decimal"]) == Decimal(after["value_decimal"]) else "changed_comparative"
        elif any(other[:3] == key[:3] for other in (current if before else previous)):
            state = "definition_or_unit_changed"
        comparisons.append({"field": key[0], "period_start": key[1], "period_end": key[2], "unit": key[3], "tag": key[4],
                            "state": state, "previous_value": before["value_decimal"] if before else None,
                            "current_value": after["value_decimal"] if after else None,
                            "previous_accession": ordered[0]["accession"], "current_accession": ordered[1]["accession"]})
    return {"version": VERSION, "alignment_sha256": digest(alignment), "items": comparisons, "unresolved": unresolved,
            "scope": "Only existing mapped and inline-aligned facts; matching does not prove absence of other restatements.",
            "changed_comparative": any(item["state"] == "changed_comparative" for item in comparisons),
            "cause_of_change": "unknown; do not infer error, restatement or operating change from a value mismatch alone"}
