"""Reading 4.0: typed claims and hash-bound source evidence, all offline."""
from __future__ import annotations

import asyncio
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'python'), str(ROOT / 'scripts'), str(ROOT / 'tests/python')]

from build_research28_fixtures import build, FROZEN
from finrun_agent.model import AgentError
from finrun_agent.research_validation import document_hash
from finrun_agent.research_v28.reading import validate_reading
from finrun_agent.research_v28.markdown import reading_markdown, bundle


def controlled_registry(data):
    """Explicit synthetic metadata for contract tests, not supplier evidence."""
    records = {}
    for period in data['periods']:
        for field in period['fields'].values():
            ref = field.get('source_ref')
            if not ref:
                continue
            records[ref] = {'sha256': ref, 'provider': 'controlled', 'kind': 'contract_fixture',
                'request': {'method': 'GET', 'url': 'https://example.invalid/source/' + ref},
                'started_at': '2026-01-01T00:00:00Z', 'finished_at': '2026-01-01T00:00:01Z',
                'http_status': 200, 'bytes': 1}
    return records


class Reader4Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results = {m: asyncio.run(build(m, reading_version='research-reading.4.0')) for m in ('CN', 'HK', 'US')}

    @staticmethod
    def _semantics(result):
        from finrun_agent.research_v28.semantics import semantic_catalog
        session, findings = result[0], result[3]
        semantics = semantic_catalog(session._data, [f['metric_ref'] for f in findings.facts])
        fields = {row['plans'][name]['evidence_id']: value
                  for row in session._data.analysis_input['periods'] for name, value in row['fields'].items()}
        for item in semantics.values():
            for dependency, context in item['source_contexts'].items():
                context.update({k: fields[dependency][k] for k in ('source_field', 'source_ref', 'source_label', 'value_decimal') if k in fields[dependency]})
        return semantics

    def test_typed_claims_and_manifest_rebuild(self):
        for result in self.results.values():
            report = result[6]['report']
            reading = report['reading']
            self.assertEqual(reading['schema_version'], 'research-reading.4.0')
            self.assertEqual(reading['policy_version'], 'reading-policy.4.0')
            self.assertEqual(report['research']['interpreter']['schema_version'], 'research-interpret.2')
            validate_reading(report, reading, semantics=self._semantics(result))
            claims = reading['reader']['claims']
            self.assertTrue(claims)
            fact_ids = {f['fact_id'] for f in report['research']['analyst']['facts']}
            for claim in claims:
                self.assertIn(claim['claim_type'], {'fact', 'relation', 'interpretation', 'context', 'limitation'})
                self.assertTrue(set(claim['fact_ids']) <= fact_ids)
                self.assertIn('derivation', claim)
            manifest = reading['evidence_manifest']
            self.assertEqual(manifest['source_registry_hash'], document_hash({}))
            core = {k: v for k, v in manifest.items() if k != 'manifest_hash'}
            self.assertEqual(manifest['manifest_hash'], document_hash(core))
            self.assertEqual(len(manifest['entries']), len(reading['reader']['evidence']))

    def test_missing_registry_is_incomplete_and_unknown_is_not_applicable(self):
        for result in self.results.values():
            evidence = result[6]['report']['reading']['reader']['evidence']
            self.assertTrue(any(e['source_status'] == 'incomplete' for e in evidence if e['raw_value'] is not None))
            for item in evidence:
                if item['raw_value'] is None:
                    self.assertEqual(item['source_status'], 'not_applicable')
                self.assertEqual(item['source_records'], [])

    def test_controlled_complete_source_identity_and_exports(self):
        data = json.loads((FROZEN / 'CN.json').read_text(encoding='utf-8-sig'))
        data['source_registry'] = controlled_registry(data)
        result = asyncio.run(build(data=data, reading_version='research-reading.4.0'))
        report = result[6]['report']
        reading = report['reading']
        validate_reading(report, reading, semantics=self._semantics(result))
        self.assertEqual(reading['evidence_manifest']['source_registry_hash'], document_hash(data['source_registry']))
        complete = [e for e in reading['reader']['evidence'] if e['source_status'] == 'complete']
        self.assertTrue(complete)
        record = complete[0]['source_records'][0]
        self.assertEqual(record['provider'], 'controlled')
        self.assertNotIn('body_base64', record)
        self.assertNotIn('headers', record)
        markdown = result[6]['markdown']
        self.assertEqual(markdown, reading_markdown(report, reading))
        self.assertIn('controlled', markdown)
        self.assertIn('https://example.invalid/source/', markdown)
        self.assertIn('来源状态：完整', markdown)
        self.assertIn('假设（待核实）', markdown)
        self.assertEqual(bundle(report), bundle(report))

    def test_reader4_schema_and_no_floats(self):
        import jsonschema
        schema = json.loads((ROOT / 'contracts/schemas/research-reader4.schema.json').read_text(encoding='utf-8'))
        for result in self.results.values():
            jsonschema.validate(result[6]['report']['reading'], schema)

    def test_manifest_source_and_claim_tampering_fail(self):
        report = deepcopy(self.results['CN'][6]['report'])
        for target in ('manifest', 'source', 'claim'):
            changed = deepcopy(report)
            if target == 'manifest':
                changed['reading']['evidence_manifest']['entries'][0]['source_status'] = 'complete'
            elif target == 'source':
                changed['reading']['reader']['evidence'][0]['source_status'] = 'complete'
            else:
                changed['reading']['reader']['claims'][0]['claim_type'] = 'interpretation'
            with self.subTest(target=target), self.assertRaises(AgentError):
                validate_reading(changed, changed['reading'], semantics=self._semantics(self.results['CN']))

    def test_go_controlled_fixture_matches_current_offline_builder(self):
        fixture = json.loads((ROOT / 'contracts/fixtures/research-reader4-controlled.json').read_text(encoding='utf-8'))
        current = self.results['CN'][6]['report']
        self.assertEqual(fixture, current)
        self.assertEqual(fixture['metadata']['model_mode'], 'mock')
        self.assertEqual(reading_markdown(fixture, fixture['reading']),
                         (ROOT / 'contracts/fixtures/research-reader4-controlled.md').read_text(encoding='utf-8'))

    def test_reader3_legacy_output_remains_unchanged(self):
        result = asyncio.run(build('CN', reading_version='research-reading.3.0'))
        reading = result[6]['report']['reading']
        self.assertEqual(reading['schema_version'], 'research-reading.3.0')
        self.assertNotIn('evidence_manifest', reading)
        self.assertNotIn('claim_type', reading['reader']['claims'][0])


if __name__ == '__main__':
    unittest.main()
