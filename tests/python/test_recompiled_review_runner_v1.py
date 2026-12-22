"""Lifecycle probes; real saved inputs, simulated responses, zero network."""
from archive_support import require_archive
import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
import uuid
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'scripts'), str(ROOT / 'python')]
import recompiled_review_runner_v1 as runner
from finrun_agent.evidence_run_store import RunStore

CASE = 'AAPL-B_current_MDA'
PACKET_PATH = 'artifacts/validation/recompiled-review-preparation-20261103-r3/' + CASE + '.json'


class ReviewOnlyLifecycleTests(unittest.TestCase):
    def setUp(self):
        require_archive((ROOT / PACKET_PATH).parent)
        self.home = (ROOT / 'artifacts/validation/recompiled-review-lifecycle-probes-20261103' /
                     uuid.uuid4().hex / self._testMethodName / 'scope')
        self.packet = runner.load(ROOT / PACKET_PATH)
        self.pack = {'scope_id': 'test-review-only', 'cases': [
            {'run_id': CASE, 'packet_path': PACKET_PATH,
             'packet_sha256': runner.sha((ROOT / PACKET_PATH).read_bytes())}]}
        RunStore(self.home).create({'run_ids': [CASE], 'allowance_usd': '0.12', 'limits': {'sends': 4}},
            {'ledger': {'sends': 0, 'tools': 0, 'searches': 0, 'reads': 0, 'active_seconds': 0},
             'pending': None, 'reservations': {},
             'actual_cost_usd': '0', 'halted': False})
        self.run, _ = runner.init_run(self.home, self.pack['cases'][0])
        self.authorize = patch.object(runner, 'authorize', return_value=self.pack)
        self.scope = patch.object(runner, 'scope_for', return_value=self.home)
        self.authorize.start(); self.addCleanup(self.authorize.stop)
        self.scope.start(); self.addCleanup(self.scope.stop)

    def worker_proof(self):
        runner.write(self.run / 'supervisor-start.json', {'parent_pid': os.getppid()})

    def test_revision_is_terminal_and_keeps_inherited_resources(self):
        self.worker_proof()
        original = runner.decode
        def revise(*args, **kwargs):
            reply = original(*args, **kwargs)
            reply.update(decision='revise', omissions=['需要核对遗漏。'])
            return reply
        with patch.object(runner, 'decode', side_effect=revise):
            runner.worker(Path('.'), Path('.'), CASE, True)
        state = RunStore(self.run).load()
        self.assertEqual(state['phase'], 'stopped_review')
        self.assertEqual(state['stop_reason'], 'REVIEW_REQUIRES_REVISION')
        self.assertEqual(state['ledger']['sends'], 3)
        for field in ('tools', 'searches', 'reads'):
            self.assertEqual(state['ledger'][field], self.packet['inherited_ledger'][field])
        self.assertEqual(RunStore(self.home).load()['ledger']['sends'], 1)
        self.assertIsNone(RunStore(self.home).load()['pending'])

    def test_wrong_provider_model_keeps_reservation_and_blocks_next_send(self):
        self.worker_proof()
        from finrun_agent import model
        original = model.strict_object
        def wrong_model(*args, **kwargs):
            reply = original(*args, **kwargs); reply['model'] = 'other-model'; return reply
        with patch.object(model, 'strict_object', side_effect=wrong_model):
            with self.assertRaisesRegex(runner.ResearchError, 'PROVIDER_MODEL_'):
                runner.worker(Path('.'), Path('.'), CASE, True)
        self.assertNotEqual(RunStore(self.run).load()['phase'], 'reviewed')
        self.assertEqual(RunStore(self.home).load()['pending'], CASE + ':3')
        with self.assertRaisesRegex(runner.ResearchError, 'SCOPE_UNKNOWN_OR_HALTED'):
            runner.Scope(self.home).reserve(CASE, 4, 100)

    def test_cancel_before_start_does_not_send(self):
        runner.write(self.run / 'CANCEL', {'test': True})
        state = runner.supervise(Path('.'), Path('.'), CASE, True)
        self.assertEqual(state['phase'], 'stopped_cancelled')
        self.assertEqual(state['ledger']['sends'], 2)
        self.assertEqual(RunStore(self.home).load()['ledger']['sends'], 0)

    def test_real_child_timeout_is_reaped_without_model_send(self):
        actual_popen = subprocess.Popen
        processes = []
        def sleeping_child(*args, **kwargs):
            process = actual_popen([sys.executable, '-c', 'import time; time.sleep(20)'],
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            processes.append(process); return process
        with patch.object(runner.subprocess, 'Popen', side_effect=sleeping_child):
            state = runner.supervise(Path('.'), Path('.'), CASE, True, timeout=0.15)
        self.assertEqual(state['stop_reason'], 'TIMEOUT')
        self.assertIsNotNone(processes[0].poll())
        self.assertTrue(runner.load(self.run / 'supervisor-end.json')['reaped'])
        self.assertEqual(state['ledger']['sends'], 2)

    def test_scope_journal_unreadable_gets_independent_terminal_proof(self):
        actual_popen, original_load = subprocess.Popen, RunStore.load
        def finished_child(*args, **kwargs):
            return actual_popen([sys.executable, '-c', 'pass'], stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        def damaged_scope(store):
            if store.directory == self.home: raise ValueError('test uncommitted scope tail')
            return original_load(store)
        with patch.object(runner.subprocess, 'Popen', side_effect=finished_child), patch.object(RunStore, 'load', damaged_scope):
            state = runner.supervise(Path('.'), Path('.'), CASE, True)
        self.assertEqual(state['phase'], 'stopped_unknown')
        proof = runner.load(self.run / 'supervisor-end.json')
        self.assertTrue(proof['reaped'])
        self.assertFalse(proof['automatic_retry'])


if __name__ == '__main__':
    unittest.main()
