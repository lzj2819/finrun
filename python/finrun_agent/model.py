"""Public async SDK boundary. Credentials and client objects never enter state."""
from __future__ import annotations

from dataclasses import dataclass
import json
from typing import Any

MODEL_TIMEOUT_SECONDS = 45
MAX_MODEL_JSON_BYTES = 128 * 1024
MAX_MODEL_REQUEST_BYTES = 512 * 1024
MAX_MODEL_RESPONSE_BYTES = 2 * 1024 * 1024
DEFAULT_MODEL = "deepseek-flash"
DEEPSEEK_URL = "https://api.deepseek.com"


class AgentError(Exception):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


class PauseRequested(AgentError):
    """Only an authenticated permit boundary can produce this control signal."""

    def __init__(self):
        super().__init__("STEP_PAUSE_REQUESTED")


def canonical(value: Any) -> bytes:
    try:
        return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (TypeError, ValueError):
        raise AgentError("MODEL_JSON_INVALID") from None


def strict_object(raw: str, *, max_bytes: int = MAX_MODEL_JSON_BYTES) -> dict:
    def object_pairs(pairs):
        value = {}
        for key, item in pairs:
            if key in value:
                raise ValueError("duplicate key")
            value[key] = item
        return value

    if not isinstance(raw, str) or len(raw.encode("utf-8")) > max_bytes:
        raise AgentError("MODEL_OUTPUT_LIMIT")
    try:
        value = json.loads(raw, object_pairs_hook=object_pairs,
                           parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
    except (ValueError, UnicodeError):
        raise AgentError("MODEL_OUTPUT_JSON") from None
    if not isinstance(value, dict):
        raise AgentError("MODEL_OUTPUT_OBJECT")
    return value


@dataclass(frozen=True, repr=False)
class ModelConfig:
    api_key: str
    model: str = DEFAULT_MODEL
    base_url: str = DEEPSEEK_URL
    request_bytes: int = MAX_MODEL_JSON_BYTES
    response_bytes: int = MAX_MODEL_JSON_BYTES
    timeout_seconds: int = MODEL_TIMEOUT_SECONDS


class DeepSeekModel:
    """One SDK invocation equals one caller-reserved model send; no retries."""

    def __init__(self, config: ModelConfig):
        if not config.api_key or not config.api_key.strip():
            raise AgentError("MODEL_KEY_MISSING")
        if config.base_url.rstrip("/") != DEEPSEEK_URL:
            raise AgentError("MODEL_ENDPOINT_UNSUPPORTED")
        from openai import AsyncOpenAI
        self.model = config.model
        if (type(config.request_bytes) is not int or not 1 <= config.request_bytes <= MAX_MODEL_REQUEST_BYTES
                or type(config.response_bytes) is not int or not 1 <= config.response_bytes <= MAX_MODEL_RESPONSE_BYTES
                or type(config.timeout_seconds) is not int or not 1 <= config.timeout_seconds <= 180):
            raise AgentError('MODEL_CAPACITY_INVALID')
        self._request_bytes, self._response_bytes = config.request_bytes, config.response_bytes
        self._client = AsyncOpenAI(api_key=config.api_key, base_url=DEEPSEEK_URL,
                                   max_retries=0, timeout=config.timeout_seconds)

    async def complete(self, request: dict) -> dict:
        import openai
        if request.get("model") != self.model or request.get("stream") is not False:
            raise AgentError("MODEL_REQUEST_CONTRACT")
        if len(canonical(request)) > self._request_bytes:
            raise AgentError("MODEL_INPUT_LIMIT")
        try:
            completion = await self._client.chat.completions.create(**request)
        except openai.AuthenticationError:
            raise AgentError("MODEL_AUTHENTICATION") from None
        except openai.PermissionDeniedError:
            raise AgentError("MODEL_PERMISSION") from None
        except openai.RateLimitError:
            raise AgentError("MODEL_RATE_LIMIT") from None
        except openai.APITimeoutError:
            raise AgentError("MODEL_TIMEOUT_UNKNOWN") from None
        except openai.APIConnectionError:
            raise AgentError("MODEL_TRANSPORT_UNKNOWN") from None
        except openai.APIStatusError as exc:
            raise AgentError("MODEL_ACCOUNT" if exc.status_code == 402 else "MODEL_SERVICE") from None
        except Exception:
            raise AgentError("MODEL_SDK_INTERNAL") from None
        if len(completion.choices) != 1:
            raise AgentError("MODEL_CHOICE_COUNT")
        choice = completion.choices[0]
        dumped = choice.message.model_dump(mode="json", exclude_none=True)
        message = {"role": "assistant", "content": dumped.get("content")}
        if dumped.get("tool_calls"):
            normalized = []
            calls = dumped["tool_calls"]
            if not isinstance(calls, list):
                raise AgentError("MODEL_TOOL_CALL_CONTRACT")
            for call in calls:
                if not isinstance(call, dict) or not isinstance(call.get("function"), dict):
                    raise AgentError("MODEL_TOOL_CALL_CONTRACT")
                function = call["function"]
                # SDK/provider extras such as a streamed call's index are
                # transport metadata. Business arguments remain byte-for-byte
                # unchanged and are strictly validated before any execution.
                normalized.append({"id": call.get("id"), "type": call.get("type"),
                                   "function": {"name": function.get("name"), "arguments": function.get("arguments")}})
            message["tool_calls"] = normalized
        result = {"model": completion.model, "message": message,
                  "usage": None if completion.usage is None else completion.usage.model_dump(mode="json"),
                  "finish_reason": choice.finish_reason}
        if len(canonical(result)) > self._response_bytes:
            raise AgentError("MODEL_OUTPUT_LIMIT")
        return result

    async def close(self) -> None:
        await self._client.close()
