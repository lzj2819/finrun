from archive_support import require_archive
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'python'), str(ROOT / 'scripts')]
from finrun_agent.evidence_acceptance import Scope, fee
from finrun_agent.evidence_run_store import RunStore
from finrun_agent.evidence_research_experimental import ResearchError
from finrun_agent.evidence_acceptance_projection import compact_text_rows, expand_text_rows, default_rows, expand_default_rows
from finrun_agent.evidence_mda_alias_projection import expand_refs
from evidence_acceptance_runner import authorize, supervise
from finrun_agent.evidence_research_experimental import canonical, digest


def setup_scope(path, allowance='0.30'):
    RunStore(path).create({'run_ids': ['a', 'b', 'c', 'd'], 'allowance_usd': allowance},
        {'ledger': {'sends': 0, 'tools': 0, 'searches': 0, 'reads': 0, 'active_seconds': 0},
         'pending': None, 'reservations': {}, 'actual_cost_usd': '0', 'halted': False})
    return Scope(path)


class AcceptanceTests(unittest.TestCase):
    def test_unknown_send_not_refunded_or_replayed_across_process_state(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            scope = setup_scope(Path(temp) / 'scope')
            with self.assertRaisesRegex(ResearchError, 'INVALID_SEND_ADMISSION'):
                scope.reserve('a', 0, 100)
            scope.reserve('a', 1, 50000)
            with self.assertRaisesRegex(ResearchError, 'UNKNOWN'):
                Scope(scope.store.directory).reserve('b', 1, 100)
            state = scope.store.load()
            self.assertEqual(state['ledger']['sends'], 1)
            self.assertEqual(state['pending'], 'a:1')
            self.assertEqual(state['reservations']['a:1']['status'], 'pending')

    def test_shared_24_sends_six_per_run_money_and_replay_rejected(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            scope = setup_scope(Path(temp) / 'scope')
            for run in ('a', 'b', 'c', 'd'):
                for number in range(1, 7):
                    nonce = scope.reserve(run, number, 100)
                    scope.settle(nonce, {'prompt_tokens': 1, 'completion_tokens': 1})
            self.assertEqual(scope.store.load()['ledger']['sends'], 24)
            with self.assertRaises(ResearchError): scope.reserve('a', 7, 100)
            with self.assertRaises(ResearchError): scope.reserve('a', 1, 100)
            small = setup_scope(Path(temp) / 'small', '0.001')
            with self.assertRaisesRegex(ResearchError, 'MONEY'):
                small.reserve('a', 1, 100)
            self.assertEqual(small.store.load()['ledger']['sends'], 0)
            self.assertEqual(str(fee(576000, 98304)), '0.2907648')

    def test_unexpected_usage_halts_scope_and_missing_usage_preserves_reservation(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            scope = setup_scope(Path(temp) / 'scope')
            nonce = scope.reserve('a', 1, 100)
            with self.assertRaises(ResearchError): scope.settle(nonce, {'prompt_tokens': 24001, 'completion_tokens': 1})
            with self.assertRaises(ResearchError): scope.reserve('b', 1, 100)
            unknown = setup_scope(Path(temp) / 'unknown')
            nonce = unknown.reserve('a', 1, 100)
            with self.assertRaises(ResearchError): unknown.settle(nonce, {})
            self.assertEqual(unknown.store.load()['pending'], nonce)

    def test_unicode_text_and_metadata_reconstruction_and_unknown_alias(self):
        text = '说明：' + '完整的财报正文，包含单位和脚注。' * 30
        rows = [{'ref': 'E0001', 'source_text': text, 'status': 'unknown', 'table': {'note': text[3:200]}},
                {'ref': 'E0002', 'source_text': text[3:200], 'status': 'unknown', 'table': {'note': text[3:200]}}]
        packed = default_rows(compact_text_rows(rows))
        self.assertEqual(expand_text_rows(expand_default_rows(packed)), rows)
        with self.assertRaises(ValueError): expand_refs(['made-up'], {'E0001': 'real-source'})

    def test_live_receipt_missing_false_or_mock_rejected_before_client_or_key(self):
        require_archive(ROOT / 'artifacts/validation/financial-evidence-executable-approval-20261102-r8')
        package = ROOT / 'artifacts/validation/financial-evidence-executable-approval-20261102-r8'
        template = json.loads((package / 'approval-template.json').read_text(encoding='utf8'))
        manifest = json.loads((package / 'pack.json').read_text(encoding='utf8'))
        # Approval rules are isolated here; the real frozen-source check is tested separately below.
        with (tempfile.TemporaryDirectory(dir=ROOT) as temp,
              patch('httpx.Client', side_effect=AssertionError('network client must not be created')),
              patch('evidence_acceptance_runner.verify_pack', return_value=manifest)):
            receipt = Path(temp) / 'receipt.json'
            for value in (template, {**template, 'mode': 'mock', 'approved': True, 'confirmation_record': 'mock only'}):
                receipt.write_text(json.dumps(value), encoding='utf8')
                with self.assertRaisesRegex(ResearchError, 'APPROVAL'):
                    authorize(package, receipt, mock=False)

    def test_frozen_pack_source_change_is_rejected_before_approval(self):
        require_archive(ROOT / 'artifacts/validation/financial-evidence-executable-approval-20261102-r8')
        package = ROOT / 'artifacts/validation/financial-evidence-executable-approval-20261102-r8'
        template = json.loads((package / 'approval-template.json').read_text(encoding='utf8'))
        with (tempfile.TemporaryDirectory(dir=ROOT) as temp,
              patch('httpx.Client', side_effect=AssertionError('network client must not be created'))):
            receipt = Path(temp) / 'receipt.json'
            receipt.write_text(json.dumps(template), encoding='utf8')
            with self.assertRaisesRegex(ResearchError, 'FROZEN_PACK_INPUT_CHANGED'):
                authorize(package, receipt, mock=False)

    def test_uncommitted_tail_preserved_and_terminal_status_never_replays(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            home = Path(temp) / 'scope'
            scope = setup_scope(home)
            pack = {'cases': [{'run_id': 'a', 'manifest': {}}]}
            def fake_child(*args, **kwargs):
                scope.reserve('a', 1, 100)
                run = RunStore(home / 'a')
                previous = run.records()[-1]
                state = copy.deepcopy(previous['state'])
                state['ledger']['sends'] = 1
                state['pending'] = {'kind': 'model'}
                record = {'sequence': 1, 'previous': previous['sha256'], 'manifest_sha256': digest(run.manifest()),
                          'state': state, 'event': 'injected_uncommitted_reservation'}
                record['sha256'] = digest(record)
                with (home / 'a/events/000001.json').open('xb') as stream:
                    stream.write(canonical(record))
                child = type('FinishedChild', (), {'pid': 999999, 'returncode': 1,
                    'communicate': lambda self, **kw: (b'', b'injected interrupted anchor')})()
                return child
            with patch('evidence_acceptance_runner.authorize', return_value=pack), patch('evidence_acceptance_runner.initialize_scope', return_value=home), patch('evidence_acceptance_runner.subprocess.Popen', side_effect=fake_child) as spawn:
                state = supervise(Path(temp), Path(temp) / 'mock-receipt', 'a', mock=True)
                tail = (home / 'a/events/000001.json').read_bytes()
                self.assertEqual(state['phase'], 'stopped_unknown')
                self.assertEqual(state['ledger']['sends'], 1)
                again = supervise(Path(temp), Path(temp) / 'mock-receipt', 'a', mock=True)
                self.assertEqual(again, state)
                self.assertEqual(spawn.call_count, 1)
                self.assertEqual((home / 'a/events/000001.json').read_bytes(), tail)
                self.assertEqual(json.loads((home / 'a/anchor.json').read_text())['sequence'], 0)


if __name__ == '__main__': unittest.main()
