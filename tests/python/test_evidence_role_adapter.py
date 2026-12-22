from archive_support import require_archive
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'python'))
sys.path.insert(0, str(ROOT / 'scripts'))
from freeze_evidence_role_requests import project_request, section_catalog
from finrun_agent.evidence_role_adapter import encode, decode
from finrun_agent.evidence_workflow_v4 import VERSION


class RoleAdapterTests(unittest.TestCase):
    def test_source_text_periods_and_catalog_identity_survive_projection(self):
        require_archive(ROOT / 'artifacts/validation/financial-evidence-stages234-20261101-r4')
        def unpack(packed):
            def walk(v):
                if isinstance(v, list): return [walk(x) for x in v]
                if isinstance(v, dict):
                    if set(v) == {'~'}: return packed['strings'][v['~']]
                    return {packed['keys'][int(k)]: walk(x) for k, x in v.items()}
                return v
            return walk(packed['data'])
        for ticker in ('AAPL', 'MSFT'):
            events = ROOT / 'artifacts/validation/financial-evidence-stages234-20261101-r4' / (ticker + '-run/events')
            traces = json.loads(sorted(events.glob('*.json'))[-1].read_text(encoding='utf8'))['state']['trace']
            original = traces[-1]['request']
            projected = project_request(original)
            payload = unpack(projected['payload']['packed'])
            self.assertEqual(projected['frozen'], original['frozen'])
            self.assertEqual(payload['claims'], original['payload']['claims'])
            self.assertEqual(set(payload['evidence']), set(original['payload']['evidence']))
            for key, entry in payload['evidence'].items():
                source = original['payload']['evidence'][key]
                self.assertEqual(entry['supported_periods'], source['supported_periods'])
                self.assertEqual(entry['block']['source_text'], source['block']['source_text'])
                for field in ('unit_context', 'period_context', 'footnote_context', 'source_links'):
                    self.assertEqual(entry['block'].get(field), source['block'].get(field))

    def test_grouped_coverage_preserves_every_locator_count_and_unknown(self):
        rows = [{'document_sha256': 'sha', 'heading': 'Item 7', 'locator': '/html[1]/body[1]/p[1]', 'read_blocks': 0, 'total_blocks': 10, 'status': 'unread'},
                {'document_sha256': 'sha', 'heading': 'Item 7', 'locator': '/x', 'read_blocks': 1, 'total_blocks': 3, 'status': 'partial'}]
        packed = section_catalog(rows)
        recovered = []
        for group in packed['groups']:
            for row in group['physical_ranges']:
                fields = dict(zip(packed['fields'], row))
                recovered.append((packed['locator_prefix'] + fields['locator'] if fields['prefixed'] else fields['locator'],
                                  fields['read_blocks'], fields['total_blocks'], fields['status']))
        self.assertEqual(recovered, [(r['locator'], r['read_blocks'], r['total_blocks'], r['status']) for r in rows])

    def test_frozen_real_workflow_requests_and_mock_replies(self):
        require_archive(ROOT / 'artifacts/validation/financial-evidence-stages234-20261101-r4')
        for ticker in ('AAPL', 'MSFT'):
            run = ROOT / 'artifacts/validation/financial-evidence-stages234-20261101-r4' / (ticker + '-run')
            event = json.loads(sorted((run / 'events').glob('*.json'))[-1].read_text(encoding='utf8'))
            for trace in event['state']['trace']:
                role, request, reply = trace['role'], trace['request'], trace['reply']
                wire = encode(role, request)
                self.assertEqual(json.loads(wire['messages'][1]['content']), request)
                self.assertEqual(wire['max_tokens'], 4096)
                self.assertEqual(decode(role, json.dumps(reply, ensure_ascii=False)), reply)

    def test_wrong_role_duplicate_json_truncation_tools_and_extra_fields_rejected(self):
        with self.assertRaises(ValueError):
            encode('reviewer', {'version': VERSION, 'role': 'planner'})
        for raw in ('{"questions":[],"operations":[],"extra":true}', '{"questions":[],"questions":[],"operations":[]}'):
            with self.assertRaises(Exception):
                decode('planner', raw)
        for finish, tools in (('length', None), ('stop', [{'function': {}}])):
            with self.assertRaises(ValueError):
                decode('planner', '{"questions":[],"operations":[]}', finish, tools)
        with self.assertRaises(Exception):
            decode('reviewer', '{"questions":[],"operations":[]}')


if __name__ == '__main__':
    unittest.main()
