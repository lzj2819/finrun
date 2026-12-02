"""Supervised offline task run: Planner, shared evidence, gap, Analyst, Reviewer."""
import argparse
import copy
import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python")); sys.path.insert(0, str(ROOT / "scripts"))
from finrun_agent.evidence_research_experimental import ExperimentalRun, Ledger, digest
from finrun_data.cross_document_evidence import EvidenceSession
from finrun_data.task_evidence_v3 import TaskEvidence, VERSION
from finrun_data.task_plan_v3 import validate_task_plan, parse_operation, VERSION as PLAN_VERSION
from run_task_report_mock_v2 import facts_from_alignment, fixture_claims


def sha(raw): return hashlib.sha256(raw).hexdigest()


def write_new(path, value):
    with path.open("x", encoding="utf8") as file:
        json.dump(value, file, ensure_ascii=False, indent=2)


def sync_evidence(run, catalog, history):
    if any(key not in catalog or catalog[key] != old for key, old in run.evidence.items()):
        raise ValueError("EVIDENCE_HISTORY_CHANGED")
    run.evidence = copy.deepcopy(catalog)
    run.binding = digest({"frozen": run.frozen, "facts": run.facts, "calculations": run.calculations, "evidence": run.evidence})
    history.append({"binding": run.binding, "evidence_ids": sorted(catalog)})


