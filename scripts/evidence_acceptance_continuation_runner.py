"""Isolated opt-in acceptance runner; paid execution requires a frozen receipt."""
import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'python'), str(ROOT / 'scripts')]
from finrun_agent.evidence_research_experimental import canonical, digest, ResearchError
from finrun_agent.evidence_run_store import RunStore
from finrun_agent.evidence_workflow_v4 import initial_state
from finrun_agent.evidence_acceptance import AcceptanceWorkflow, MdaRetrieval, ACCEPTANCE_VERSION
from finrun_agent.evidence_continuation_scope import Scope
from finrun_agent.evidence_role_adapter import OfficialOfflineCounter


def load(path):
    return json.loads(Path(path).read_text(encoding='utf8'))


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('xb') as stream:
        stream.write(canonical(value)); stream.flush(); os.fsync(stream.fileno())


def verify_pack(directory):
    import importlib.metadata
    manifest = load(directory / 'pack.json')
    if digest(manifest) != load(directory / 'seal.json')['pack_sha256']:
        raise ResearchError('PACK_SEAL_MISMATCH')
    for row in manifest['files']:
        path = (ROOT / row['path']).resolve()
        if not path.is_relative_to(ROOT.resolve()) or hashlib.sha256(path.read_bytes()).hexdigest() != row['sha256']:
            raise ResearchError('FROZEN_PACK_INPUT_CHANGED')
    if manifest['acceptance_version'] != ACCEPTANCE_VERSION or not manifest['ready_for_approval']:
        raise ResearchError('PACK_NOT_READY')
    if any(importlib.metadata.version(name) != version for name, version in manifest['dependencies'].items()):
        raise ResearchError('FROZEN_DEPENDENCY_CHANGED')
    original = load(ROOT / 'artifacts/validation/financial-evidence-executable-approval-20261102-r8/pack.json')
    if digest(original) != 'ced9a9c3deb787b8fe9b34b534929f36cf223b8ab332072c9bd7c7b7ad418b37':
        raise ResearchError('ORIGINAL_PACK_MISMATCH')
    expected = copy.deepcopy(original)
    expected['scope_id'] = 'evidence-current-mda-bc-continuation-20261103-r1'
    expected['allowance_usd'] = '0.2861154'
    expected['limits']['sends'] = 22
    expected['billing']['theoretical_max_usd'] = '0.2665344'
    expected['authorization_history'] = {'original_pack_sha256': 'ced9a9c3deb787b8fe9b34b534929f36cf223b8ab332072c9bd7c7b7ad418b37', 'original_allowance_usd': '0.30', 'prior_sends': 2, 'prior_reserved_and_estimated_usd': '0.0138846', 'old_pending_usd': '0.0121152', 'diagnostic_peak_usd': '0.0017694'}
    for name in ('python/finrun_agent/evidence_continuation_scope.py', 'scripts/evidence_acceptance_continuation_runner.py'):
        expected['files'].append({'path': name, 'sha256': hashlib.sha256((ROOT / name).read_bytes()).hexdigest()})
    if manifest != expected:
        raise ResearchError('CONTINUATION_ENVELOPE_MISMATCH')
    return manifest


def authorize(pack_dir, receipt_path, mock=False):
    manifest = verify_pack(pack_dir)
    receipt = load(receipt_path)
    expected = {'pack_sha256': digest(manifest), 'scope_id': manifest['scope_id'],
                'allowance_usd': manifest['allowance_usd'], 'mode': 'mock' if mock else 'live',
                'approved': True}
    if any(receipt.get(k) != v for k, v in expected.items()) or not receipt.get('confirmation_record'):
        raise ResearchError('EXPLICIT_APPROVAL_REQUIRED')
    return manifest


def runtime_home(manifest, mock=False):
    home = ROOT / 'artifacts' / 'acceptance' / (manifest['scope_id'] + ('-mock' if mock else ''))
    if not home.resolve().is_relative_to((ROOT / 'artifacts' / 'acceptance').resolve()):
        raise ResearchError('SCOPE_PATH_INVALID')
    return home


