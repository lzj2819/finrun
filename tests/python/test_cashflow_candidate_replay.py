"""Offline replay of captured publication inputs with test fixture sources."""
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile
import unittest

from test_investigation_cashflow import analyst_accept, anchored_fixture, plan_for

from finrun_agent.investigation_v1.effects import execute, retrieval
from finrun_agent.model import canonical
from finrun_agent.research_validation import document_hash

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from replay_cashflow_candidate import EFFECT, REPLAY_VERSION, replay


class CandidateReplayTests(unittest.TestCase):
    def setUp(self):
        value = anchored_fixture()
        # Controlled test input simulates the admitted public pilot shape. The
        # local fixed effects never initiate a real model or source operation.
        value['provenance']['source_mode'] = 'online'
        value['manifests'][0]['source']['provenance'] = 'online'
        plan = plan_for(value)
        reads = retrieval(value, plan)
        claims = analyst_accept(value, plan, reads, reads['read_refs'][:1])
        run_id = 'h_' + 'a' * 32
        input_hash = document_hash(value)
        self.payload = {
            'schema_version': 'investigation-effect.1', 'tool_name': EFFECT,
            'call_id': run_id + '.' + EFFECT, 'input_hash': input_hash, 'analysis_input': value,
            'report_input': {
                'plan': plan, 'claims': claims, 'retrieval': reads,
                'decisions': [{'claim_id': claim['claim_id'], 'decision': 'accept'} for claim in claims],
                'revision_budget_exhausted': False,
                'metadata': {'workflow_version': 'finrun-investigation-agent.1.0', 'prompt_version': 'investigation-nodes.1.0',
                             'model_mode': 'mock', 'input_hash': input_hash, 'model_calls': 3, 'model_steps': [],
                             'run_id': run_id, 'node_refs': {}, 'retrieval_refs': {}},
            },
        }
        self.manifest = {'schema_version': REPLAY_VERSION, 'status': 'captured', 'run_id': run_id,
                         'effect_input_file': 'cashflow-mock-candidate-input.json', 'trace_file': 'cashflow-mock-trace.json'}

    def write(self, directory):
        path = Path(directory)
        raw = canonical(self.payload)
        (path / self.manifest['effect_input_file']).write_bytes(raw)
        self.manifest['effect_input_hash'] = sha256(raw).hexdigest()
        manifest = path / 'cashflow-mock-candidate-replay.json'
        manifest.write_text(json.dumps(self.manifest), encoding='utf-8')
        return manifest

    def test_replays_actual_fixed_effect_and_checks_both_outputs(self):
        result = execute(EFFECT, self.payload)['result']
        self.manifest.update(expected_content_hash=result['report']['content_hash'],
                             expected_markdown_sha256=sha256(result['markdown'].encode()).hexdigest())
        with tempfile.TemporaryDirectory() as directory:
            path = self.write(directory)
            replayed = replay(path)
            self.assertEqual(replayed['status'], 'verified')
            self.assertEqual(replayed['external_model_calls'], 0)
            self.assertEqual(replayed['external_source_requests'], 0)
            raw = path.with_name(self.manifest['effect_input_file'])
            raw.write_bytes(raw.read_bytes() + b' ')
            with self.assertRaisesRegex(ValueError, 'REPLAY_INPUT_HASH_MISMATCH'):
                replay(path)

    def test_replays_recorded_semantic_failure_without_publishing(self):
        self.payload['report_input']['metadata']['workflow_version'] = 'invalid-model-workflow'
        self.manifest['expected_effect_error'] = 'INVESTIGATION_VERSION_MISMATCH'
        with tempfile.TemporaryDirectory() as directory:
            path = self.write(directory)
            replayed = replay(path)
            self.assertEqual(replayed['status'], 'verified_failure')
            self.assertEqual(replayed['effect_error'], 'INVESTIGATION_VERSION_MISMATCH')
            self.assertNotIn('content_hash', replayed)

    def test_missing_candidate_uses_only_terminal_summary(self):
        self.manifest['status'] = 'not_reached'
        with tempfile.TemporaryDirectory() as directory:
            path = self.write(directory)
            path.with_name(self.manifest['effect_input_file']).unlink()
            self.assertEqual(replay(path)['status'], 'not_reached')
