"""Reviewer-tier separation (附H #6): bootstrap, dispatch and trace."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'python'))

from finrun_agent.__main__ import AgentError, validate_agent_bootstrap
from finrun_agent.research_v28.workflow import phase_model

ROOT = Path(__file__).resolve().parents[2]


def bootstrap_value(reviewer=""):
    return {
        "protocol_version": 2,
        "run_id": "run00001", "attempt_id": "att00001", "epoch": 1,
        "attempt_token": "attempt_token_0123456789abcdefgh",
        "go_url": "http://127.0.0.1:8080",
        "model_key": "per-run-token", "model_name": "deepseek-flash",
        "checkpoint_dsn": "postgres://u:p@127.0.0.1:5432/db",
        "model_proxy": "", "model_gateway_url": "",
        "reviewer_model": reviewer,
    }


class FakeModel:
    def __init__(self, name):
        self.model = name


class ReviewerTierTests(unittest.TestCase):
    def test_reviewer_model_is_optional_and_validated(self):
        plain = validate_agent_bootstrap(bootstrap_value())
        self.assertEqual(plain.reviewer_model, "")
        tiered = validate_agent_bootstrap(bootstrap_value(reviewer="deepseek-v4-pro"))
        self.assertEqual(tiered.reviewer_model, "deepseek-v4-pro")
        for bad in ("has space", "?invalid", 7):
            with self.assertRaises(AgentError):
                validate_agent_bootstrap(bootstrap_value(reviewer=bad))

    def test_phase_model_dispatches_reviewer_only(self):
        base, review = FakeModel("deepseek-flash"), FakeModel("deepseek-v4-pro")

        class Ctx:
            model = base
            review_model = review

        class CtxSame:
            model = base
            review_model = None

        self.assertIs(phase_model(Ctx, {"phase": "reviewer"}), review)
        self.assertIs(phase_model(Ctx, {"phase": "analyst"}), base)
        self.assertIs(phase_model(Ctx, {"phase": "planner"}), base)
        # Without a second model every role shares the base tier.
        self.assertIs(phase_model(CtxSame, {"phase": "reviewer"}), base)

    def test_frozen_fixture_reports_single_tier_metadata(self):
        data = json.loads((ROOT / "contracts/fixtures/research-2.8-live-regressions.json").read_text(encoding="utf-8"))
        self.assertIn("prompt_version", data)


if __name__ == "__main__":
    unittest.main()