def initialize_scope(manifest, mock):
    home = runtime_home(manifest, mock)
    if not home.exists():
        state = {'ledger': {'sends': 0, 'tools': 0, 'searches': 0, 'reads': 0, 'active_seconds': 0},
                 'pending': None, 'reservations': {}, 'actual_cost_usd': '0', 'halted': False}
        RunStore(home).create({'scope_id': manifest['scope_id'], 'pack_sha256': digest(manifest),
                               'run_ids': [c['run_id'] for c in manifest['cases']],
                               'allowance_usd': manifest['allowance_usd'], 'limits': manifest['limits'], 'mode': 'mock' if mock else 'live'}, state)
    if RunStore(home).manifest()['pack_sha256'] != digest(manifest):
        raise ResearchError('SCOPE_ALREADY_BOUND')
    return home


def init_run(home, case, mock):
    run = home / case['run_id']
    if run.exists():
        return run
    manifest = copy.deepcopy(case['manifest'])
    manifest['model_mode'] = 'mock_acceptance' if mock else 'live_acceptance'
    manifest['run_id'] = case['run_id']
    manifest['acceptance_version'] = ACCEPTANCE_VERSION
    RunStore(run).create(manifest, initial_state())
    return run


def worker(pack_dir, receipt, run_id, mock=False):
    pack = authorize(pack_dir, receipt, mock)
    home = initialize_scope(pack, mock)
    case = next(c for c in pack['cases'] if c['run_id'] == run_id)
    run = init_run(home, case, mock)
    store = RunStore(run)
    with store.locked():
        proof = load(run / 'supervisor-start.json')
        if proof.get('parent_pid') != os.getppid() or (run / 'supervisor-end.json').exists():
            raise ResearchError('ACTIVE_SUPERVISOR_REQUIRED')
        manifest = store.manifest()
        from finrun_data.sec_retrieval_v4 import RetrievalSession
        from finrun_agent.evidence_acceptance_projection import project_request
        indices = [load(ROOT / row['path']) for row in manifest['indices']]
        def factory(**kwargs):
            inner = RetrievalSession(indices, manifest['frozen']['index_hashes'], manifest['frozen']['document_periods'],
                fiscal_years={d['raw_sha256']: d['fiscal_year'] for d in manifest['documents']}, **kwargs)
            return MdaRetrieval(inner, case['allowed'])
        counter = OfficialOfflineCounter()
        requests = run / 'provider'; requests.mkdir(exist_ok=True)
        def transport(nonce, wire):
            number = nonce.split(':')[-1]
            write(requests / (number + '-request.json'), json.loads(wire))
            if mock:
                delay = pack.get('mock_delay_seconds', 0)
                if type(delay) not in (int, float) or not 0 <= delay <= 600:
                    raise ResearchError('INVALID_MOCK_DELAY')
                if delay: time.sleep(delay)
                from run_task_report_mock_v2 import fixture_claims
                phase = workflow.state['phase']
                if phase == 'planner':
                    operations = [] if case['arm'] == 'B_current_MDA' else [
                        {'operation': 'search', 'document_sha256': case['current_sha256'], 'section': 'Item 7',
                         'query': q, 'read_top': 2} for q in ('revenue net sales growth', 'gross margin costs tax', 'cash operations customers payments')]
                    reply = {'questions': [], 'operations': operations}
                elif phase == 'analyst':
                    catalog = workflow.retrieval.catalog()
                    current_period = max(d['report_period'] for d in manifest['documents'])
                    catalog = {key: row for key, row in catalog.items() if current_period in row['supported_periods']}
                    reply = {'action': 'submit', 'claims': fixture_claims(manifest['facts'], manifest['calculations'],
                             catalog, manifest['documents'], [])}
                else:
                    reply = {'decision': 'pass', 'omissions': [], 'reviews': [
                        {'claim_id': c['claim_id'], 'support': 'unknown' if c['type'] == 'unverified' else 'supported',
                         'contradiction': False, 'causal_strength': 'unknown' if c['type'] == 'unverified' else 'appropriate',
                         'notes': 'mock protocol only'} for c in workflow.state['claims']]}
                from finrun_agent.evidence_mda_alias_projection import encode_refs
                for claim in reply.get('claims', []):
                    claim['evidence_refs'] = encode_refs(claim['evidence_refs'], workflow.current_aliases)
                provider = {'model': 'deepseek-flash', 'usage': {'prompt_tokens': counter.count(json.loads(wire)['messages']), 'completion_tokens': 1},
                            'choices': [{'message': {'content': canonical(reply).decode()}, 'finish_reason': 'stop'}]}
                write(requests / (number + '-reply.json'), provider)
                return provider
            # Key lookup happens only after pack+receipt+scope+per-send durable admission.
            import httpx
            key = os.environ.get('DEEPSEEK_API_KEY')
            if not key:
                raise ResearchError('KEY_MISSING_AFTER_ADMISSION')
            raw = bytearray()
            with httpx.Client(trust_env=False, follow_redirects=False, timeout=180) as client:
                with client.stream('POST', 'https://api.deepseek.com/chat/completions', content=wire,
                                   headers={'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'}) as response:
                    write(requests / (number + '-http-metadata.json'), {'status': response.status_code, 'headers': {k: response.headers[k] for k in ('content-type', 'retry-after', 'request-id', 'x-request-id') if k in response.headers}})
                    for block in response.iter_bytes():
                        raw.extend(block)
                        if len(raw) > 2 * 1024 * 1024:
                            raise ResearchError('PROVIDER_REPLY_SIZE_EXCEEDED')
                    with (requests / (number + '-raw-response.json')).open('xb') as stream:
                        stream.write(raw); stream.flush(); os.fsync(stream.fileno())
                    if response.status_code != 200:
                        raise ResearchError('PROVIDER_HTTP_FAILED_NO_RETRY')
            from finrun_agent.model import strict_object
            return strict_object(raw.decode('utf8'), max_bytes=2 * 1024 * 1024)
        workflow = AcceptanceWorkflow(store, factory, transport, Scope(home), counter, project_request)
        # B's one full-MDA preparation is a separately named local operation,
        # not a relaxed old read_section or SDK download operation.
        if case['arm'] == 'B_current_MDA' and not workflow.state.get('b_prepared') and not workflow.state['phase'].startswith('stopped'):
            if case['bulk_source_bytes'] > 16 * 1024 * 1024:
                raise ResearchError('B_PREPARATION_SOURCE_CAP')
            inner = workflow.retrieval.inner
            row = inner._reserve('read', 'prepare_complete_current_mda', {'document_sha256': case['current_sha256']})
            ids = [block for sha, block in case['allowed']]
            inner.read_ids.update(tuple(x) for x in case['allowed'])
            row.update(status='read', block_ids=ids)
            workflow.state.update(b_prepared=True, pending=None, retrieval=inner.snapshot())
            workflow.persist('complete_current_mda_prepared')
        for _ in range(6):
            if (run / 'CANCEL').exists():
                workflow.stop('CANCELLED', 'stopped_cancelled'); break
            if workflow.state['phase'] == 'reviewed' or workflow.state['phase'].startswith('stopped'):
                break
            workflow.step()


