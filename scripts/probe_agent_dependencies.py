"""Exercise fixed interrupt gates with the actual Linux SDKs and PostgreSQL.

Creates only uniquely labelled disposable containers/network. No model request,
user configuration, source request, or pre-existing database is used.
"""
from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time
from typing import TypedDict
import uuid


async def inside() -> dict:
    import psycopg
    from psycopg.rows import dict_row
    from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
    from langgraph.graph import START, END, StateGraph
    from langgraph.runtime import Runtime
    from langgraph.types import Command, interrupt
    from openai import AsyncOpenAI

    dsn = os.environ["FINRUN_PROBE_DSN"]
    checks, attempts, effects = [], [], []

    class State(TypedDict, total=False):
        run_id: str
        logical_step_id: str
        result_ref: str

    class Context:
        def __init__(self, epoch: int, *, crash: bool = False):
            self.epoch, self.crash = epoch, crash
            self.secret = "context-secret-must-not-be-checkpointed"

    async def gate(state: State):
        continued = interrupt({"logical_step_id": "probe.effect"})
        if continued != {"continue": True}:
            raise ValueError("Invalid gate resume marker")
        return {"logical_step_id": "probe.effect"}

    async def effect(state: State, runtime: Runtime[Context]):
        # A gate-resume checkpoint does not carry authority. Every actual effect
        # rechecks the current in-memory context, including crash replay.
        attempts.append(runtime.context.epoch)
        if runtime.context.crash:
            raise RuntimeError("CONTROLLED_AFTER_GATE_BEFORE_EFFECT")
        async with await psycopg.AsyncConnection.connect(dsn, autocommit=True) as observer:
            count = await (await observer.execute("SELECT count(*) FROM checkpoints WHERE thread_id=%s", (state["run_id"],))).fetchone()
            assert count[0] >= 3, "sync checkpoint must precede the effect superstep"
        if runtime.context.epoch != 2:
            raise PermissionError("Old attempt cannot authorize replay")
        effects.append({"epoch": runtime.context.epoch, "logical_step_id": state["logical_step_id"]})
        return {"result_ref": "sha256:" + "a" * 64}

    def compile_graph(saver):
        graph = StateGraph(State, context_schema=Context)
        graph.add_node("gate", gate)
        graph.add_node("effect", effect)
        graph.add_edge(START, "gate")
        graph.add_edge("gate", "effect")
        graph.add_edge("effect", END)
        return graph.compile(checkpointer=saver)

    cfg = {"configurable": {"thread_id": "dependency-probe-run"}}
    async with AsyncPostgresSaver.from_conn_string(dsn) as saver:
        await saver.setup()
        graph = compile_graph(saver)
        first = await graph.ainvoke({"run_id": "dependency-probe-run"}, cfg, context=Context(1), durability="sync")
        assert first["__interrupt__"][0].value == {"logical_step_id": "probe.effect"}
        checks.append("fixed_gate_is_durable_before_any_effect")
        assert effects == []
        try:
            await graph.ainvoke(Command(resume={"continue": True}), cfg, context=Context(1, crash=True), durability="sync")
        except RuntimeError as exc:
            assert str(exc) == "CONTROLLED_AFTER_GATE_BEFORE_EFFECT"
        else:
            raise AssertionError("Controlled crash did not execute")
        checks.append("crash_after_gate_resume_before_effect_recorded")
    # Reopen the connection/checkpointer: no in-memory saver survives this point.
    async with AsyncPostgresSaver.from_conn_string(dsn) as saver:
        graph = compile_graph(saver)
        crashed = await graph.aget_state(cfg)
        assert crashed.next == ("effect",) and not any(task.interrupts for task in crashed.tasks)
        checks.append("reopened_checkpoint_distinguishes_pending_effect_from_interrupt")
        final = await graph.ainvoke(None, cfg, context=Context(2), durability="sync")
        assert final["result_ref"] == "sha256:" + "a" * 64
        assert attempts == [1, 2] and effects == [{"epoch": 2, "logical_step_id": "probe.effect"}]
        checks.append("replay_reauthorizes_current_attempt_even_after_gate_was_resumed")
        history = [item async for item in graph.aget_state_history(cfg)]
        safe = json.dumps([{"values": item.values, "metadata": item.metadata} for item in history], default=str)
        assert "context-secret" not in safe and "FINRUN_PROBE_DSN" not in safe
        checks.append("context_secrets_absent_from_checkpoint_values_and_metadata")
        assert (await graph.aget_state(cfg)).next == ()
        checks.append("final_checkpoint_persists_across_connection_reopen")
    async with await psycopg.AsyncConnection.connect(dsn, autocommit=True, row_factory=dict_row) as conn:
        row = await (await conn.execute("SELECT current_schema() AS schema, current_user AS role, has_table_privilege(current_user,'app.guard','SELECT') AS app_read, has_table_privilege(current_user,'app.guard','UPDATE') AS app_write")).fetchone()
        assert row == {"schema": "langgraph", "role": "finrun_graph", "app_read": False, "app_write": False}
        checks.append("graph_role_owns_only_langgraph_schema_and_cannot_read_or_update_app")
    async with AsyncOpenAI(api_key="controlled-not-a-user-key", base_url="https://api.deepseek.com", max_retries=0, timeout=45) as client:
        assert client.max_retries == 0
        assert str(client.base_url).rstrip("/") == "https://api.deepseek.com"
        checks.append("public_async_sdk_constructs_with_retries_disabled_without_sending")
    return {"result": "pass", "checks": checks, "checks_passed": len(checks),
            "versions": {name: importlib.metadata.version(name) for name in ("langgraph", "langgraph-checkpoint-postgres", "openai", "httpx2", "httpx", "psycopg", "pydantic")},
            "model_requests": 0, "graph": "one fixed interrupt gate, one effect; closed/reopened PostgreSQL connection"}


