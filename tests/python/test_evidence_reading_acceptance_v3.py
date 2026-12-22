"""Offline synthetic-journal tests: never evidence of real provider success."""
from archive_support import require_archive
import copy
import hashlib
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import jsonschema
from finrun_agent import evidence_reading_acceptance_v3 as reading
from finrun_agent import evidence_reading_experimental as legacy
from finrun_agent.evidence_research_experimental import digest
from finrun_agent.evidence_research_experimental import canonical
from finrun_agent.evidence_run_store import RunStore

ROOT = Path(__file__).resolve().parents[2]
MOCK = ROOT / 'artifacts/acceptance/evidence-current-mda-bc-corrected-20261103-r1-mock'
RUN_ID = 'AAPL-B_current_MDA'


def load(path):
    return json.loads(path.read_bytes())


class AcceptanceReadingTests(unittest.TestCase):
    def setUp(self):
        # Windows antivirus/indexer can hold a transient handle on the freshly
        # written artifact tree; a cleanup failure is not a test failure.
        require_archive(MOCK)
        (ROOT / '.cache').mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=ROOT / '.cache', ignore_cleanup_errors=True)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.bundle = load(MOCK / RUN_ID / 'report-bundle.json')

    def synthetic_live(self):
        """Fabricated live-mode records live only in the temporary test root."""
        source = MOCK / RUN_ID
        manifest = RunStore(source).manifest()
        manifest['model_mode'] = 'live_acceptance'
        state = RunStore(source).load()
        scope_id = 'synthetic-render-test'
        pack_dir = self.root / 'artifacts/validation/synthetic-pack'
        pack_dir.mkdir(parents=True)
        files = []
        for number, row in enumerate(manifest['indices']):
            dest = pack_dir / ('index-' + str(number) + '.json')
            shutil.copyfile(ROOT / row['path'], dest)
            row['path'] = dest.relative_to(self.root).as_posix()
            files.append({'path': row['path'], 'sha256': hashlib.sha256(dest.read_bytes()).hexdigest()})
        old_pack = load(ROOT / 'artifacts/validation/financial-evidence-bc-corrected-approval-20261103-r1/pack.json')
        case = copy.deepcopy(next(c for c in old_pack['cases'] if c['run_id'] == RUN_ID))
        case['manifest'] = manifest
        pack = {'scope_id': scope_id, 'candidate_version': manifest['candidate_version'],
                'cases': [case], 'files': files}
        (pack_dir / 'pack.json').write_text(json.dumps(pack), encoding='utf8')
        home = self.root / 'artifacts/acceptance' / scope_id
        prior_scope = RunStore(MOCK).load()
        reservations = {k: v for k, v in prior_scope['reservations'].items() if k.startswith(RUN_ID + ':')}
        RunStore(home).create({'mode': 'live', 'pack_sha256': digest(pack),
                               'scope_id': scope_id, 'run_ids': [RUN_ID]}, {
            'ledger': {'sends': 3, 'tools': 0, 'reads': 0, 'searches': 0, 'active_seconds': 0},
            'reservations': reservations, 'pending': None})
        run = home / RUN_ID
        store = RunStore(run)
        prior_records = RunStore(source).records()
        store.create(manifest, prior_records[0]['state'])
        for record in prior_records:
            if record['event'] == 'reserve_acceptance_model':
                store.append(record['state'], record['event'])
        store.append(state, 'synthetic_final_state')
        (run / 'provider').mkdir()
        (run / 'frozen-requests').mkdir()
        for number in range(1, 4):
            shutil.copyfile(source / 'provider' / f'{number}-reply.json', run / 'provider' / f'{number}-raw-response.json')
            (run / 'provider' / f'{number}-http-metadata.json').write_text('{"status":200}', encoding='utf8')
            for part in ('wire', 'original', 'projected', 'aliases'):
                shutil.copyfile(source / 'frozen-requests' / f'{number}-{part}.json', run / 'frozen-requests' / f'{number}-{part}.json')
            shutil.copyfile(source / 'provider' / f'{number}-request.json', run / 'provider' / f'{number}-request.json')
        (run / 'supervisor-end.json').write_text('{"reaped":true,"exit_code":0}', encoding='utf8')
        bundle = copy.deepcopy(self.bundle)
        bundle['provenance'].update(model_mode='live', text_origin='model_generated', scope_id=scope_id,
                                    run_id=RUN_ID, pack_sha256=digest(pack),
                                    pack_path=(pack_dir / 'pack.json').relative_to(self.root).as_posix(),
                                    source_journal_head=store.records()[-1]['sha256'])
        return bundle, run

    def test_mock_v3_exports_same_object_and_legacy_rebuild_is_unchanged(self):
        before = legacy.build_reading(self.bundle)
        actual = reading.build_reading(self.bundle)
        self.assertIsNone(actual['technical']['live_token_count'])
        self.assertIn('模拟', actual['notice'])
        self.assertEqual(legacy.build_reading(self.bundle), before)
        saved = ROOT / 'artifacts/validation/financial-evidence-bc-corrected-review-20261103-r1' / (RUN_ID + '-mock-reading')
        self.assertEqual(before, load(saved / 'reading.json'))
        self.assertEqual(legacy.render_html(before).encode(), (saved / 'report.html').read_bytes())
        self.assertEqual(legacy.render_markdown(before).encode(), (saved / 'report.md').read_bytes())
        charts = {'charts/' + f.name: f.read_bytes() for f in (saved / 'charts').glob('*.svg')}
        self.assertEqual(legacy.zip_bytes(before, charts), (saved / 'report.zip').read_bytes())
        self.check_exports(actual)

    def check_exports(self, actual):
        schema = load(ROOT / 'contracts/schemas/financial-evidence-reading.acceptance.v3.schema.json')
        jsonschema.Draft202012Validator(schema).validate(actual)
        charts = {'charts/' + m['field'] + '.svg': b'<svg/>' for m in actual['metrics'] if m['status'] == 'available'}
        with zipfile.ZipFile(io.BytesIO(reading.zip_bytes(actual, charts))) as archive:
            self.assertEqual(json.loads(archive.read('reading.json')), actual)
            self.assertEqual(archive.read('report.html').decode(), reading.render_html(actual))
            self.assertEqual(archive.read('report.md').decode(), reading.render_markdown(actual))

    def test_synthetic_live_mode_exports_without_relabelling_as_mock(self):
        bundle, _ = self.synthetic_live()
        with patch.object(reading, 'ROOT', self.root):
            actual = reading.build_reading(bundle)
        self.assertEqual(actual['technical']['provenance']['model_mode'], 'live')
        self.assertEqual(actual['technical']['provenance']['text_origin'], 'model_generated')
        self.assertGreater(actual['technical']['live_token_count'], 0)
        self.assertIn('真实模型验收候选', actual['notice'])
        self.assertNotIn('{{fact:', reading.render_html(actual))
        for claim in actual['claims']:
            self.assertIn('适用范围：' + reading.SCOPE_LABELS[claim['scope']], reading.render_html(actual))
        self.assertNotIn('模拟审核', reading.render_html(actual))
        self.check_exports(actual)

    def refresh_bundle_from_state(self, bundle, run, state):
        store = RunStore(run)
        store.append(state, 'synthetic_test_tamper')
        bundle['provenance']['source_journal_head'] = store.records()[-1]['sha256']
        checkpoint = bundle['checkpoint']['state']
        checkpoint['claims'] = state['claims']
        checkpoint['review'] = {**state['review'], 'claim_ids': [c['claim_id'] for c in state['claims']]}

    def test_final_claims_cannot_be_replaced_even_with_matching_review_parent(self):
        bundle, run = self.synthetic_live()
        state = RunStore(run).load()
        state['claims'][0]['text_zh'] = '不是原模型提交的稿件'
        state['review']['parent_sha256'] = digest(state['claims'])
        self.refresh_bundle_from_state(bundle, run, state)
        with patch.object(reading, 'ROOT', self.root):
            with self.assertRaisesRegex(ValueError, 'LIVE_FINAL_STATE_NOT_FROM_PROVIDER'):
                reading.build_reading(bundle)

    def test_aliases_cannot_be_changed_to_reinterpret_the_provider_reply(self):
        bundle, run = self.synthetic_live()
        state = RunStore(run).load()
        trace = state['trace'][1]
        alias = next(iter(trace['aliases']))
        trace['aliases'][alias] = 'unread:source'
        (run / 'frozen-requests/2-aliases.json').write_text(json.dumps(trace['aliases']), encoding='utf8')
        self.refresh_bundle_from_state(bundle, run, state)
        with patch.object(reading, 'ROOT', self.root):
            with self.assertRaisesRegex(ValueError, 'LIVE_REQUEST_ALIAS_BINDING_MISMATCH'):
                reading.build_reading(bundle)

    def test_reviewer_provider_revise_cannot_be_exported_as_pass(self):
        bundle, run = self.synthetic_live()
        state = RunStore(run).load()
        trace = state['trace'][-1]
        trace['reply']['decision'] = 'revise'
        trace['reply_sha256'] = digest(trace['reply'])
        raw_path = run / 'provider/3-raw-response.json'
        raw = load(raw_path)
        raw['choices'][0]['message']['content'] = json.dumps(trace['reply'])
        raw_path.write_text(json.dumps(raw), encoding='utf8')
        self.refresh_bundle_from_state(bundle, run, state)
        with patch.object(reading, 'ROOT', self.root):
            with self.assertRaisesRegex(ValueError, 'LIVE_FINAL_STATE_NOT_FROM_PROVIDER'):
                reading.build_reading(bundle)

    def rewrite_synthetic_request(self, bundle, run, change):
        from finrun_agent.evidence_bc_candidate_projection import project_request
        from finrun_agent.evidence_bc_candidate_adapter import encode
        state = RunStore(run).load()
        trace = state['trace'][1]
        change(trace['request'])
        projected, aliases = project_request(trace['request'])
        wire_object = encode('analyst', projected)
        wire_object.update(wire_object.pop('extra_body'))
        wire = canonical(wire_object)
        trace.update(projected_request=projected, aliases=aliases, wire_sha256=hashlib.sha256(wire).hexdigest())
        archive = run / 'frozen-requests'
        for part, value in (('original', trace['request']), ('projected', projected), ('aliases', aliases)):
            (archive / ('2-' + part + '.json')).write_bytes(canonical(value))
        (archive / '2-wire.json').write_bytes(wire)
        (run / 'provider/2-request.json').write_bytes(wire)
        scope = RunStore(run.parent)
        scope_state = scope.load()
        scope_state['reservations'][RUN_ID + ':2']['wire_bytes'] = len(wire)
        scope.append(scope_state, 'synthetic_request_tamper')
        self.refresh_bundle_from_state(bundle, run, state)

    def test_wire_consistent_request_with_different_source_is_rejected(self):
        bundle, run = self.synthetic_live()
        def change(request):
            first = next(iter(request['payload']['evidence'].values()))
            first['block']['source_text'] = 'Altered source text that the frozen index never contained.'
            first['block']['chunk_sha256'] = hashlib.sha256(first['block']['source_text'].encode()).hexdigest()
        self.rewrite_synthetic_request(bundle, run, change)
        with patch.object(reading, 'ROOT', self.root):
            with self.assertRaisesRegex(ValueError, 'LIVE_MODEL_EVIDENCE_CHANGED_OR_UNREAD'):
                reading.build_reading(bundle)

    def test_wire_consistent_request_with_different_fact_is_rejected(self):
        bundle, run = self.synthetic_live()
        def change(request):
            first = next(iter(request['payload']['facts'].values()))
            first['value'] = '123'
        self.rewrite_synthetic_request(bundle, run, change)
        with patch.object(reading, 'ROOT', self.root):
            with self.assertRaisesRegex(ValueError, 'LIVE_MODEL_INPUT_CHANGED'):
                reading.build_reading(bundle)

    def test_changing_mock_label_alone_does_not_authorize_live(self):
        self.bundle['provenance'].update(model_mode='live', text_origin='model_generated')
        with self.assertRaisesRegex(ValueError, 'UNBOUND_EXECUTION_IDENTITY'):
            reading.build_reading(self.bundle)

    def test_untrusted_footnote_context_is_retained_and_escaped(self):
        bundle = copy.deepcopy(self.bundle)
        for entry in bundle['evidence'].values():
            entry['block']['footnote_context'] = {'status': 'unknown', 'text': '<script>untrusted</script>'}
        bundle['checkpoint']['binding'] = digest({k: bundle[k] for k in ('frozen', 'facts', 'calculations', 'evidence')})
        actual = reading.build_reading(bundle)
        self.assertTrue(actual['evidence'])
        for entry in actual['evidence']:
            self.assertEqual(entry['source_context']['footnote_context']['status'], 'unknown')
        self.assertNotIn('<script>untrusted</script>', reading.render_html(actual))
        self.assertNotIn('<script>untrusted</script>', reading.render_markdown(actual))
        self.assertIn('&lt;script&gt;untrusted', reading.render_html(actual))
        self.check_exports(actual)

    def test_output_source_and_provider_tampering_are_rejected(self):
        bundle, run = self.synthetic_live()
        with patch.object(reading, 'ROOT', self.root):
            changed = copy.deepcopy(bundle)
            changed['checkpoint']['state']['claims'][0]['text_zh'] = '替换稿'
            with self.assertRaisesRegex(ValueError, 'LIVE_BUNDLE_OUTPUT_CHANGED'):
                reading.build_reading(changed)
            changed = copy.deepcopy(bundle)
            changed['provenance']['source_journal_head'] = '0' * 64
            with self.assertRaisesRegex(ValueError, 'LIVE_EXECUTION_BINDING_MISMATCH'):
                reading.build_reading(changed)
            path = run / 'provider/1-raw-response.json'
            raw = load(path)
            raw['usage']['prompt_tokens'] += 1
            path.write_text(json.dumps(raw), encoding='utf8')
            with self.assertRaisesRegex(ValueError, 'LIVE_PROVIDER_PROOF_MISMATCH'):
                reading.build_reading(bundle)

    def test_cancelled_run_and_outside_pack_path_are_rejected(self):
        bundle, run = self.synthetic_live()
        with patch.object(reading, 'ROOT', self.root):
            (run / 'CANCEL').write_text('{}')
            with self.assertRaisesRegex(ValueError, 'LIVE_RUN_NOT_REVIEWED'):
                reading.build_reading(bundle)
            bundle['provenance']['pack_path'] = '../../private.json'
            with self.assertRaisesRegex(ValueError, 'UNSAFE_PACK_PATH'):
                reading.build_reading(bundle)


if __name__ == '__main__':
    unittest.main()
