"""Real child-process negative checks, with mock-only receipts and no sockets."""
import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'python'), str(ROOT / 'scripts')]
from evidence_acceptance_runner import load, write, runtime_home
from finrun_agent.evidence_research_experimental import digest
from finrun_agent.evidence_run_store import RunStore


def command(action, package, receipt, run=None, timeout=None, mock=True):
    args = [sys.executable, '-X', 'utf8', str(ROOT / 'scripts/evidence_acceptance_runner.py'), action, str(package), str(receipt)]
    if run: args.append(run)
    if mock: args.append('--mock')
    if timeout: args += ['--timeout', str(timeout)]
    return args


def main():
    source = ROOT / 'artifacts/validation/financial-evidence-executable-approval-20261102-r8'
    output = ROOT / 'artifacts/validation/financial-evidence-acceptance-runtime-20261102-r3'
    output.mkdir(exist_ok=False)
    original = load(source / 'pack.json')
    results = []
    # Actual CLI refusal, before scope initialization or key lookup.
    live_home = runtime_home(original, False)
    assert not live_home.exists()
    denied = subprocess.run(command('check', source, source / 'approval-template.json', mock=False), capture_output=True, text=True)
    assert denied.returncode != 0 and 'EXPLICIT_APPROVAL_REQUIRED' in denied.stderr and not live_home.exists()
    results.append({'case': 'unsigned_live_receipt', 'passed': True, 'live_scope_created': False})
    write(output / 'unsigned-live-result.json', {'exit_code': denied.returncode, 'stderr': denied.stderr})

    def clone(label, delay=0):
        directory = output / label; directory.mkdir()
        pack = copy.deepcopy(original)
        pack['scope_id'] = 'offline-negative-mda-20261102-' + label + '-' + digest(original)[:10]
        pack['mock_delay_seconds'] = delay
        write(directory / 'pack.json', pack)
        write(directory / 'seal.json', {'pack_sha256': digest(pack)})
        receipt = directory / 'mock-receipt.json'
        write(receipt, {'pack_sha256': digest(pack), 'scope_id': pack['scope_id'], 'allowance_usd': pack['allowance_usd'],
                        'mode': 'mock', 'approved': True, 'confirmation_record': 'offline negative test only, not live authorization'})
        return directory, receipt, pack, runtime_home(pack, True)

    for label in ('timeout', 'cancel'):
        directory, receipt, pack, home = clone(label, delay=30)
        run = pack['cases'][0]['run_id']
        proc = subprocess.Popen(command('run', directory, receipt, run, timeout=10 if label == 'timeout' else 60),
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        observed = False
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline and proc.poll() is None:
            try:
                observed = RunStore(home).load()['pending'] is not None
            except Exception:
                pass
            if observed: break
            time.sleep(.1)
        assert observed, 'must cancel/timeout after a durable send reservation'
        if label == 'cancel':
            concurrent = subprocess.run(command('run', directory, receipt, run), capture_output=True, text=True)
            assert concurrent.returncode != 0 and 'RUN_BUSY' in concurrent.stderr
            cancelled = subprocess.run(command('cancel', directory, receipt, run), capture_output=True, text=True)
            assert cancelled.returncode == 0
        stdout, stderr = proc.communicate(timeout=40)
        proof = load(home / run / 'supervisor-end.json')
        state = proof['terminal_state'] if proof.get('journal_status') == 'unreadable' else RunStore(home / run).load()
        assert state['phase'] == 'stopped_unknown' and proof['reaped'] and proof['reason'] == label.upper().replace('CANCEL', 'CANCELLED')
        assert RunStore(home).load()['ledger']['sends'] == 1 and RunStore(home).load()['pending']
        proof_before = (home / run / 'supervisor-end.json').read_bytes()
        again = subprocess.run(command('run', directory, receipt, run), capture_output=True, text=True)
        assert again.returncode != 0 and proof_before == (home / run / 'supervisor-end.json').read_bytes()
        assert RunStore(home).load()['ledger']['sends'] == 1
        results.append({'case': label, 'passed': True, 'pending_reservation_retained': True, 'terminal_retry_no_new_send': True,
                        'proof': proof})
        write(directory / 'test-process-result.json', {'exit_code': proc.returncode, 'stdout': stdout, 'stderr': stderr})
    directory, receipt, pack, home = clone('before-start')
    run = pack['cases'][0]['run_id']
    for _ in range(2):
        assert subprocess.run(command('cancel', directory, receipt, run), capture_output=True).returncode == 0
    stopped = subprocess.run(command('run', directory, receipt, run), capture_output=True)
    assert stopped.returncode != 0 and RunStore(home).load()['ledger']['sends'] == 0
    assert not (home / run / 'supervisor-start.json').exists()
    results.append({'case': 'pre_dispatch_cancel_idempotent', 'passed': True, 'sends': 0, 'spawned': False})
    write(output / 'result.json', {'passed': True, 'cases': results, 'real_model_sends': 0, 'provider_network_requests': 0})
    print(json.dumps({'passed': True, 'cases': len(results)}))


if __name__ == '__main__': main()