def worker(ticker, output, plan_file=None):
    freeze = json.loads((output / "source-freeze.json").read_text(encoding="utf8"))
    for entry in freeze["sources"]:
        if sha((ROOT / entry["path"]).read_bytes()) != entry["sha256"]:
            raise ValueError("FROZEN_SOURCE_CHANGED")
    corpus_path = ROOT / "docs/evaluation/financial-evidence-20261028/document-corpus.v1.json"
    corpus = json.loads(corpus_path.read_text(encoding="utf8"))
    docs = sorted([x for x in corpus["items"] if x["ticker"] == ticker and x["split"] == "development"], key=lambda x: x["report_period"])
    if len(docs) != 2 or ticker not in ("AAPL", "MSFT"):
        raise ValueError("UNSUPPORTED_DEVELOPMENT_COMPANY")
    summary_path = ROOT / "artifacts/validation/financial-evidence-parser-20261028-r5/summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf8")); records = {x["document_sha256"]: x for x in summary["records"]}
    indices, expected = [], []
    for doc in docs:
        r = records[doc["raw_sha256"]]; path = summary_path.parent / r["index_file"]
        if sha(path.read_bytes()) != r["index_sha256"]: raise ValueError("INDEX_HASH_MISMATCH")
        with gzip.open(path, "rt", encoding="utf8") as file: indices.append(json.load(file))
        expected.append(r["index_content_sha256"])
    alignment_path = summary_path.parent / (ticker.lower() + "-alignment-v3.json")
    alignment_raw = alignment_path.read_bytes(); alignment = json.loads(alignment_raw)
    if [f["manifest_accession"] for f in alignment["filings"]] != [d["accession"] for d in docs]:
        raise ValueError("ALIGNMENT_DOCUMENT_MISMATCH")
    facts, calculations = facts_from_alignment(alignment, docs)
    ledger = Ledger(); session = EvidenceSession(indices, expected, docs, ledger); task = TaskEvidence(session)
    frozen = {"documents": [d["raw_sha256"] for d in docs], "document_periods": session.document_periods,
              "parser_version": indices[0]["parser_version"], "index_version": VERSION, "index_hashes": expected,
              "fact_snapshot_hash": digest(facts), "prompt_version": "task-planner-fixture.experimental.4",
              "schema_version": "evidence-research.experimental.2", "model_version": "agent-authored-fixture.2"}
    run = ExperimentalRun(frozen, facts, calculations, {}, lambda text: len(text.split()), "mock"); run.ledger = ledger
    calls, bindings, checkpoints = [], [], []
    topics = ("revenue sales growth products services", "gross margin costs income tax", "cash operations customers payments")
    plan = [{"query": topic, "document_sha256": d["raw_sha256"], "section": "Item 7"} for topic in topics for d in reversed(docs)]
    supplied_plan = json.loads(plan_file.read_text(encoding="utf8")) if plan_file else {"questions": [], "search_requests": plan}
    if plan_file and sha(plan_file.read_bytes()) != freeze.get("plan_file_sha256"):
        raise ValueError("FROZEN_PLAN_CHANGED")
    accepted_plan = {}
    gap = {"query": "net sales products services change", "document_sha256": docs[-1]["raw_sha256"], "section": "Item 7"}
    def record(role, request, raw_reply, adapted):
        calls.append({"role": role, "request": request, "request_sha256": digest(request), "raw_reply": raw_reply,
                      "raw_reply_sha256": digest(raw_reply), "adapted_reply": adapted, "adapted_reply_sha256": digest(adapted),
                      "token_count": None, "counter_kind": "mock_not_live"})
        return adapted
    def planner(role, request):
        accepted_plan.update(validate_task_plan(supplied_plan, facts, session.document_periods))
        return record(role, request, supplied_plan, {"questions": accepted_plan["questions"]})
    run.step(planner, None)
    checkpoints.append({"stage": "planner", "checkpoint": run.snapshot(), "catalog": {}})
    failures = task.execute_plan(accepted_plan["search_requests"])
    sync_evidence(run, task.catalog(), bindings)
    run.state["available_evidence"] = sorted(run.evidence)
    checkpoints.append({"stage": "initial_evidence", "checkpoint": run.snapshot(), "catalog": copy.deepcopy(run.evidence)})
    def ask_gap(role, request):
        reply = {"action": "request_evidence", "query": json.dumps(gap, sort_keys=True, separators=(",", ":"))}
        return record(role, request, reply, reply)
    def tool(request_text, reserve):
        params = parse_operation(request_text, session.document_periods)
        before_tools = ledger.tools
        task.account_time = False  # ExperimentalRun.step accounts the entire tool callback once.
        try:
            candidates = task.search(**params)
            selected = next((x for x in candidates if x["type"] == "paragraph"), None)
            if selected is None: raise ValueError("GAP_NO_PARAGRAPH")
            task.read(selected["document_sha256"], selected["block_id"])
        finally:
            task.account_time = True
        if ledger.tools == before_tools:
            reserve("cache_lookup")
        catalog = task.catalog(); sync_evidence(run, catalog, bindings)
        return {"evidence": [{"id": k, "block": v} for k, v in catalog.items()], "query": params}
    gap_error = None
    try:
        run.step(ask_gap, tool)
    except (ValueError, Exception) as exc:
        gap_error = type(exc).__name__ + ":" + str(exc)
        # Any failed gap stops the run, rather than a hidden retry or fabricated result.
        write_new(output / "gap-failure.json", {"status": "failed", "error": gap_error, "checkpoint": run.snapshot(), "task": task.summary()})
        raise
    checkpoint = run.snapshot(); checkpoints.append({"stage": "gap", "checkpoint": checkpoint, "catalog": copy.deepcopy(run.evidence)})
    # Restore the same frozen input and cumulative ledger; the evidence session
    # remains the same in-memory instance, not a process-restart guarantee.
    restored = ExperimentalRun(frozen, facts, calculations, run.evidence, lambda text: len(text.split()), "mock",
                               saved=checkpoint, expected_checkpoint_hash=digest(checkpoint), minimum_ledger=ledger.snapshot())
    restored.ledger = ledger; run = restored
    proposed = fixture_claims(facts, calculations, run.evidence, docs, accepted_plan["questions"])
    def analyst(role, request):
        reply = {"action": "submit", "claims": proposed}; return record(role, request, reply, reply)
    def reviewer(role, request):
        reply = {"decision": "pass", "claim_ids": [c["claim_id"] for c in proposed]}; return record(role, request, reply, reply)
    run.step(analyst, None); run.step(reviewer, None)
    if not run.verify_review(): raise ValueError("EXPERIMENTAL_REVIEW_BINDING_FAILED")
    for entry in freeze["sources"]:
        if sha((ROOT / entry["path"]).read_bytes()) != entry["sha256"]:
            raise ValueError("SOURCE_CHANGED_DURING_RUN")
    bundle = {"company": {"ticker": ticker, "cik": docs[0]["cik"], "name": "Apple" if ticker == "AAPL" else "Microsoft"},
              "documents": docs, "frozen": frozen, "facts": facts, "calculations": calculations, "evidence": run.evidence,
              "checkpoint": run.snapshot(), "provenance": {"model_mode": "mock", "text_origin": "agent_authored_fixture",
              "model_calls": 0, "fixture_sends": ledger.sends, "alignment_sha256": sha(alignment_raw),
              "source_freeze_sha256": sha((output / "source-freeze.json").read_bytes()), "semantic_review": "mock_not_independent_truth", "token_count": None},
              "coverage": {"task": task.summary(), "plan_failures": failures, "gap_error": gap_error, "whole_filing_reviewed": False,
                           "uncovered": ["未读取章节与表外脚注", "公司解释可能不完整", "模型质量与真实token容量未验证"]},
              "model_trace": calls, "task_plan": {"version": PLAN_VERSION, **accepted_plan}, "binding_history": bindings, "stage_checkpoints": checkpoints,
              "recovery_scope": "same-process state reconstruction; process restart and engine cache restoration not verified"}
    write_new(output / "run-bundle.json", bundle)


