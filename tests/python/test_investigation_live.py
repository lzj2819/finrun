"""live_evaluation批准、账本和回放测试；上游均为替身，外部发送0。"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'python'), str(ROOT / 'tests/python')]

from finrun_agent.investigation import EvidencePack, PlanSelection, _request, replay_investigation, run_investigation
from finrun_agent.investigation_live import LiveEvaluationError, LiveEvaluationModel, ScopeLedger
from finrun_agent.research_validation import document_hash
from test_investigation import ScriptedModel, inputs


def prepared(mode='normal'):
    snapshot, documents, manifests = inputs()
    pack = EvidencePack(snapshot, documents, manifests)
    input_hash = document_hash(snapshot)
    metric_refs = {p['period_end'] + ':' + name for p in snapshot['periods'] for name in p['metrics']}
    data = {'node': 'planner', 'input_hash': input_hash, 'evidence_hash': pack.manifest_hash,
            'metric_refs': sorted(metric_refs), 'documents': manifests}
    model_type = type('RequestModel', (), {'model': 'controlled', 'evaluation_mode': 'live_evaluation'})
    request = _request(model_type(), 'planner', data, PlanSelection.model_json_schema())
    approval = {'case_id': 'synthetic-live-contract', 'approved': True,
                'planner_request_sha256': document_hash(request), 'model': 'controlled',
                'destination_host': 'api.deepseek.com', 'max_sends': 15,
                'production_dispatch': False}
    return snapshot, documents, manifests, approval


class LiveEvaluationTests(unittest.TestCase):
    def test_live_contract_and_disk_replay_use_no_real_provider(self):
        snapshot, documents, manifests, approval = prepared()
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            ledger = ScopeLedger(Path(temp) / 'scope.json', 'test-scope')
            ledger.create_run('run-1')
            upstream = ScriptedModel()
            model = LiveEvaluationModel(upstream, ledger, 'run-1', approval, 'a' * 64)
            result = asyncio.run(run_investigation(snapshot, documents, manifests, model))
            self.assertEqual(result['report']['model_mode'], 'live_evaluation')
            self.assertEqual(result['report']['live_evaluation']['external_model_calls'], 3)
            serialized = json.loads(json.dumps(result['replay'], sort_keys=True))
            self.assertEqual(replay_investigation(serialized)['report'], result['report'])
            sends = ledger.value['runs']['run-1']['sends']
            self.assertEqual([row['status'] for row in sends], ['settled'] * 3)
            review_request = json.loads((model.artifact_directory / '0003-request.json').read_text(encoding='utf-8'))
            self.assertIn('evidence_coverage', review_request['messages'][1]['content'])
            self.assertIn('source_scope', review_request['messages'][1]['content'])
            schema = json.loads((ROOT / 'contracts/schemas/investigation-live-evaluation-report.schema.json').read_text(encoding='utf-8'))
            import jsonschema
            jsonschema.validate(result['report'], schema)

    def test_second_analyst_is_explicitly_followup_exhausted(self):
        snapshot, documents, manifests, approval = prepared()
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            ledger = ScopeLedger(Path(temp) / 'scope.json', 'test-scope')
            ledger.create_run('run-1')
            model = LiveEvaluationModel(ScriptedModel('search_more'), ledger, 'run-1', approval, 'a' * 64)
            result = asyncio.run(run_investigation(snapshot, documents, manifests, model))
            self.assertEqual(result['report']['model_calls'], 4)
            second = json.loads((model.artifact_directory / '0003-request.json').read_text(encoding='utf-8'))
            self.assertIn('followup_exhausted', second['messages'][1]['content'])
            self.assertIn('绝对不得再次search_more', second['messages'][0]['content'])

    def test_revision_after_followup_rejects_without_extra_send(self):
        snapshot, documents, manifests, approval = prepared()
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            ledger = ScopeLedger(Path(temp) / 'scope.json', 'test-scope')
            ledger.create_run('run-1')
            model = LiveEvaluationModel(ScriptedModel('followup_revise'), ledger, 'run-1', approval, 'a' * 64)
            result = asyncio.run(run_investigation(snapshot, documents, manifests, model))
            self.assertEqual(result['report']['status'], 'unresolved')
            self.assertEqual(result['report']['model_calls'], 4)
            self.assertEqual(result['report']['live_evaluation']['review_fallbacks'][0]['reason'],
                             'revision_budget_exhausted_reject')
            self.assertEqual(replay_investigation(result['replay'])['report'], result['report'])

    def test_ocr_limitation_is_program_rejected_not_a_finding(self):
        from finrun_agent.investigation import _filter_ocr_limitation_claims
        claims = [{'claim_type': 'observation', 'claim_id': 'c1',
                   'statement': 'The table is without readable figures.', 'evidence_refs': ['x']}]
        evidence = [{'ref': 'x', 'extraction_method': 'ocr'}]
        kept, rejected = _filter_ocr_limitation_claims(claims, evidence, 'live_evaluation')
        self.assertFalse(kept)
        self.assertEqual(rejected[0]['reason'], 'ocr_limitation_not_finding')
        unchanged, rejected = _filter_ocr_limitation_claims(claims, evidence, 'mock')
        self.assertEqual(unchanged, claims)
        self.assertFalse(rejected)

    def test_first_payload_mismatch_sends_nothing(self):
        snapshot, documents, manifests, approval = prepared()
        approval['planner_request_sha256'] = '0' * 64
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            ledger = ScopeLedger(Path(temp) / 'scope.json', 'test-scope')
            ledger.create_run('run-1')
            upstream = ScriptedModel()
            model = LiveEvaluationModel(upstream, ledger, 'run-1', approval, 'a' * 64)
            with self.assertRaises(LiveEvaluationError) as caught:
                asyncio.run(run_investigation(snapshot, documents, manifests, model))
            self.assertEqual(caught.exception.code, 'LIVE_PLANNER_PAYLOAD_MISMATCH')
            self.assertEqual(upstream.analyst_calls, 0)
            self.assertFalse(ledger.value['runs']['run-1']['sends'])

    def test_unknown_result_is_recorded_without_retry(self):
        snapshot, documents, manifests, approval = prepared()
        class FailingModel(ScriptedModel):
            def __init__(self):
                super().__init__()
                self.calls = 0
            async def complete(self, request):
                self.calls += 1
                error = LiveEvaluationError('UPSTREAM_UNKNOWN')
                raise error
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            ledger = ScopeLedger(Path(temp) / 'scope.json', 'test-scope')
            ledger.create_run('run-1')
            upstream = FailingModel()
            model = LiveEvaluationModel(upstream, ledger, 'run-1', approval, 'a' * 64)
            with self.assertRaises(LiveEvaluationError):
                asyncio.run(run_investigation(snapshot, documents, manifests, model))
            self.assertEqual(upstream.calls, 1)
            self.assertEqual(ledger.value['runs']['run-1']['sends'][0]['status'], 'unknown')

    def test_ledger_can_be_reloaded_and_extended_across_processes(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            path = Path(temp) / 'scope.json'
            first = ScopeLedger(path, 'test-scope')
            first.create_run('run-1')
            second = ScopeLedger(path, 'test-scope')
            second.create_run('run-2')
            third = ScopeLedger(path, 'test-scope')
            self.assertEqual(set(third.value['runs']), {'run-1', 'run-2'})

    def test_scope_budget_and_pending_state_are_enforced(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            ledger = ScopeLedger(Path(temp) / 'scope.json', 'test-scope')
            for number in range(3):
                ledger.create_run(f'run-{number}')
            with self.assertRaises(LiveEvaluationError) as caught:
                ledger.create_run('run-4')
            self.assertEqual(caught.exception.code, 'LIVE_RUN_BUDGET_EXCEEDED')
            for number in range(5):
                ledger.reserve('run-0', 'a' * 64)
                ledger.settle('run-0', number + 1, {'number': number}, None)
            with self.assertRaises(LiveEvaluationError) as caught:
                ledger.reserve('run-0', 'a' * 64)
            self.assertEqual(caught.exception.code, 'LIVE_SEND_BUDGET_EXCEEDED')
            ledger.reserve('run-1', 'b' * 64)
            with self.assertRaises(LiveEvaluationError) as caught:
                ledger.reserve('run-2', 'c' * 64)
            self.assertEqual(caught.exception.code, 'LIVE_PENDING_SEND_UNKNOWN')


if __name__ == '__main__':
    unittest.main()
