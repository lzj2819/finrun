"""Isolated multi-process research runner. Only local scripted transport allowed."""
from __future__ import annotations

import argparse
import copy
import gzip
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "python"), str(ROOT / "scripts")]
from finrun_agent.evidence_run_store import RunStore
from finrun_agent.evidence_workflow_v4 import EvidenceWorkflow, VERSION, PROMPT_VERSION, initial_state
from finrun_agent.evidence_research_experimental import canonical, digest, ResearchError


def load(path):
    return json.loads(Path(path).read_text(encoding="utf8"))


def initialize(spec_path, output):
    from finrun_data.sec_retrieval_v4 import INDEX_VERSION
    spec = load(spec_path)
    documents, indices = spec["documents"], []
    if (len(documents) != 2 or len({d["cik"] for d in documents}) != 1 or
            len({d["raw_sha256"] for d in documents}) != 2 or len({d["report_period"] for d in documents}) != 2):
        raise ResearchError("DOCUMENT_SCOPE_MISMATCH")
    fields = {"revenue", "parent_net_profit", "operating_cash_flow"}
    if any(item.get("field") not in fields for item in spec["facts"].values()):
        raise ResearchError("UNSUPPORTED_FINANCIAL_FIELD")
    if any(item.get("field") not in fields or item.get("formula_id") != "history-metrics.1.0:" + item["field"] + "_yoy"
           for item in spec["calculations"].values()):
        raise ResearchError("UNSUPPORTED_FINANCIAL_FORMULA")
    for item in spec["indices"]:
        source = Path(item["path"]).resolve()
        if not source.is_relative_to(ROOT):
            raise ResearchError("INDEX_OUTSIDE_WORKSPACE")
        with (gzip.open(source, "rt", encoding="utf8") if source.suffix == ".gz" else source.open(encoding="utf8")) as stream:
            index = json.load(stream)
        if digest(index) != item["content_sha256"]:
            raise ResearchError("INDEX_CONTENT_MISMATCH")
        indices.append(index)
    if {d["raw_sha256"] for d in documents} != {d["document_sha256"] for d in indices}:
        raise ResearchError("DOCUMENT_INDEX_MISMATCH")
    frozen = {"documents": [d["raw_sha256"] for d in documents],
              "document_periods": {d["raw_sha256"]: d["report_period"] for d in documents},
              "parser_version": indices[0]["parser_version"], "index_version": INDEX_VERSION,
              "index_hashes": [digest(index) for index in indices], "fact_snapshot_hash": digest(spec["facts"]),
              "calculation_snapshot_hash": digest(spec["calculations"]), "prompt_version": PROMPT_VERSION,
              "schema_version": VERSION, "model_version": "scripted-" + digest(spec["replies"])[:16], "tokenizer_identity": None}
    source_paths = ["scripts/evidence_stage4_runner.py", "python/finrun_agent/evidence_run_store.py",
                    "python/finrun_agent/evidence_workflow_v4.py", "python/finrun_agent/evidence_research_experimental.py",
                    "python/finrun_data/sec_retrieval_v4.py", "python/finrun_data/sec_evidence_v4.py", "scripts/run_task_report_mock_v2.py",
                    "contracts/schemas/financial-evidence-workflow.v4.schema.json"]
    import hashlib
    sources = [{"path": name, "sha256": hashlib.sha256((ROOT/name).read_bytes()).hexdigest()} for name in source_paths]
    manifest = {"version": VERSION, "model_mode": "mock", "frozen": frozen, "facts": spec["facts"], "sources": sources,
                "company": spec.get("company", {"cik": documents[0]["cik"], "ticker": documents[0].get("ticker", ""), "name": documents[0].get("ticker", "")}),
                "calculations": spec["calculations"], "documents": documents,
                "sections": [{"document_sha256": index["document_sha256"], "sections": index["sections"]} for index in indices],
                "comparability": spec.get("comparability", {}), "fixture_sha256": digest(spec["replies"]),
                "indices": [{"path": f"assets/index-{i}.json", "sha256": digest(index)} for i, index in enumerate(indices)]}
    store = RunStore(output); store.create(manifest, initial_state())
    assets = Path(output) / "assets"; assets.mkdir()
    (assets / "code").mkdir()
    for i, item in enumerate(sources):
        with (assets / "code" / f"{i:02}-{Path(item['path']).name}").open("xb") as stream:
            stream.write((ROOT / item["path"]).read_bytes())
    for i, index in enumerate(indices):
        with (assets / f"index-{i}.json").open("xb") as stream: stream.write(canonical(index))
    with (assets / "replies.json").open("xb") as stream: stream.write(canonical(spec["replies"]))


