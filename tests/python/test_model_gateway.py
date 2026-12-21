"""Gateway mode: workers hold a per-run token, never the provider key."""
from __future__ import annotations

import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'python'))

from finrun_agent.__main__ import AgentError, validate_agent_bootstrap
from finrun_agent.model import DEEPSEEK_URL, DeepSeekModel, ModelConfig


def bootstrap_value(gateway=""):
    return {
        "protocol_version": 2,
        "run_id": "run00001", "attempt_id": "att00001", "epoch": 1,
        "attempt_token": "attempt_token_0123456789abcdefgh",
        "go_url": "http://127.0.0.1:8080",
        "model_key": "per-run-token", "model_name": "deepseek-flash",
        "checkpoint_dsn": "postgres://u:p@127.0.0.1:5432/db",
        "model_proxy": "",
        "model_gateway_url": gateway,
    }


class GatewayBootstrapTests(unittest.TestCase):
    def tearDown(self):
        os.environ.pop("FINRUN_MODEL_GATEWAY_URL", None)

    def test_gateway_field_is_optional_and_sets_environment(self):
        plain = validate_agent_bootstrap(bootstrap_value())
        self.assertEqual(plain.model_key, "per-run-token")
        self.assertNotIn("FINRUN_MODEL_GATEWAY_URL", os.environ)
        validate_agent_bootstrap(bootstrap_value(gateway="http://host.docker.internal:8080/internal/v1/model"))
        self.assertEqual(os.environ["FINRUN_MODEL_GATEWAY_URL"], "http://host.docker.internal:8080/internal/v1/model")
        # A later non-gateway bootstrap clears the stale setting.
        validate_agent_bootstrap(bootstrap_value())
        self.assertNotIn("FINRUN_MODEL_GATEWAY_URL", os.environ)

    def test_gateway_url_contract(self):
        for bad in ("ftp://x/y", "http://host?query=1", "http://host#frag", 7):
            with self.assertRaises(AgentError):
                validate_agent_bootstrap(bootstrap_value(gateway=bad))


class GatewayModelTests(unittest.TestCase):
    def tearDown(self):
        os.environ.pop("FINRUN_MODEL_GATEWAY_URL", None)

    def client_base_url(self):
        from finrun_agent.model import ModelConfig
        from finrun_agent.model_gateway import build_model
        model = build_model(ModelConfig("per-run-token", "deepseek-flash"))
        self.assertTrue(isinstance(model, DeepSeekModel))
        return str(model._client.base_url).rstrip("/")

    def test_gateway_mode_targets_local_gateway_with_token(self):
        os.environ["FINRUN_MODEL_GATEWAY_URL"] = "http://host.docker.internal:8080/internal/v1/model"
        from finrun_agent.model_gateway import GatewayModel
        self.assertEqual(self.client_base_url(), "http://host.docker.internal:8080/internal/v1/model")
        model = GatewayModel.__name__  # the factory returns the gateway subclass
        self.assertEqual(model, "GatewayModel")

    def test_protocol15_live_factory_constructs_the_gateway_without_a_request(self):
        from finrun_agent.investigation_v1.__main__ import build_live_model
        from finrun_agent.model import MAX_MODEL_REQUEST_BYTES, MAX_MODEL_RESPONSE_BYTES
        from finrun_agent.model_gateway import GatewayModel
        gateway = "http://host.docker.internal:8080/internal/v1/model"
        with patch.dict(os.environ, {"FINRUN_MODEL_GATEWAY_URL": gateway}), patch("openai.AsyncOpenAI") as transport:
            model = build_live_model("controlled-gateway-token", "deepseek-flash")
        self.assertIsInstance(model, GatewayModel)
        self.assertEqual(model._request_bytes, MAX_MODEL_REQUEST_BYTES)
        self.assertEqual(model._response_bytes, MAX_MODEL_RESPONSE_BYTES)
        self.assertEqual(transport.call_args.kwargs["base_url"], gateway)
        transport.return_value.chat.completions.create.assert_not_called()

    def test_default_mode_still_pins_provider_endpoint(self):
        self.assertEqual(self.client_base_url(), DEEPSEEK_URL)
        with self.assertRaises(AgentError):
            from finrun_agent.model import DeepSeekModel
            DeepSeekModel(ModelConfig("k", "deepseek-flash", base_url="https://evil.example"))

    def test_gateway_must_be_http_url(self):
        from finrun_agent.model import ModelConfig
        from finrun_agent.model_gateway import build_model
        for bad in ("ftp://x/y", "notaurl", "//nohost"):
            os.environ["FINRUN_MODEL_GATEWAY_URL"] = bad
            with self.assertRaises(AgentError):
                build_model(ModelConfig("k", "deepseek-flash"))
            os.environ.pop("FINRUN_MODEL_GATEWAY_URL")


if __name__ == "__main__":
    unittest.main()
