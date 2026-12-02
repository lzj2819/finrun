"""One-step supervised mock research runner; never invokes a network model.

Each invocation consumes or conservatively reserves one send. The caller must
persist the returned checkpoint/ledger and explicitly request the next step.
This is an offline demonstration, not an authoritative production ledger.
"""
import argparse
import gzip
import json
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python"))
from finrun_agent.evidence_research_experimental import ExperimentalRun, OfflineEvidenceAdapter, digest
from finrun_data.sec_evidence_search import EvidenceSearch


def write_json(path, value):
    with path.open("x", encoding="utf-8") as f:
        json.dump(value, f, ensure_ascii=False, indent=2)


def worker(request_path, output_path, progress_path):
    request = json.loads(request_path.read_text(encoding="utf-8"))
    saved = request.get("checkpoint")
    run = ExperimentalRun(request["frozen"], request["facts"], request["calculations"], request["evidence"],
                          lambda text: len(text.split()), "mock", saved=saved,
                          expected_checkpoint_hash=request.get("expected_checkpoint_hash") if saved else None,
                          minimum_ledger=request.get("minimum_ledger") if saved else None)
    original_reserve = run.ledger.reserve_tool
    def reserve_with_journal(operation=None):
        original_reserve(operation)
        with progress_path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(run.ledger.snapshot()) + "\n")
            stream.flush()
    run.ledger.reserve_tool = reserve_with_journal
    delay = request.get("mock_delay_seconds", 0)
    if not isinstance(delay, (int, float)) or not 0 <= delay <= 3600:
        raise ValueError("INVALID_MOCK_DELAY")
    def model(role, payload):
        write_json(output_path.with_suffix(".entered.json"), {"status": "mock_model_entered", "role": role})
        time.sleep(delay)
        return request["mock_reply"]
    tool = None
    if request.get("index_file"):
        with gzip.open(request["index_file"], "rt", encoding="utf-8") as stream:
            index = json.load(stream)
        engine = EvidenceSearch([index], [request["index_content_sha256"]])
        tool = OfflineEvidenceAdapter(engine, request["evidence"])
    try:
        result = run.step(model, tool)
        write_json(output_path, {"status": "step_complete", "checkpoint": result})
    except Exception as exc:
        write_json(output_path, {"status": "step_failed", "code": type(exc).__name__, "checkpoint": run.snapshot()})
        return 1
    return 0


def supervise(request_path, output_dir, timeout):
    if not 0 < timeout <= 600:
        raise ValueError("INVALID_DEADLINE")
    request = json.loads(request_path.read_text(encoding="utf-8"))
    checkpoint = request.get("checkpoint")
    ledger = dict(checkpoint["ledger"]) if checkpoint else {"sends": 0, "tools": 0, "active_seconds": 0, "unknown_reply": False}
    if checkpoint and (request.get("expected_checkpoint_hash") != digest(checkpoint) or request.get("minimum_ledger") is None):
        raise ValueError("CHECKPOINT_PROOF_REQUIRED")
    if ledger["sends"] >= 6 or ledger["unknown_reply"] or ledger["active_seconds"] >= 600:
        raise ValueError("BUDGET_OR_UNKNOWN_REPLY")
    remaining = 600 - ledger["active_seconds"]
    timeout = min(timeout, remaining)
    output_dir.mkdir(parents=True, exist_ok=True)
    ident = digest(request)
    pending = output_dir / (ident + ".pending.json")
    child_result = output_dir / (ident + ".worker.json")
    progress = output_dir / (ident + ".progress.jsonl")
    outcome = output_dir / (ident + ".outcome.json")
    reserved = dict(ledger); reserved["sends"] += 1
    write_json(pending, {"status": "pending_send", "reserved_ledger": reserved, "automatic_retry": False})
    command = [sys.executable, str(Path(__file__).resolve()), "--worker", str(request_path), str(child_result), "--progress", str(progress)]
    started = time.monotonic()
    try:
        process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        result = {"status": "worker_start_failed", "pending_send": pending.name, "ledger": reserved,
                  "automatic_retry": False}
        write_json(outcome, result)
        return result
    try:
        process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        process.kill()
        process.communicate()
        if progress.exists():
            entries = []
            for line in progress.read_text(encoding="utf-8").splitlines():
                try:
                    entries.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
            if entries:
                reserved["tools"] = max(reserved["tools"], *(entry["tools"] for entry in entries))
        reserved["active_seconds"] = min(600, ledger["active_seconds"] + time.monotonic() - started)
        reserved["unknown_reply"] = True
        result = {"status": "timeout", "pending_send": pending.name, "ledger": reserved,
                  "process_exit_code": process.returncode, "automatic_retry": False,
                  "tool_accounting": "unknown_if_interrupted_inside_tool"}
        write_json(outcome, result)
        return result
    if child_result.is_file():
        result = json.loads(child_result.read_text(encoding="utf-8"))
        if "checkpoint" in result:
            child_ledger = result["checkpoint"]["ledger"]
            child_ledger["sends"] = max(child_ledger["sends"], reserved["sends"])
            child_ledger["active_seconds"] = min(600, max(child_ledger["active_seconds"], ledger["active_seconds"] + time.monotonic() - started))
            if child_ledger["active_seconds"] >= 600:
                result["status"] = "budget_exhausted"
                result["checkpoint"]["state"]["phase"] = "stopped_budget_exhausted"
        result["pending_send"] = pending.name
        result["process_exit_code"] = process.returncode
        result["automatic_retry"] = False
    else:
        reserved["unknown_reply"] = True
        result = {"status": "worker_failed", "pending_send": pending.name, "ledger": reserved,
                  "process_exit_code": process.returncode, "automatic_retry": False}
    write_json(outcome, result)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("request", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--deadline", type=float, default=600)
    parser.add_argument("--progress", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        return worker(args.request, args.output, args.progress)
    result = supervise(args.request, args.output, args.deadline)
    print(json.dumps({"status": result["status"], "automatic_retry": False}))
    return 0 if result["status"] == "step_complete" else 1


if __name__ == "__main__":
    raise SystemExit(main())