def factory_for(directory, manifest):
    from finrun_data.sec_retrieval_v4 import RetrievalSession
    indices = []
    for item in manifest["indices"]:
        index = load(Path(directory) / item["path"])
        if digest(index) != item["sha256"]:
            raise ResearchError("FROZEN_INDEX_CHANGED")
        indices.append(index)
    return lambda **kwargs: RetrievalSession(indices, manifest["frozen"]["index_hashes"],
                                             manifest["frozen"]["document_periods"],
                                             fiscal_years={row["raw_sha256"]: row.get("fiscal_year") for row in manifest["documents"]}, **kwargs)


def worker(directory):
    store = RunStore(directory)
    with store.locked():
        manifest = store.manifest()
        import hashlib
        if any(hashlib.sha256((ROOT / item["path"]).read_bytes()).hexdigest() != item["sha256"] for item in manifest["sources"]):
            raise ResearchError("FROZEN_CODE_CHANGED")
        replies = load(Path(directory) / "assets/replies.json")
        if digest(replies) != manifest["fixture_sha256"]:
            raise ResearchError("FROZEN_FIXTURE_CHANGED")
        def transport(role, request):
            number = workflow.state["ledger"]["sends"] - 1
            if number >= len(replies) or replies[number]["role"] != role:
                raise ResearchError("SCRIPTED_ROLE_MISMATCH")
            reply = replies[number]
            delay = reply.get("delay_seconds", 0)
            if type(delay) not in (int, float) or not 0 <= delay <= 600:
                raise ResearchError("INVALID_MOCK_DELAY")
            time.sleep(delay)
            if reply.get("derive_from_read_payload"):
                from run_task_report_mock_v2 import fixture_claims
                payload = request["payload"]
                extras = [q for q in payload["questions"] if not q["question_id"].startswith("base_")]
                current = max(row["report_period"] for row in manifest["documents"])
                scoped = {key: item for key,item in payload["evidence"].items() if current in item["supported_periods"]}
                return {"action": "submit", "claims": fixture_claims(payload["facts"], payload["calculations"], scoped, manifest["documents"], extras)}
            if reply.get("review_current_claims"):
                claims = request["payload"]["claims"]
                return {"decision": "pass", "omissions": [], "reviews": [
                    {"claim_id": claim["claim_id"], "support": "unknown" if claim["type"] == "unverified" else "supported",
                     "contradiction": False, "causal_strength": "unknown" if claim["type"] == "unverified" else "appropriate",
                     "notes": "Scripted protocol fixture; not independent semantic assessment."} for claim in claims]}
            return copy.deepcopy(reply["reply"])
        workflow = EvidenceWorkflow(store, factory_for(directory, manifest), transport)
        workflow.state["worker_pid"] = os.getpid()
        workflow.persist("worker_started")
        workflow.step()


