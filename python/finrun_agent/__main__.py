"""Ephemeral stdin bootstrap and no-secret diagnostics for the trusted Agent."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
import http.client
import json
import os
import re
import sys
from urllib.parse import urlsplit

from finrun_worker.driver import Bootstrap, WorkerError, validate_bootstrap
from .model_gateway import build_model
from .model import AgentError, DeepSeekModel, ModelConfig, PauseRequested, canonical, strict_object

MAX_BOOTSTRAP = 32 * 1024
MAX_REPLY = 2 * 1024 * 1024


@dataclass(frozen=True, repr=False)
class AgentBootstrap:
    control: Bootstrap
    model_key: str
    model_name: str
    checkpoint_dsn: str
    model_proxy: str
    reviewer_model: str


def read_frame(stream) -> dict:
    raw = stream.readline(MAX_BOOTSTRAP + 1)
    if len(raw) > MAX_BOOTSTRAP or not raw.endswith(b"\n"):
        raise AgentError("BOOTSTRAP_FRAME")
    try:
        return strict_object(raw.decode("utf-8"))
    except (UnicodeError, AgentError):
        raise AgentError("BOOTSTRAP_JSON") from None


def checkpoint_dsn(value) -> str:
    if not isinstance(value, str) or not 1 <= len(value) <= 4096:
        raise AgentError("CHECKPOINT_DSN_INVALID")
    try:
        parsed = urlsplit(value)
        if parsed.scheme not in ("postgres", "postgresql") or not parsed.hostname or not parsed.username or not parsed.path.strip("/"):
            raise ValueError()
        if parsed.fragment:
            raise ValueError()
    except ValueError:
        raise AgentError("CHECKPOINT_DSN_INVALID") from None
    return value


def validate_agent_bootstrap(value: dict) -> AgentBootstrap:
    value = {"model_proxy": "", "model_gateway_url": "", "reviewer_model": "", **value}
    keys = {"protocol_version", "run_id", "attempt_id", "epoch", "attempt_token", "go_url", "model_key", "model_name", "checkpoint_dsn", "model_proxy", "model_gateway_url", "reviewer_model"}
    if set(value) != keys or type(value.get("protocol_version")) is not int or value["protocol_version"] != 2:
        raise AgentError("BOOTSTRAP_INVALID")
    control = validate_bootstrap({key: value[key] for key in ("run_id", "attempt_id", "epoch", "attempt_token", "go_url")} | {"protocol_version": 1})
    if not isinstance(value["model_key"], str) or not 1 <= len(value["model_key"]) <= 4096 or not value["model_key"].isascii() or any(ch.isspace() for ch in value["model_key"]):
        raise AgentError("MODEL_KEY_MISSING")
    name = value["model_name"]
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", name):
        raise AgentError("MODEL_NAME_INVALID")
    reviewer_model = value["reviewer_model"]
    if not isinstance(reviewer_model, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", reviewer_model or "x"):
        raise AgentError("MODEL_NAME_INVALID")
    proxy = value["model_proxy"]
    if not isinstance(proxy, str) or len(proxy) > 2048:
        raise AgentError("MODEL_PROXY_INVALID")
    if proxy:
        try:
            parsed = urlsplit(proxy)
            if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.path not in ("", "/") or parsed.fragment or parsed.query:
                raise ValueError()
        except ValueError:
            raise AgentError("MODEL_PROXY_INVALID") from None
    gateway = value["model_gateway_url"]
    if not isinstance(gateway, str) or len(gateway) > 2048:
        raise AgentError("MODEL_GATEWAY_INVALID")
    if gateway:
        try:
            parsed = urlsplit(gateway)
            if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.fragment or parsed.query:
                raise ValueError()
        except ValueError:
            raise AgentError("MODEL_GATEWAY_INVALID") from None
        # The real key never enters the worker; model traffic goes through the
        # runtime gateway with the per-run token as the credential.
        os.environ["FINRUN_MODEL_GATEWAY_URL"] = gateway
    else:
        os.environ.pop("FINRUN_MODEL_GATEWAY_URL", None)
    return AgentBootstrap(control, value["model_key"], name, checkpoint_dsn(value["checkpoint_dsn"]), proxy, reviewer_model)


class ControlClient:
    def __init__(self, bootstrap: Bootstrap):
        self._bootstrap = bootstrap

    def _call(self, action: str, payload: dict) -> dict:
        if action not in {"permit", "fetch", "metrics", "tool", "model_begin", "model_finish", "model_error", "propose"}:
            raise AgentError("CONTROL_ACTION_INVALID")
        bootstrap = self._bootstrap
        origin = urlsplit(bootstrap.go_url)
        connection_type = http.client.HTTPSConnection if origin.scheme == "https" else http.client.HTTPConnection
        timeout = {"fetch": 300, "metrics": 45, "tool": 45, "propose": 60}.get(action, 15)
        connection = connection_type(origin.hostname, origin.port, timeout=timeout)
        try:
            path = f"/internal/v2/attempts/{bootstrap.attempt_id}/actions/{action}"
            connection.request("POST", path, body=canonical(payload), headers={
                "Content-Type": "application/json", "Accept": "application/json", "Connection": "close",
                "Authorization": "Bearer " + bootstrap.attempt_token, "X-FinRun-Epoch": str(bootstrap.epoch)})
            response = connection.getresponse()
            if not 200 <= response.status < 300:
                # A fixed control signal is recognized only for permit and
                # only after an exact bounded-body match. Arbitrary 409s and
                # failures from model/result actions remain ordinary errors.
                error_body = response.read(129)
                if (action == "permit" and response.status == 409 and len(error_body) <= 128
                        and error_body.strip() == b"STEP_PAUSE_REQUESTED"):
                    raise PauseRequested()
                raise AgentError("CONTROL_REJECTED")
            if response.getheader("Content-Type", "").split(";", 1)[0].strip().lower() != "application/json":
                raise AgentError("CONTROL_CONTENT_TYPE")
            raw = response.read(MAX_REPLY + 1)
            if len(raw) > MAX_REPLY:
                raise AgentError("CONTROL_REPLY_LIMIT")
            return strict_object(raw.decode("utf-8"))
        except AgentError:
            raise
        except (ValueError, UnicodeError, OSError, http.client.HTTPException):
            raise AgentError("CONTROL_TRANSPORT_UNKNOWN") from None
        finally:
            connection.close()

    async def call(self, action: str, payload: dict) -> dict:
        return await asyncio.to_thread(self._call, action, payload)


async def agent_main(bootstrap: AgentBootstrap) -> dict:
    from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
    from .workflow import AttemptContext, WorkflowPaused, build_graph, run_workflow
    # Only the SDK's model traffic uses this process-local proxy. Go callbacks
    # use direct http.client connections and never read environment proxies.
    if bootstrap.model_proxy:
        os.environ["HTTP_PROXY"] = bootstrap.model_proxy
        os.environ["HTTPS_PROXY"] = bootstrap.model_proxy
    os.environ["LANGSMITH_TRACING"] = "false"
    model = build_model(ModelConfig(bootstrap.model_key, bootstrap.model_name))
    try:
        async with AsyncPostgresSaver.from_conn_string(bootstrap.checkpoint_dsn) as saver:
            # setup is intentionally a distinct migration-admin command. The
            # normal Worker role has DML privileges, not CREATE or app writes.
            context = AttemptContext(ControlClient(bootstrap.control), model)
            try:
                state = await run_workflow(build_graph(saver), context, bootstrap.control.run_id)
            except WorkflowPaused as paused:
                summary = paused.checkpoint
                return {"protocol_version": 1, "run_id": bootstrap.control.run_id, "attempt_id": bootstrap.control.attempt_id,
                        "status": "paused", "snapshot_id": summary.get("snapshot_id") or "",
                        "snapshot_hash": summary.get("snapshot_hash") or "", "metrics_ref": summary.get("metrics_ref") or ""}
        return {"protocol_version": 1, "run_id": bootstrap.control.run_id, "attempt_id": bootstrap.control.attempt_id,
                "status": "candidate_submitted", "snapshot_id": state["snapshot_id"],
                "snapshot_hash": state["snapshot_hash"], "metrics_ref": state["metrics_ref"]}
    finally:
        await model.close()


async def checkpoint_command(command: str, value: dict) -> dict:
    from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
    dsn = checkpoint_dsn(value.get("checkpoint_dsn"))
    if command == "checkpoint.setup":
        if set(value) != {"checkpoint_dsn"}:
            raise AgentError("CHECKPOINT_COMMAND_INPUT")
        async with AsyncPostgresSaver.from_conn_string(dsn) as saver:
            await saver.setup()
        return {"setup": True}
    if command == "checkpoint.inspect":
        from .workflow import build_graph, summarize_checkpoint
        if set(value) != {"checkpoint_dsn", "run_id"} or not isinstance(value["run_id"], str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", value["run_id"]):
            raise AgentError("CHECKPOINT_COMMAND_INPUT")
        import psycopg
        from psycopg.rows import dict_row
        async with await psycopg.AsyncConnection.connect(dsn, autocommit=True, prepare_threshold=0, row_factory=dict_row) as conn:
            await conn.execute("SET default_transaction_read_only=on")
            state = await build_graph(AsyncPostgresSaver(conn)).aget_state({"configurable": {"thread_id": value["run_id"]}})
        return summarize_checkpoint(state, value["run_id"])
    raise AgentError("CHECKPOINT_COMMAND_UNKNOWN")


def main() -> int:
    try:
        value = read_frame(sys.stdin.buffer)
        if len(sys.argv) == 2 and sys.argv[1].startswith("checkpoint."):
            result = asyncio.run(checkpoint_command(sys.argv[1], value))
        elif len(sys.argv) == 1:
            result = asyncio.run(agent_main(validate_agent_bootstrap(value)))
        else:
            raise AgentError("WORKER_COMMAND_INVALID")
        sys.stdout.write(json.dumps(result, separators=(",", ":"), ensure_ascii=True) + "\n")
        sys.stdout.flush()
        return 0
    except (AgentError, WorkerError) as exc:
        sys.stderr.write(json.dumps({"component": "worker", "error_code": exc.code}) + "\n")
        return 1
    except Exception:
        sys.stderr.write('{"component":"worker","error_code":"AGENT_INTERNAL"}\n')
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
