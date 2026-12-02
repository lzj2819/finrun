"""Gateway-mode model construction without touching the frozen model module.

The runtime gateway (ADR-0024) keeps the real provider key outside workers.
When FINRUN_MODEL_GATEWAY_URL is set by the validated bootstrap, the worker
credential is a per-run token and the model client targets the local gateway;
the request/response contract, validation and error mapping are inherited
unchanged from DeepSeekModel.
"""
from __future__ import annotations

import os
from urllib.parse import urlsplit

from .model import AgentError, DeepSeekModel, ModelConfig

GATEWAY_ENV = "FINRUN_MODEL_GATEWAY_URL"


class GatewayModel(DeepSeekModel):
    """DeepSeekModel pointed at the local gateway with a per-run token.

    The parent constructor validates capacities and the pinned provider
    endpoint; only the transport client is rebound to the gateway URL.
    """

    def __init__(self, config: ModelConfig, gateway_url: str):
        super().__init__(config)
        from openai import AsyncOpenAI
        self._client = AsyncOpenAI(api_key=config.api_key, base_url=gateway_url,
                                   max_retries=0, timeout=config.timeout_seconds)


def gateway_url() -> str:
    return os.environ.get(GATEWAY_ENV, "").strip()


def build_model(config: ModelConfig) -> DeepSeekModel:
    """Return the live model client for this process: gateway mode when the
    bootstrap set the gateway URL, the direct provider otherwise."""
    url = gateway_url()
    if not url:
        return DeepSeekModel(config)
    parsed = urlsplit(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise AgentError("MODEL_ENDPOINT_UNSUPPORTED")
    return GatewayModel(config, url)