def supervise(directory, timeout=600):
    if not 0 < timeout <= 600:
        raise ResearchError("INVALID_DEADLINE")
    store = RunStore(directory)
    with store.locked("dispatch.lock"):
        with store.locked():
            before = store.load()
            if before["phase"].startswith("stopped") or before["phase"] == "reviewed":
                return before
            if (Path(directory)/"CANCEL").exists():
                before.update(phase="stopped_unknown" if before.get("pending") else "stopped_cancelled", stop_reason="CANCELLED")
                store.append(before, "cancelled_before_dispatch"); return before
            remaining = 600 - before["ledger"]["active_seconds"]
            if remaining <= 0:
                before.update(phase="stopped_budget", stop_reason="ACTIVE_TIME_EXHAUSTED")
                store.append(before, "budget_stop"); return before
            proofs = Path(directory)/"supervision"; proofs.mkdir(exist_ok=True)
            if any(not (proofs/(path.stem.removesuffix('-start')+'-end.json')).exists() for path in proofs.glob('*-start.json')):
                before.update(phase="stopped_unknown", stop_reason="UNFINISHED_SUPERVISION")
                store.append(before, "supervision_not_replayed"); return before
            dispatch = uuid.uuid4().hex
            with (proofs/(dispatch+'-start.json')).open("xb") as stream:
                stream.write(canonical({"journal_head": store.records()[-1]["sha256"], "ledger": before["ledger"],
                                        "timeout": min(timeout, remaining), "automatic_retry": False}))
                stream.flush(); os.fsync(stream.fileno())
        started = time.monotonic()
        try:
            proc = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "worker", str(directory)], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        except OSError as exc:
            with (proofs/(dispatch+'-end.json')).open("xb") as stream:
                stream.write(canonical({"reason": "SPAWN_FAILED", "error": type(exc).__name__, "automatic_retry": False}))
                stream.flush(); os.fsync(stream.fileno())
            with store.locked():
                state = store.load(); state.update(phase="stopped_failed", stop_reason="SPAWN_FAILED")
                store.append(state, "spawn_failed"); return state
        reason = None
        while True:
            remaining_time = min(timeout, remaining) - (time.monotonic() - started)
            if (Path(directory) / "CANCEL").exists():
                reason = "CANCELLED"
            elif remaining_time <= 0:
                reason = "TIMEOUT"
            if reason:
                proc.kill(); stdout, stderr = proc.communicate(); break
            try:
                stdout, stderr = proc.communicate(timeout=min(.1, remaining_time)); break
            except subprocess.TimeoutExpired:
                pass
        with store.locked():
            try:
                state = store.load()
            except Exception as exc:
                with (proofs/(dispatch+'-end.json')).open("xb") as stream:
                    stream.write(canonical({"exit_code": proc.returncode, "worker_pid": proc.pid, "reaped": True,
                        "reason": reason, "journal_status": "unreadable", "error": type(exc).__name__, "automatic_retry": False}))
                    stream.flush(); os.fsync(stream.fileno())
                raise
            state["ledger"]["active_seconds"] = max(state["ledger"]["active_seconds"], before["ledger"]["active_seconds"] + time.monotonic()-started)
            if reason or proc.returncode != 0:
                pending = state.get("pending")
                if reason or not state["phase"].startswith("stopped"):
                    state.update(phase="stopped_unknown" if pending else "stopped_cancelled" if reason == "CANCELLED" else "stopped_failed",
                                 stop_reason=reason or "WORKER_FAILED")
            if state["ledger"]["active_seconds"] >= 600:
                state.update(phase="stopped_budget", stop_reason="ACTIVE_TIME_EXHAUSTED")
            state["supervision"] = {"exit_code": proc.returncode, "worker_pid": proc.pid, "reason": reason, "reaped": True,
                                    "stderr": stderr.decode("utf8", errors="replace")[-4000:], "automatic_retry": False}
            store.append(state, "supervisor_exit")
            with (proofs/(dispatch+'-end.json')).open("xb") as stream:
                stream.write(canonical(state["supervision"])); stream.flush(); os.fsync(stream.fileno())
            return state


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init"); init.add_argument("spec", type=Path); init.add_argument("directory", type=Path)
    export = sub.add_parser("export"); export.add_argument("directory", type=Path); export.add_argument("output", type=Path)
    for command in ("step", "drive", "worker", "status", "cancel"):
        child = sub.add_parser(command); child.add_argument("directory", type=Path)
        if command in {"step", "drive"}: child.add_argument("--timeout", type=float, default=600)
    args = parser.parse_args()
    if args.command == "init": initialize(args.spec, args.directory); return
    if args.command == "worker": worker(args.directory); return
    if args.command == "export":
        store = RunStore(args.directory)
        with store.locked():
            manifest, state = store.manifest(), store.load()
            if state["phase"] != "reviewed" or (args.directory/"CANCEL").exists():
                raise ResearchError("RUN_NOT_REVIEWED")
            retrieval = factory_for(args.directory, manifest)(saved=state["retrieval"],
                minimum_counts={key: state["ledger"][key] for key in ("searches", "reads", "tools")})
            evidence = retrieval.catalog()
            projected = {"state": {"phase": "reviewed_experimental", "claims": state["claims"], "questions": state["questions"],
                "available_evidence": sorted(evidence), "review": {**state["review"], "claim_ids": [claim["claim_id"] for claim in state["claims"]]}},
                "ledger": state["ledger"]}
            bundle = {"company": manifest["company"], "documents": manifest["documents"], "frozen": manifest["frozen"],
                "facts": manifest["facts"], "calculations": manifest["calculations"], "evidence": evidence,
                "checkpoint": projected, "provenance": {"model_mode": "mock", "text_origin": "scripted_transport",
                    "source_workflow": VERSION, "source_journal_head": store.records()[-1]["sha256"],
                    "review_semantics": "mock_not_independent_truth"},
                "coverage": {"retrieval": retrieval.coverage(), "operations": state["tool_results"],
                             "comparability": manifest["comparability"], "whole_filing_reviewed": False}}
            projected["binding"] = digest({key: bundle[key] for key in ("frozen", "facts", "calculations", "evidence")})
            with args.output.open("xb") as stream: stream.write(canonical(bundle))
        return
    if args.command == "cancel":
        try:
            with (args.directory / "CANCEL").open("x") as stream: stream.write("explicit cancellation requested")
        except FileExistsError:
            pass
        return
    if args.command == "status":
        with RunStore(args.directory).locked(): state = RunStore(args.directory).load()
    else:
        for _ in range(6 if args.command == "drive" else 1):
            state = supervise(args.directory, args.timeout)
            if state["phase"] == "reviewed" or state["phase"].startswith("stopped"): break
    print(json.dumps({"phase": state["phase"], "ledger": state["ledger"], "stop_reason": state["stop_reason"]}))
    return 0 if args.command == "status" or not state["phase"].startswith("stopped") else 1


if __name__ == "__main__": raise SystemExit(main())
