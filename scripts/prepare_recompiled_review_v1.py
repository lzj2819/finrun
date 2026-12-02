"""Freeze four already generated drafts for one Reviewer call each; no network."""
import copy
import hashlib
import json
from decimal import Decimal
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'python'), str(ROOT / 'scripts')]
from finrun_agent.evidence_research_experimental import canonical, digest, ResearchError
from finrun_agent.evidence_run_store import RunStore
from finrun_agent.recompiled_review_v1 import VERSION, SCOPE_ID, PARENT_SCOPE, PARENT_PACK, PARENT_HASH

DIRECTORY = ROOT / 'artifacts/validation/recompiled-review-paid-approval-20261103-r1'
PACKETS = ROOT / 'artifacts/validation/recompiled-review-preparation-20261103-r3'
RUN_IDS = ('AAPL-B_current_MDA', 'AAPL-C_current_MDA', 'MSFT-B_current_MDA', 'MSFT-C_current_MDA')
EXTRA_FILES = (
    'scripts/prepare_recompiled_review_v1.py', 'scripts/recompiled_review_runner_v1.py',
    'scripts/recompiled_review_offline_mock_v1.py', 'scripts/audit_recompiled_review_packets.py',
    'python/finrun_agent/recompiled_review_v1.py',
    'python/finrun_agent/evidence_claim_scope_compiler_v1.py',
    'python/finrun_agent/evidence_draft_compiler_v2.py',
    'python/finrun_data/source_period_context_v1.py', 'python/finrun_data/source_period_context_v2.py',
    'contracts/financial-evidence-model-draft.v1.schema.json',
    'contracts/financial-evidence-model-draft.v2.schema.json',
    'tests/python/test_evidence_claim_scope_compiler_v1.py',
    'tests/python/test_evidence_draft_compiler_v2.py',
    'tests/python/test_source_period_context_v1.py', 'tests/python/test_source_period_context_v2.py',
    'tests/python/test_evidence_draft_context_notes_v2.py',
    'tests/python/test_recompiled_review_runner_v1.py',
    'docs/evidence/financial-evidence-r3-paid-results-20261103.json',
    'docs/implementation/financial-evidence-recompiled-review-design-20261103.md',
    'artifacts/validation/recompiled-review-preparation-20261103-r3/independent-wire-audit.json',
)


def load(path):
    return json.loads(path.read_bytes())


def file_row(path):
    path = path.resolve()
    if not path.is_relative_to(ROOT.resolve()):
        raise ResearchError('PACK_PATH_OUTSIDE_WORKSPACE')
    return {'path': path.relative_to(ROOT).as_posix(), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}


