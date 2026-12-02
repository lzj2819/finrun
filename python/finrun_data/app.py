"""Trusted internal API: authentication, instance generation and bounded inputs."""

from __future__ import annotations

import hmac
import json
import os
from contextlib import asynccontextmanager
from typing import Annotated, Callable, Literal

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr

from .operations import ID_PATTERN, OperationError, OperationManager, Provider, SCHEMA_VERSION

MAX_REQUEST_BYTES = 8192


class OperationInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    operation_id: Annotated[StrictStr, Field(pattern=ID_PATTERN)]
    kind: Literal["company", "discover", "bundle", "check_version", "history_bundle", "history_analysis_bundle", "history_identity"]
    payload: dict
    timeout_seconds: Annotated[StrictInt, Field(ge=1, le=120)] = 120


class AckInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    receipt_sha256: Annotated[StrictStr, Field(pattern=r"^[a-f0-9]{64}$")]


def _default_provider() -> Provider:
    from .sources import FinanceProvider
    return FinanceProvider()


def _unique_object(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate object key")
        result[key] = value
    return result


class InputBoundary:
    """Read a bounded body before Starlette JSON parsing or Pydantic allocation."""
    def __init__(self, app, manager: OperationManager, token: str) -> None:
        self.app, self.manager, self.token = app, manager, token.encode("ascii")

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path = scope.get("path", "")
        if path == "/healthz" and scope["method"] == "GET":
            await self.app(scope, receive, send)
            return
        headers = {name.lower(): value for name, value in scope.get("headers", [])}
        token = headers.get(b"x-finrun-token", b"")
        if len(token) > 1024 or not hmac.compare_digest(token, self.token):
            await self.error(scope, receive, send, 401, "UNAUTHORIZED", "Valid internal service token required")
            return
        if headers.get(b"x-finrun-instance", b"") != self.manager.instance_id.encode("ascii"):
            await self.error(scope, receive, send, 409, "INSTANCE_MISMATCH", "Data service instance has changed")
            return
        if scope["method"] == "POST":
            length = headers.get(b"content-length")
            if length is not None:
                try:
                    if int(length) < 0 or int(length) > MAX_REQUEST_BYTES:
                        raise ValueError
                except ValueError:
                    await self.error(scope, receive, send, 413, "REQUEST_TOO_LARGE", "Request byte limit exceeded")
                    return
            body = bytearray()
            while True:
                message = await receive()
                if message["type"] == "http.disconnect":
                    return
                chunk = message.get("body", b"")
                if len(body) + len(chunk) > MAX_REQUEST_BYTES:
                    await self.error(scope, receive, send, 413, "REQUEST_TOO_LARGE", "Request byte limit exceeded")
                    return
                body.extend(chunk)
                if not message.get("more_body", False):
                    break
            try:
                def reject_constant(_: str):
                    raise ValueError("Nonfinite JSON value")
                json.loads(body.decode("utf-8"), object_pairs_hook=_unique_object, parse_constant=reject_constant)
            except (ValueError, UnicodeError, RecursionError):
                await self.error(scope, receive, send, 422, "INVALID_JSON", "Expected unique-key finite UTF-8 JSON")
                return
            replayed = False
            original_receive = receive
            async def replay():
                nonlocal replayed
                if not replayed:
                    replayed = True
                    return {"type": "http.request", "body": bytes(body), "more_body": False}
                return await original_receive()
            receive = replay
        await self.app(scope, receive, send)

    async def error(self, scope, receive, send, status: int, code: str, message: str) -> None:
        body = {"schema_version": SCHEMA_VERSION, "instance_id": self.manager.instance_id,
                "error": {"code": code, "message": message}, "exit_confirmed": False}
        await JSONResponse(body, status_code=status)(scope, receive, send)


def create_app(*, token: str | None = None, provider_factory: Callable[[], Provider] | None = None,
               manager: OperationManager | None = None) -> FastAPI:
    # Explicit constructor token is a test injection; production reads only this
    # service credential, never model keys, env files or arbitrary config files.
    configured = token if token is not None else os.environ.get("FINRUN_DATA_TOKEN", "")
    if not isinstance(configured, str) or not 32 <= len(configured) <= 512 or not configured.isascii() or any(c.isspace() for c in configured):
        raise RuntimeError("FINRUN_DATA_TOKEN must be configured as a 32..512 character ASCII service credential")
    owned = manager or OperationManager(provider_factory or _default_provider)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        yield
        # shutdown false is deliberately not translated to exit proof; process
        # container exit must be independently confirmed by Go after restart.
        await owned.shutdown()

    app = FastAPI(title="FinRun trusted finance-data", version=SCHEMA_VERSION,
                  docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.operations = owned
    app.add_middleware(InputBoundary, manager=owned, token=configured)

    @app.exception_handler(OperationError)
    async def operation_error(_: Request, exc: OperationError):
        return JSONResponse({"schema_version": SCHEMA_VERSION, "instance_id": owned.instance_id,
                             "error": {"code": exc.code, "message": exc.message}, "exit_confirmed": False},
                            status_code=exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_: Request, __: RequestValidationError):
        return JSONResponse({"schema_version": SCHEMA_VERSION, "instance_id": owned.instance_id,
                             "error": {"code": "INVALID_INPUT", "message": "Request does not match the operation schema"},
                             "exit_confirmed": False}, status_code=422)

    @app.exception_handler(Exception)
    async def unexpected_error(_: Request, __: Exception):
        return JSONResponse({"schema_version": SCHEMA_VERSION, "instance_id": owned.instance_id,
                             "error": {"code": "INTERNAL_ERROR", "message": "Internal operation handling failed"},
                             "exit_confirmed": False}, status_code=500)

    @app.get("/healthz")
    async def health():
        return {"schema_version": SCHEMA_VERSION, "instance_id": owned.instance_id}

    @app.post("/v1/operations")
    async def submit(body: OperationInput):
        value, created = owned.submit(body.operation_id, body.kind, body.payload, body.timeout_seconds)
        return JSONResponse(value, status_code=202 if created else 200)

    @app.get("/v1/operations/{operation_id}")
    async def status(operation_id: str):
        return owned.get(operation_id)

    @app.delete("/v1/operations/{operation_id}")
    async def cancel(operation_id: str):
        value = await owned.cancel(operation_id)
        return JSONResponse(value, status_code=200 if value["exit_confirmed"] else 202)

    @app.post("/v1/operations/{operation_id}/ack")
    async def acknowledge(operation_id: str, body: AckInput):
        return owned.acknowledge(operation_id, body.receipt_sha256)

    return app