def supervise(pack_dir, receipt, run_id, mock=False, timeout=600):
    if type(timeout) not in (int, float) or not 0 < timeout <= 600:
        raise ResearchError('INVALID_DEADLINE')
    pack = authorize(pack_dir, receipt, mock)
    home = initialize_scope(pack, mock)
    case = next(c for c in pack['cases'] if c['run_id'] == run_id)
    run = init_run(home, case, mock)
    store = RunStore(run)
    with store.locked('dispatch.lock'):
        end_path = run / 'supervisor-end.json'
        if end_path.exists() and load(end_path).get('journal_status') == 'unreadable':
            return load(end_path)['terminal_state']
        state = store.load()
        if state['phase'] == 'reviewed' or state['phase'].startswith('stopped'):
            return state
        if (run / 'CANCEL').exists():
            state.update(phase='stopped_cancelled', stop_reason='CANCELLED_BEFORE_START')
            with store.locked(): store.append(state, 'cancelled_before_start')
            return state
        # An unfinished supervisor is never restarted automatically.
        if (run / 'supervisor-start.json').exists():
            raise ResearchError('UNFINISHED_ACCEPTANCE_SUPERVISION')
        write(run / 'supervisor-start.json', {'pack_sha256': digest(pack), 'before': state['ledger'], 'parent_pid': os.getpid(), 'timeout': min(timeout, 600 - state['ledger']['active_seconds'])})
        cmd = [sys.executable, str(Path(__file__).resolve()), 'worker', str(pack_dir), str(receipt), run_id]
        if mock: cmd.append('--mock')
        began = time.monotonic()
        try:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        except OSError:
            with store.locked():
                failed = store.load(); failed.update(phase='stopped_failed', stop_reason='SPAWN_FAILED')
                store.append(failed, 'spawn_failed_no_model_retry')
            write(run / 'supervisor-end.json', {'spawn_failed': True, 'reaped': True, 'automatic_retry': False})
            return failed
        reason = None
        while True:
            if (run / 'CANCEL').exists() or time.monotonic() - began >= min(timeout, 600 - state['ledger']['active_seconds']):
                reason = 'CANCELLED' if (run / 'CANCEL').exists() else 'TIMEOUT'
                proc.kill(); stdout, stderr = proc.communicate(); break
            try:
                stdout, stderr = proc.communicate(timeout=.1); break
            except subprocess.TimeoutExpired:
                pass
        with store.locked():
            try:
                current = store.load()
            except Exception as exc:
                # A kill can interrupt journal fsync/anchor commit. Preserve
                # every byte and forbid replay; do not repair or roll back.
                ledger = copy.deepcopy(state['ledger'])
                scope_status = 'readable'
                try:
                    reservations = RunStore(home).load()['reservations']
                    ledger['sends'] = max(ledger['sends'], sum(key.startswith(run_id + ':') for key in reservations))
                except Exception:
                    scope_status = 'unreadable_no_further_admission'
                ledger['active_seconds'] += time.monotonic() - began
                terminal = {'phase': 'stopped_unknown', 'ledger': ledger, 'stop_reason': 'RUN_JOURNAL_UNREADABLE',
                            'resource_counts_status': 'pre-dispatch lower bounds; send reservations from independent scope if readable'}
                write(end_path, {'worker_pid': proc.pid, 'exit_code': proc.returncode, 'reaped': True,
                                 'reason': reason or 'WORKER_FAILED', 'journal_status': 'unreadable',
                                 'scope_status': scope_status, 'error_type': type(exc).__name__,
                                 'terminal_state': terminal, 'automatic_retry': False})
                return terminal
            current['ledger']['active_seconds'] = max(current['ledger']['active_seconds'], state['ledger']['active_seconds'] + time.monotonic() - began)
            if reason or proc.returncode != 0:
                if not current['phase'].startswith('stopped'):
                    current.update(phase='stopped_unknown' if current.get('pending') else 'stopped_failed', stop_reason=reason or 'WORKER_FAILED')
            if current['ledger']['active_seconds'] >= 600:
                current.update(phase='stopped_budget', stop_reason='ACTIVE_TIME_EXHAUSTED')
            proof = {'worker_pid': proc.pid, 'exit_code': proc.returncode, 'reaped': True, 'reason': reason,
                     'stderr': stderr.decode('utf8', errors='replace')[-4000:], 'automatic_retry': False}
            store.append(current, 'acceptance_supervisor_exit')
            write(run / 'supervisor-end.json', proof)
            return current


