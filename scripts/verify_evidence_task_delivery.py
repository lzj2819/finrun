"""Replay task traces, frozen sources and actual exported ZIP members offline."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python"))
from finrun_agent.evidence_reading_experimental import build_reading


def load(path):
    return json.loads(path.read_text(encoding="utf8"))


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf8")).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("runs", type=Path)
    parser.add_argument("exports", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    cases = []
    for ticker in ("AAPL", "MSFT"):
        run = args.runs / ticker
        bundle = load(run / "run-bundle.json")
        freeze = load(run / "source-freeze.json")
        for item in freeze["sources"]:
            assert hashlib.sha256((ROOT / item["path"]).read_bytes()).hexdigest() == item["sha256"]
            assert (ROOT / item["path"]).read_bytes() == (run / item["snapshot"]).read_bytes()
        trace = bundle["model_trace"]
        assert [entry["role"] for entry in trace] == ["planner", "analyst", "analyst", "reviewer"]
        sizes = []
        for entry in trace:
            for key in ("request", "raw_reply", "adapted_reply"):
                assert digest(entry[key]) == entry[key + "_sha256"]
            assert entry["request"]["frozen"] == bundle["frozen"]
            size = len(json.dumps(entry["request"], ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf8"))
            assert size <= 512 * 1024
            assert entry["token_count"] is None
            sizes.append(size)
        assert trace[0]["raw_reply"] == {key: value for key, value in bundle["task_plan"].items() if key != "version"}
        requested = trace[0]["raw_reply"]["search_requests"]
        searches = [entry for entry in bundle["coverage"]["task"]["log"] if entry["operation"] == "search"]
        assert [entry["query"] for entry in searches[:len(requested)]] == [entry["query"] for entry in requested]
        assert trace[1]["raw_reply"]["action"] == "request_evidence"
        assert len(trace) == bundle["checkpoint"]["ledger"]["sends"] <= 6
        reading_dir = args.exports / ticker / "reading"
        reading = load(reading_dir / "reading.json")
        assert reading == build_reading(bundle)
        manifest = load(reading_dir / "export-manifest.json")
        for member in manifest["files"]:
            content = (reading_dir / member["path"]).read_bytes()
            assert len(content) == member["bytes"] and hashlib.sha256(content).hexdigest() == member["sha256"]
        with zipfile.ZipFile(reading_dir / "report.zip") as archive:
            assert len(archive.namelist()) == len(set(archive.namelist())) == 6
            assert archive.testzip() is None
            for name in archive.namelist():
                assert archive.read(name) == (reading_dir / name).read_bytes()
        cases.append({"ticker": ticker, "claims": len(reading["claims"]), "referenced_evidence": len(reading["evidence"]),
                      "mock_sends": len(trace), "maximum_request_bytes": max(sizes),
                      "searches": bundle["coverage"]["task"]["searches"], "reads": bundle["coverage"]["task"]["reads"],
                      "tools": bundle["checkpoint"]["ledger"]["tools"], "zip_members": 6, "passed": True})
    result = {"passed": True, "cases": cases, "scope": "offline mock trace, immutable source and export consistency",
              "semantic_accuracy": None, "paid_model_calls": 0, "production_operations": 0}
    with args.output.open("x", encoding="utf8") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
    print(json.dumps(result))


if __name__ == "__main__":
    main()
