"""A0 candidate contracts; never asserts the new runtime is implemented."""
from __future__ import annotations

import copy
import ast
import json
from pathlib import Path
import unittest
import re

try:
    from jsonschema import Draft202012Validator
except ImportError:
    Draft202012Validator = None

ROOT = Path(__file__).resolve().parents[2]
DRAFT = ROOT / 'contracts/drafts/agent-research-v2'


class EvaluationMatrixTests(unittest.TestCase):
    def test_existing_test_links_resolve_to_actual_test_functions(self):
        matrix = json.loads((DRAFT / 'evaluation-matrix.json').read_text(encoding='utf-8'))
        seen = set()
        for case in matrix['cases']:
            with self.subTest(case=case['case_id']):
                self.assertNotIn(case['case_id'], seen)
                seen.add(case['case_id'])
                link = case['existing_test']
                if link is None:
                    self.assertEqual(case['a0_status'], 'not_implemented')
                    continue
                if link.startswith('internal/'):
                    path, name = link.split(':')
                    self.assertRegex((ROOT / path).read_text(encoding='utf-8'), r'func\s+' + re.escape(name) + r'\(')
                else:
                    module, classname, method = link.split('.')
                    tree = ast.parse((ROOT / 'tests/python' / (module + '.py')).read_text(encoding='utf-8'))
                    classes = [node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == classname]
                    self.assertEqual(len(classes), 1)
                    self.assertTrue(any(isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == method for node in classes[0].body))


@unittest.skipIf(Draft202012Validator is None, 'Optional development dependency jsonschema is unavailable')
class ResearchDraftContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema = json.loads((DRAFT / 'research.schema.json').read_text(encoding='utf-8'))
        cls.validator = Draft202012Validator(cls.schema)

    def example(self, name):
        return json.loads((DRAFT / (name + '.synthetic.json')).read_text(encoding='utf-8'))

    def test_four_candidate_documents_have_valid_structure(self):
        Draft202012Validator.check_schema(self.schema)
        for name in ('plan', 'findings', 'review', 'report'):
            with self.subTest(document=name):
                self.validator.validate(self.example(name))

    def test_hypotheses_and_unknown_properties_are_rejected_at_each_level(self):
        for name in ('plan', 'findings', 'review', 'report'):
            for field, value in (('hypotheses', []), ('hypotheses', ['unproven cause']), ('owner', 'other-user')):
                example = self.example(name)
                example[field] = value
                with self.subTest(document=name, field=field, value=value):
                    self.assertFalse(self.validator.is_valid(example))
        example = self.example('report')
        example['findings']['hypotheses'] = ['unproven cause']
        self.assertFalse(self.validator.is_valid(example))

    def test_facts_cannot_supply_independent_numbers_or_currency(self):
        for field, value in (('value_decimal', '999'), ('currency', 'USD'), ('period_end', '2020-01-01')):
            example = self.example('findings')
            example['facts'][0][field] = value
            with self.subTest(field=field):
                self.assertFalse(self.validator.is_valid(example))

    def test_hypothesis_is_not_an_interpretation_type(self):
        example = self.example('findings')
        example['interpretations'][0]['kind'] = 'hypothesis'
        self.assertFalse(self.validator.is_valid(example))

    def test_plan_cannot_enable_network_execution_or_arbitrary_commands(self):
        for name in ('web_search', 'python', 'sql', 'shell'):
            example = self.example('plan')
            example['tool_intents'][0]['tool'] = name
            with self.subTest(tool=name):
                self.assertFalse(self.validator.is_valid(example))
        example = self.example('plan')
        example['tool_intents'][0]['url'] = 'https://example.invalid'
        self.assertFalse(self.validator.is_valid(example))

    def test_budget_cannot_expand_or_redistribute_reserved_slots(self):
        for field, value in (('max_sends', 7), ('max_active_seconds', 601), ('repair_reserve', 3), ('planner', 2)):
            example = self.example('plan')
            example['budget'][field] = value
            with self.subTest(field=field):
                self.assertFalse(self.validator.is_valid(example))

    def test_plan_and_claims_are_bounded_and_require_references(self):
        example = self.example('plan')
        example['tool_intents'] *= 5
        self.assertFalse(self.validator.is_valid(example))
        example = self.example('findings')
        example['facts'] *= 13
        self.assertFalse(self.validator.is_valid(example))
        for field in ('metric_refs', 'evidence_refs'):
            example = self.example('findings')
            example['facts'][0][field] = []
            self.assertFalse(self.validator.is_valid(example))
        example = self.example('findings')
        example['interpretations'][0]['supports_claim_ids'] = []
        self.assertFalse(self.validator.is_valid(example))

    def test_verification_questions_need_explicit_missing_evidence(self):
        example = self.example('findings')
        example['verification_questions'][0]['missing_evidence'] = []
        self.assertFalse(self.validator.is_valid(example))

    def test_writer_cannot_self_publish_or_insert_unchecked_summary(self):
        for field, value in (('status', 'published'), ('formal_report', True), ('summary', 'invented amount')):
            example = self.example('report')
            example[field] = value
            with self.subTest(field=field):
                self.assertFalse(self.validator.is_valid(example))

    def test_schema_alone_does_not_verify_binding_references_or_prose(self):
        # Deliberate boundary example: structurally valid is not safe to publish.
        # A1 must add contextual/semantic validation; A0 does not pretend it exists.
        example = copy.deepcopy(self.example('report'))
        example['findings']['binding']['input_hash'] = 'c' * 64
        example['sections'][0]['claim_ids'] = ['nonexistent']
        example['findings']['interpretations'][0]['text'] = '未经证实的经营原因占位文本'
        self.validator.validate(example)


if __name__ == '__main__':
    unittest.main()