def export_run(pack_dir, receipt, run_id, mock=False):
    pack = authorize(pack_dir, receipt, mock)
    home = runtime_home(pack, mock)
    case = next(c for c in pack['cases'] if c['run_id'] == run_id)
    run = home / run_id
    store = RunStore(run)
    with store.locked():
        state, manifest = store.load(), store.manifest()
        if state['phase'] != 'reviewed' or (run / 'CANCEL').exists():
            raise ResearchError('RUN_NOT_REVIEWED')
        from finrun_data.sec_retrieval_v4 import RetrievalSession
        indices = [load(ROOT / row['path']) for row in manifest['indices']]
        retrieval = MdaRetrieval(RetrievalSession(indices, manifest['frozen']['index_hashes'],
            manifest['frozen']['document_periods'], saved=state['retrieval'], minimum_counts={
            key: state['ledger'][key] for key in ('tools', 'searches', 'reads')},
            fiscal_years={d['raw_sha256']: d['fiscal_year'] for d in manifest['documents']}), case['allowed'])
        evidence = retrieval.catalog()
        checkpoint = {'state': {'phase': 'reviewed_experimental', 'claims': state['claims'], 'questions': state['questions'],
                      'available_evidence': sorted(evidence), 'review': {**state['review'], 'claim_ids': [c['claim_id'] for c in state['claims']]}},
                      'ledger': state['ledger']}
        bundle = {'company': manifest['company'], 'documents': manifest['documents'], 'frozen': manifest['frozen'],
                  'facts': manifest['facts'], 'calculations': manifest['calculations'], 'evidence': evidence, 'checkpoint': checkpoint,
                  'provenance': {'model_mode': 'mock' if mock else 'live', 'text_origin': 'mock_fixture' if mock else 'model_generated',
                                 'source_workflow': ACCEPTANCE_VERSION, 'source_journal_head': store.records()[-1]['sha256'],
                                 'review_semantics': 'model review is not independent truth', 'scope_id': pack['scope_id'],
                                 'pack_sha256': digest(pack), 'experiment_arm': case['arm']},
                  'coverage': {'retrieval': retrieval.coverage(), 'operations': state['tool_results'],
                               'comparability': manifest['comparability'], 'whole_filing_reviewed': False,
                               'scope': 'current MDA explanation corpus only; two-period numbers from frozen filings'}}
        checkpoint['binding'] = digest({key: bundle[key] for key in ('frozen', 'facts', 'calculations', 'evidence')})
        write(run / 'report-bundle.json', bundle)
    return run / 'report-bundle.json'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('command', choices=['run', 'worker', 'check', 'cancel', 'status', 'export', 'run-all'])
    parser.add_argument('pack', type=Path)
    parser.add_argument('receipt', type=Path)
    parser.add_argument('run_id', nargs='?')
    parser.add_argument('--mock', action='store_true')
    parser.add_argument('--timeout', type=float, default=600)
    args = parser.parse_args()
    if args.command == 'check':
        manifest = authorize(args.pack, args.receipt, args.mock)
        print(json.dumps({'approved_receipt_valid': True, 'scope': manifest['scope_id']})); return
    if args.command == 'run-all':
        pack = authorize(args.pack, args.receipt, args.mock)
        home = runtime_home(pack, args.mock)
        if (home / 'batch-result.json').exists():
            previous = load(home / 'batch-result.json')
            print(json.dumps(previous['results']))
            return 0 if all(r['phase'] == 'reviewed' for r in previous['results']) else 1
        results = []
        for case in pack['cases']:
            try:
                state = supervise(args.pack, args.receipt, case['run_id'], args.mock, args.timeout)
                results.append({'run_id': case['run_id'], 'phase': state['phase'], 'reason': state['stop_reason']})
            except ResearchError as exc:
                results.append({'run_id': case['run_id'], 'phase': 'not_attempted', 'reason': str(exc)})
        write(home / 'batch-result.json', {'denominator': len(pack['cases']), 'results': results,
              'model_mode': 'mock' if args.mock else 'live'})
        print(json.dumps(results)); return 0 if all(r['phase'] == 'reviewed' for r in results) else 1
    if not args.run_id:
        parser.error('run_id required')
    if args.command == 'worker':
        worker(args.pack, args.receipt, args.run_id, args.mock); return
    if args.command in ('cancel', 'status', 'export'):
        pack = authorize(args.pack, args.receipt, args.mock)
        home = initialize_scope(pack, args.mock)
        case = next(c for c in pack['cases'] if c['run_id'] == args.run_id)
        run = init_run(home, case, args.mock)
        if args.command == 'cancel':
            try: write(run / 'CANCEL', {'explicit_cancel': True})
            except FileExistsError: pass
        elif args.command == 'export':
            print(str(export_run(args.pack, args.receipt, args.run_id, args.mock)))
        else:
            end = run / 'supervisor-end.json'
            if end.exists() and load(end).get('journal_status') == 'unreadable':
                print(json.dumps(load(end)['terminal_state']))
            else:
                print(json.dumps(RunStore(run).load()['ledger']))
        return
    state = supervise(args.pack, args.receipt, args.run_id, args.mock, args.timeout)
    print(json.dumps({'phase': state['phase'], 'ledger': state['ledger'], 'reason': state['stop_reason']}))
    return 0 if state['phase'] == 'reviewed' else 1


if __name__ == '__main__':
    raise SystemExit(main())
