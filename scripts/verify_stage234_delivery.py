"""Independent checks of immutable journal, source pins, periods and exports."""
import hashlib
import json
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def load(path): return json.loads(path.read_text(encoding="utf8"))
def digest(value): return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def main():
    import argparse
    import jsonschema
    parser = argparse.ArgumentParser(); parser.add_argument("directory", type=Path); parser.add_argument("--output", type=Path); args = parser.parse_args()
    schema = load(ROOT/"contracts/schemas/financial-evidence-workflow.v4.schema.json")
    validator = jsonschema.Draft202012Validator(schema)
    cases = []
    for ticker in ("AAPL", "MSFT"):
        run = args.directory/(ticker+"-run"); manifest = load(run/"manifest.json")
        previous, prior, records = None, None, []
        for number, path in enumerate(sorted((run/"events").glob("*.json"))):
            row = load(path)
            assert row["sequence"] == number and row["previous"] == previous and row["manifest_sha256"] == digest(manifest)
            assert row["sha256"] == digest({key:value for key,value in row.items() if key != "sha256"})
            ledger = row["state"]["ledger"]
            if prior: assert all(ledger[key] >= prior[key] for key in ("sends", "tools", "searches", "reads", "active_seconds"))
            prior, previous = ledger, row["sha256"]; records.append(row)
        assert load(run/"anchor.json") == {"sequence": len(records)-1, "sha256": previous}
        state = records[-1]["state"]; assert state["phase"] == "reviewed" and state["pending"] is None
        exits = [row["state"]["supervision"] for row in records if row["event"] == "supervisor_exit"]
        assert len(exits) == 4 and len({row["worker_pid"] for row in exits}) == 4 and all(row["exit_code"] == 0 and row["reaped"] for row in exits)
        assert sum(row["event"] == "reserve_model" for row in records) == state["ledger"]["sends"] == 4
        assert state["retrieval"]["counts"] == {key:state["ledger"][key] for key in ("tools", "searches", "reads")}
        assert [row["role"] for row in state["trace"]] == ["planner", "analyst", "analyst", "reviewer"]
        for row in state["trace"]:
            assert digest(row["request"]) == row["request_sha256"] and digest(row["reply"]) == row["reply_sha256"]
            assert len(json.dumps(row["request"], ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()) == row["request_bytes"] <= 512*1024
            validator.validate(row["reply"])
        for number, source in enumerate(manifest["sources"]):
            raw = (ROOT/source["path"]).read_bytes()
            assert hashlib.sha256(raw).hexdigest() == source["sha256"]
            assert raw == (run/"assets/code"/f"{number:02}-{Path(source['path']).name}").read_bytes()
        bundle = load(run/"run-bundle.json")
        for claim in state["claims"]:
            if claim["type"] in {"company_explanation", "cross_evidence_synthesis"}:
                periods = {period for ref in claim["evidence_refs"] for period in bundle["evidence"][ref]["supported_periods"]}
                assert set(claim["periods"]).issubset(periods)
        folder = args.directory/(ticker+"-reading")
        with zipfile.ZipFile(folder/"report.zip") as archive:
            assert archive.testzip() is None and len(archive.namelist()) == len(set(archive.namelist())) == 6
            assert all(archive.read(name) == (folder/name).read_bytes() for name in archive.namelist())
        cases.append({"ticker": ticker, "ledger": state["ledger"], "journal_events": len(records), "distinct_worker_processes": 4,
                      "source_blocks": len(bundle["evidence"]), "claims": len(state["claims"]), "passed": True})
    with (args.output or args.directory/"independent-delivery-audit.json").open("x", encoding="utf8") as stream:
        json.dump({"passed": True, "cases": cases, "scope": "program/source consistency, not semantic financial accuracy"}, stream, ensure_ascii=False, indent=2)
    print(json.dumps({"passed": True, "cases": len(cases)}))


if __name__ == "__main__": main()
