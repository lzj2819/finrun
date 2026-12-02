"""Actual subprocess cancellation, lock and timeout checks; no network models."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"python"))
from finrun_agent.evidence_run_store import RunStore

RUNNER = ROOT/"scripts/evidence_stage4_runner.py"


def command(*arguments, expected=0):
    result = subprocess.run([sys.executable, str(RUNNER), *map(str, arguments)], capture_output=True, timeout=40)
    if result.returncode != expected:
        raise AssertionError(result.stderr.decode("utf8", errors="replace"))
    return result


def main():
    parser = argparse.ArgumentParser(); parser.add_argument("spec", type=Path); parser.add_argument("output", type=Path)
    args = parser.parse_args(); args.output.mkdir(parents=True, exist_ok=False)
    base = json.loads(args.spec.read_text(encoding="utf8"))
    cases = []
    for kind in ("cancel", "timeout"):
        spec = json.loads(json.dumps(base)); spec["replies"][0]["delay_seconds"] = 30
        path = args.output/(kind+"-spec.json")
        with path.open("x", encoding="utf8") as stream: json.dump(spec, stream, ensure_ascii=False)
        run = args.output/(kind+"-run")
        command("init", path, run)
        if kind == "cancel":
            proc = subprocess.Popen([sys.executable, str(RUNNER), "step", str(run), "--timeout", "35"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            pending, start = False, time.monotonic()
            try:
                while time.monotonic()-start < 25:
                    try:
                        anchor = json.loads((run/"anchor.json").read_text())
                        event = json.loads((run/"events"/f"{anchor['sequence']:06}.json").read_text(encoding="utf8"))
                        pending = (event["state"].get("pending") or {}).get("kind") == "model"
                        if pending: break
                    except (OSError, ValueError, KeyError): pass
                    time.sleep(.05)
                if not pending: raise AssertionError("model reservation not observed")
                competing = command("step", run, expected=1)
                assert b"RUN_BUSY" in competing.stderr
                command("cancel", run)
                stdout, stderr = proc.communicate(timeout=15)
                assert proc.returncode == 1, stderr.decode(errors="replace")
            finally:
                if proc.poll() is None:
                    command("cancel", run)
                    proc.communicate(timeout=15)
            state = RunStore(run).load()
            assert state["phase"] == "stopped_unknown" and state["stop_reason"] == "CANCELLED"
            assert state["ledger"]["sends"] == 1
        else:
            command("step", run, "--timeout", "10", expected=1)
            state = RunStore(run).load()
            assert state["stop_reason"] == "TIMEOUT" and state["supervision"]["reaped"]
        count = len(list((run/"supervision").glob("*-start.json")))
        before = state["ledger"].copy()
        command("step", run, expected=1)
        after = RunStore(run).load()
        assert after["ledger"] == before and len(list((run/"supervision").glob("*-start.json"))) == count
        cases.append({"case": kind, "phase": state["phase"], "ledger": state["ledger"],
                      "supervision": state["supervision"], "restart_did_not_resend": True, "passed": True})
    early = args.output/"cancel-before-dispatch"
    command("init", args.spec, early); command("cancel", early); command("cancel", early); command("step", early, expected=1)
    state = RunStore(early).load()
    assert state["phase"] == "stopped_cancelled" and state["ledger"]["sends"] == 0 and state["ledger"]["tools"] == 0
    assert not (early/"supervision").exists()
    cases.append({"case": "cancel_before_dispatch", "ledger": state["ledger"], "worker_not_started": True, "passed": True})
    with (args.output/"result.json").open("x", encoding="utf8") as stream:
        json.dump({"passed": True, "cases": cases, "model_mode": "scripted_mock"}, stream, ensure_ascii=False, indent=2)
    print(json.dumps({"passed": True, "cases": len(cases)}))


if __name__ == "__main__": main()
