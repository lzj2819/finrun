"""S3 reference driver: fetch/freeze -> fixed metrics -> durable candidate.

All authority and effects remain in Go. There is no model, Docker, SQL, source
adapter, shell execution, filesystem checkpoint, or retry in this process.
"""
from __future__ import annotations

from dataclasses import dataclass
import http.client
import json
import re
from typing import Any, BinaryIO, Callable
from urllib.parse import urlsplit

MAX_BOOTSTRAP = 16 * 1024
MAX_REPLY = 64 * 1024
ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,79}$")
HASH = re.compile(r"^[a-f0-9]{64}$")


class WorkerError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True, repr=False)
class Bootstrap:
    run_id: str
    attempt_id: str
    epoch: int
    attempt_token: str
    go_url: str
    protocol_version: int = 1


def _object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    value: dict[str, Any] = {}
    for key, item in pairs:
        if key in value:
            raise WorkerError("DUPLICATE_JSON_KEY")
        value[key] = item
    return value


def _json(raw: bytes) -> dict[str, Any]:
    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=_object,
                           parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
    except (ValueError, UnicodeError):
        raise WorkerError("INVALID_JSON") from None
    if not isinstance(value, dict):
        raise WorkerError("INVALID_JSON_OBJECT")
    return value


def validate_bootstrap(value: dict[str, Any]) -> Bootstrap:
    keys = {"protocol_version", "run_id", "attempt_id", "epoch", "attempt_token", "go_url"}
    if set(value) != keys or type(value["protocol_version"]) is not int or value["protocol_version"] != 1:
        raise WorkerError("INVALID_BOOTSTRAP")
    if any(not isinstance(value[key], str) or not ID.fullmatch(value[key]) for key in ("run_id", "attempt_id")):
        raise WorkerError("INVALID_BOOTSTRAP")
    if type(value["epoch"]) is not int or not 1 <= value["epoch"] <= 2**63-1:
        raise WorkerError("INVALID_BOOTSTRAP")
    token = value["attempt_token"]
    if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{32,256}", token):
        raise WorkerError("INVALID_BOOTSTRAP")
    origin = value["go_url"]
    if not isinstance(origin, str) or len(origin) > 320:
        raise WorkerError("INVALID_BOOTSTRAP")
    try:
        url = urlsplit(origin)
        if (url.scheme not in ("http", "https") or not url.hostname or url.username is not None
                or url.password is not None or url.path not in ("", "/") or url.query or url.fragment
                or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]{0,252}", url.hostname)
                or url.port is None or not 1 <= url.port <= 65535):
            raise ValueError()
    except ValueError:
        raise WorkerError("INVALID_BOOTSTRAP") from None
    return Bootstrap(value["run_id"], value["attempt_id"], value["epoch"], token, origin.rstrip("/"))


def read_bootstrap(stream: BinaryIO) -> Bootstrap:
    # One bounded newline frame: no dependency on closing Docker stdin.
    raw = stream.readline(MAX_BOOTSTRAP + 1)
    if len(raw) > MAX_BOOTSTRAP or not raw.endswith(b"\n"):
        raise WorkerError("BOOTSTRAP_FRAME")
    return validate_bootstrap(_json(raw))


def post(bootstrap: Bootstrap, step: str, payload: dict[str, Any]) -> dict[str, Any]:
    timeouts = {"fetch": 300, "metrics": 45, "candidate": 15}
    if step not in timeouts:
        raise WorkerError("INVALID_STEP")
    origin = urlsplit(bootstrap.go_url)
    connection_type = http.client.HTTPSConnection if origin.scheme == "https" else http.client.HTTPConnection
    connection = connection_type(origin.hostname, origin.port, timeout=timeouts[step])
    try:
        # Direct HTTP connection: no environment proxy, redirects, or automatic retry.
        path = f"/internal/v1/attempts/{bootstrap.attempt_id}/steps/{step}"
        body = json.dumps(payload, ensure_ascii=True, separators=(",", ":")).encode("ascii")
        connection.request("POST", path, body=body, headers={
            "Content-Type": "application/json", "Accept": "application/json",
            "Authorization": "Bearer " + bootstrap.attempt_token,
            "X-FinRun-Epoch": str(bootstrap.epoch), "Connection": "close",
        })
        response = connection.getresponse()
        if not 200 <= response.status < 300:
            raise WorkerError("STEP_REJECTED")
        if response.getheader("Content-Type", "").split(";", 1)[0].strip().lower() != "application/json":
            raise WorkerError("STEP_CONTENT_TYPE")
        raw = response.read(MAX_REPLY + 1)
        if len(raw) > MAX_REPLY:
            raise WorkerError("STEP_REPLY_LIMIT")
        return _json(raw)
    except WorkerError:
        raise
    except (OSError, http.client.HTTPException, ValueError):
        raise WorkerError("STEP_TRANSPORT") from None
    finally:
        connection.close()


def run(bootstrap: Bootstrap,
        sender: Callable[[Bootstrap, str, dict[str, Any]], dict[str, Any]] = post) -> dict[str, Any]:
    frozen = sender(bootstrap, "fetch", {})
    if (set(frozen) != {"snapshot_id", "snapshot_hash"}
            or not isinstance(frozen["snapshot_id"], str) or not ID.fullmatch(frozen["snapshot_id"])
            or not isinstance(frozen["snapshot_hash"], str) or not HASH.fullmatch(frozen["snapshot_hash"])):
        raise WorkerError("FETCH_CONTRACT")
    computed = sender(bootstrap, "metrics", {})
    if (set(computed) != {"metrics_ref"} or not isinstance(computed["metrics_ref"], str)
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_./:-]{0,255}", computed["metrics_ref"])):
        raise WorkerError("METRICS_CONTRACT")
    candidate = {**frozen, **computed}
    accepted = sender(bootstrap, "candidate", candidate)
    if accepted != {"accepted": True} or type(accepted["accepted"]) is not bool:
        raise WorkerError("CANDIDATE_CONTRACT")
    return {"protocol_version": 1, "run_id": bootstrap.run_id, "attempt_id": bootstrap.attempt_id,
            "status": "candidate_submitted", **candidate}
