"""Versioned report-profile registry: required slots stay a fixed contract."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'python'))

from finrun_agent.research_v28.profile import (ACTIVE_PROFILE_VERSION, PROFILES, REQUIRED, SLOTS,
                                               controlled_plan, profile_for, validate_profile)
from finrun_agent.research_v28.tools import ResearchToolSession

ROOT = Path(__file__).resolve().parents[2]


def session():
    data = json.loads((ROOT / 'contracts/fixtures/research-2.8-live-regressions.json').read_text(encoding='utf-8'))
    case = data['cases']['US']
    return ResearchToolSession.from_snapshot(
        case['frozen'], snapshot_id=case['binding']['snapshot_id'], input_hash=case['binding']['input_hash'])


class ProfileRegistryTests(unittest.TestCase):
    def test_active_version_is_registered_and_declares_fixed_required_slots(self):
        self.assertIn(ACTIVE_PROFILE_VERSION, PROFILES)
        profile = profile_for(session())
        self.assertEqual(profile['profile_version'], ACTIVE_PROFILE_VERSION)
        self.assertEqual(profile['required_slots'], list(REQUIRED))
        self.assertEqual(len(REQUIRED), 5)
        self.assertTrue(set(REQUIRED) <= set(SLOTS))

    def test_every_registered_profile_builds_and_admits_the_controlled_plan(self):
        for version, builder in PROFILES.items():
            with self.subTest(version=version):
                built = {'profile_version': version, **builder(session())}
                self.assertEqual(built['required_slots'], list(REQUIRED))
                self.assertTrue(all(built['slots'][slot]['required'] for slot in REQUIRED))

    def test_controlled_plan_still_validates_against_active_profile(self):
        active = session()
        plan = controlled_plan(active)
        questions = [{'question_id': q['question_id'], 'slot_id': q['slot_id'], 'topic': q['topic'],
                      'goal_code': q['goal_code'], 'required_metric_refs': q['required_metric_refs']}
                     for q in plan['questions']]
        from finrun_agent.research_v28.contracts import Question
        validate_profile([Question.model_validate(q) for q in questions], active)


if __name__ == '__main__':
    unittest.main()