def host() -> int:
    root = Path(__file__).resolve().parents[1]
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    uid = uuid.uuid4().hex[:16]
    record = {"validation_id": "V-S4-DEPENDENCIES-GATE", "stage": "S4", "result": "fail", "checked_at": dt.datetime.now(dt.timezone.utc).isoformat(), "model_requests": 0, "cleanup_complete": False}
    docker = ["docker", "--host", "npipe:////./pipe/dockerDesktopLinuxEngine"] if sys.platform == "win32" else ["docker"]
    network, postgres = "finrun-agent-probe-" + uid, "finrun-agent-probe-pg-" + uid
    containers = []
    env = os.environ.copy()
    password = secrets.token_urlsafe(32)

    def run(args, *, data=None, timeout=30, environment=None):
        result = subprocess.run([*docker, *args], input=data, capture_output=True, timeout=timeout, env=environment)
        if result.returncode:
            # Commands may contain generated credentials: do not serialize them.
            raise RuntimeError("Docker probe operation failed: " + result.stderr.decode("utf-8", "replace")[:1200].replace(password, "[redacted]"))
        return result.stdout

    try:
        pg_image = "sha256:57c72fd2a128e416c7fcc499958864df5301e940bca0a56f58fddf30ffc07777"
        record["postgres_image"] = pg_image
        record["agent_image"] = run(["image", "inspect", "finrun-agent-deps:s4", "--format", "{{.Id}}"]).decode().strip()
        run(["network", "create", "--label", "io.finrun.project=finrun", "--label", "io.finrun.probe=" + uid, network])
        env["POSTGRES_PASSWORD"] = password
        run(["run", "-d", "--pull", "never", "--name", postgres, "--label", "io.finrun.project=finrun", "--label", "io.finrun.probe=" + uid,
             "--network", network, "-e", "POSTGRES_PASSWORD", "-e", "POSTGRES_DB=finrun_probe", pg_image], environment=env)
        containers.append(postgres)
        ready = False
        for _ in range(45):
            result = subprocess.run([*docker, "exec", postgres, "psql", "-U", "postgres", "-d", "finrun_probe", "-Atqc", "SELECT 1"], capture_output=True, timeout=5)
            if result.returncode == 0 and result.stdout.strip() == b"1":
                ready = True
                break
            time.sleep(0.3)
        if not ready:
            raise RuntimeError("Isolated probe database readiness timed out")
        sql = ("CREATE SCHEMA app; CREATE TABLE app.guard(value integer); REVOKE ALL ON SCHEMA app FROM PUBLIC; "
               "CREATE ROLE finrun_graph LOGIN PASSWORD '" + password + "'; CREATE SCHEMA langgraph AUTHORIZATION finrun_graph; "
               "ALTER ROLE finrun_graph SET search_path=langgraph; GRANT USAGE ON SCHEMA app TO finrun_graph;")
        run(["exec", "-i", postgres, "psql", "-U", "postgres", "-d", "finrun_probe", "-v", "ON_ERROR_STOP=1"], data=sql.encode())
        env["FINRUN_PROBE_DSN"] = f"postgresql://finrun_graph:{password}@{postgres}:5432/finrun_probe"
        probe = "finrun-agent-probe-driver-" + uid
        containers.append(probe)
        output = run(["run", "--name", probe, "--pull", "never", "--label", "io.finrun.project=finrun", "--label", "io.finrun.probe=" + uid,
                      "--network", network, "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges=true", "--memory", "512m", "--pids-limit", "64",
                      "--tmpfs", "/tmp:rw,noexec,nosuid,size=32m", "-e", "FINRUN_PROBE_DSN", "-i", "--entrypoint", "python", record["agent_image"], "-", "--inside"],
                     data=Path(__file__).read_bytes(), timeout=90, environment=env)
        record["probe"] = json.loads(output)
        record["result"] = record["probe"]["result"]
        record["script_sha256"] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
        record["lock_sha256"] = hashlib.sha256((root / "deploy/requirements-agent.lock").read_bytes()).hexdigest()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        record["error"] = str(exc).replace(password, "[redacted]")
    finally:
        try:
            for name in reversed(containers):
                found = json.loads(run(["container", "inspect", name]))[0]
                if (found["Config"].get("Labels") or {}).get("io.finrun.probe") != uid:
                    raise RuntimeError("Probe ownership mismatch; refusing cleanup")
                if found["State"]["Running"]:
                    run(["stop", "--time", "10", name])
                    found = json.loads(run(["container", "inspect", name]))[0]
                if found["State"]["Running"]:
                    raise RuntimeError("Probe resource has not exited")
                run(["rm", "-v", name])
            networks = json.loads(run(["network", "ls", "--filter", "label=io.finrun.probe=" + uid, "--format", "json"]).decode().strip() or "null")
            if networks:
                run(["network", "rm", network])
            record["cleanup_complete"] = True
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
            record["result"], record["cleanup_error"] = "fail", str(exc).replace(password, "[redacted]")
    path = root / "artifacts/validation" / ("s4-dependencies-gate-" + stamp + ".json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"result": record["result"], "evidence": str(path), "checks_passed": record.get("probe", {}).get("checks_passed"), "cleanup_complete": record["cleanup_complete"], "error": record.get("error")}, ensure_ascii=False))
    return int(record["result"] != "pass")


if __name__ == "__main__":
    if "--inside" in sys.argv:
        print(json.dumps(asyncio.run(inside()), ensure_ascii=False))
    else:
        raise SystemExit(host())