def main():
    parser = argparse.ArgumentParser(); parser.add_argument("ticker", choices=("AAPL", "MSFT")); parser.add_argument("output", type=Path)
    parser.add_argument("--timeout", type=float, default=600); parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--plan-file", type=Path, help="Optional bounded fixture Planner response")
    args = parser.parse_args()
    if args.worker: worker(args.ticker, args.output, args.plan_file); return 0
    if not 0 < args.timeout <= 600: raise ValueError("INVALID_TIMEOUT")
    args.output.mkdir(parents=True, exist_ok=False)
    paths = ["scripts/run_task_report_mock_v4.py", "scripts/run_task_report_mock_v2.py", "python/finrun_data/task_evidence_v3.py", "python/finrun_data/task_plan_v3.py",
             "python/finrun_data/cross_document_evidence.py", "python/finrun_data/sec_evidence_search.py", "python/finrun_data/sec_evidence.py",
             "python/finrun_agent/evidence_research_experimental.py", "docs/evaluation/financial-evidence-20261028/document-corpus.v1.json",
             "artifacts/validation/financial-evidence-parser-20261028-r5/summary.json",
             "artifacts/validation/financial-evidence-parser-20261028-r5/" + args.ticker.lower() + "-alignment-v3.json"]
    source_dir = args.output / "source-snapshot"; source_dir.mkdir()
    entries = []
    for i, relative in enumerate(paths):
        raw = (ROOT / relative).read_bytes(); name = f"{i:02}-" + Path(relative).name
        (source_dir / name).write_bytes(raw)
        entries.append({"path": relative, "snapshot": "source-snapshot/" + name, "sha256": sha(raw), "bytes": len(raw)})
    frozen_plan = None
    if args.plan_file:
        raw_plan = args.plan_file.read_bytes()
        (source_dir / "planner-response.json").write_bytes(raw_plan)
        frozen_plan = sha(raw_plan)
    write_new(args.output / "source-freeze.json", {"status": "frozen_before_dispatch", "sources": entries, "ticker": args.ticker,
                                                     "plan_file_sha256": frozen_plan})
    write_new(args.output / "attempt-start.json", {"status": "started", "ticker": args.ticker, "model_mode": "mock", "network": False})
    command = [sys.executable, str(Path(__file__).resolve()), args.ticker, str(args.output), "--worker"]
    if args.plan_file: command.extend(["--plan-file", str(args.plan_file)])
    start = time.monotonic(); proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try: stdout, stderr = proc.communicate(timeout=args.timeout)
    except subprocess.TimeoutExpired:
        proc.kill(); proc.communicate(); write_new(args.output / "attempt-result.json", {"status": "timeout", "exit_code": proc.returncode,
          "elapsed_wall_seconds": time.monotonic()-start, "ledger_status": "unknown_after_kill", "automatic_retry": False}); return 1
    status = "pass" if proc.returncode == 0 and (args.output / "run-bundle.json").is_file() else "failed"
    write_new(args.output / "attempt-result.json", {"status": status, "exit_code": proc.returncode, "elapsed_wall_seconds": time.monotonic()-start,
              "stderr": stderr.decode("utf8", errors="replace")[-4000:], "stdout": stdout.decode("utf8", errors="replace")[-4000:], "automatic_retry": False})
    return 0 if status == "pass" else 1


if __name__ == "__main__": raise SystemExit(main())