def expected_manifest():
    from evidence_bc_fixed_runner_v3 import verify_pack
    parent = verify_pack(PARENT_PACK)
    if digest(parent) != PARENT_HASH:
        raise ResearchError('PARENT_PACK_CHANGED')
    old = RunStore(ROOT / 'artifacts/acceptance/evidence-current-mda-bc-20261102-financial-evidence-executable-approval-20261102-r8').load()
    first_bc = RunStore(ROOT / 'artifacts/acceptance/evidence-current-mda-bc-continuation-20261103-r1').load()
    r3 = RunStore(ROOT / 'artifacts/acceptance' / PARENT_SCOPE).load()
    diagnostic = load(ROOT / 'artifacts/validation/financial-evidence-provider-retry-20261103-r1/usage-reconciliation.json')
    sends = old['ledger']['sends'] + first_bc['ledger']['sends'] + r3['ledger']['sends'] + diagnostic['new_scope_posts']
    previous = (Decimal(old['reservations']['AAPL-B_current_MDA:1']['reserved_usd']) +
                Decimal(first_bc['actual_cost_usd']) + Decimal(r3['actual_cost_usd']) +
                Decimal(diagnostic['estimated_peak_cost_usd']))
    if (sends != 19 or previous != Decimal('0.0798366') or r3['pending'] is not None or
            first_bc['pending'] is not None or old['pending'] != 'AAPL-B_current_MDA:1'):
        raise ResearchError('CUMULATIVE_AUTHORIZATION_CHANGED')
    paths = {ROOT / row['path'] for row in parent['files']}
    paths.update(ROOT / path for path in EXTRA_FILES)
    paths.update((PARENT_PACK / 'pack.json', PARENT_PACK / 'seal.json'))
    cases, measurements = [], []
    for run_id in RUN_IDS:
        path = PACKETS / (run_id + '.json')
        packet = load(path)
        wire = bytes.fromhex(packet['wire_hex'])
        m = packet['measurement']
        if (packet['run_id'] != run_id or packet['parent_scope_id'] != PARENT_SCOPE or
                packet['source_workflow'] != VERSION or packet['inherited_ledger']['sends'] != 2 or
                packet['inherited_ledger']['active_seconds'] >= 600 or
                m['role'] != 'reviewer' or not m['capacity_passed_locally'] or
                m['offline_tokens'] + 128 > 24000 or len(wire) > 524288 or
                m['wire_bytes'] != len(wire) or hashlib.sha256(wire).hexdigest() != packet['wire_sha256']):
            raise ResearchError('REVIEW_PACKET_NOT_READY')
        for row in packet['source_files']:
            source = ROOT / row['path']
            if file_row(source) != row:
                raise ResearchError('REVIEW_SOURCE_CHANGED')
            paths.add(source)
        paths.add(path)
        cases.append({'run_id': run_id, 'packet_path': path.relative_to(ROOT).as_posix(),
                      'packet_sha256': hashlib.sha256(path.read_bytes()).hexdigest()})
        measurements.append({'run_id': run_id, **copy.deepcopy(m)})
    return {'version': 'recompiled-review-paid-pack.1', 'operation_version': VERSION,
            'scope_id': SCOPE_ID, 'parent_scope_id': PARENT_SCOPE, 'parent_pack_sha256': PARENT_HASH,
            'ready_for_approval': True, 'allowance_usd': '0.12', 'cases': cases,
            'limits': {'sends': 4, 'per_run_new_sends': 1, 'per_run_total_sends': 6,
                       'per_run_active_seconds': 600, 'tools': 32, 'searches': 8, 'reads': 12,
                       'wire_bytes': 524288, 'input_tokens': 24000, 'output_tokens': 4096,
                       'local_input_headroom_tokens': 128},
            'authorization_history': {'previous_sends': 19, 'previous_known_and_unknown_usd': str(previous),
                'old_pending_usd': '0.0121152', 'original_max_sends': 24, 'original_allowance_usd': '0.30',
                'with_this_operation_max_sends': 23, 'with_this_operation_max_estimate_and_reserve_usd': '0.1998366'},
            'billing': {'input_peak_usd_per_million': '0.30', 'output_usd_per_million': '1.20',
                        'source': 'https://api-docs.deepseek.com/quick_start/pricing/',
                        'account_hard_cap_guaranteed': False, 'unknown_no_refund_no_retry': True},
            'model_alias': 'deepseek-flash', 'published_model_version': 'DeepSeek-V4.1-Flash-1017',
            'dependencies': copy.deepcopy(parent['dependencies']), 'measurements': measurements,
            'semantics': 'existing live Analyst drafts + source-bound program recompilation + one Reviewer each; not same-version end-to-end B/C or accuracy',
            'files': [file_row(path) for path in sorted(paths)]}


def main():
    pack = expected_manifest()
    DIRECTORY.mkdir(exist_ok=False)
    objects = {'pack.json': pack, 'seal.json': {'pack_sha256': digest(pack)},
               'receipt-template.json': {'pack_sha256': digest(pack), 'scope_id': SCOPE_ID,
                                        'allowance_usd': '0.12', 'mode': 'live', 'approved': False,
                                        'confirmation_record': None}}
    for name, value in objects.items():
        with (DIRECTORY / name).open('xb') as stream:
            stream.write(canonical(value))
    print(json.dumps({'pack': DIRECTORY.relative_to(ROOT).as_posix(), 'pack_sha256': digest(pack)}))


if __name__ == '__main__':
    main()
