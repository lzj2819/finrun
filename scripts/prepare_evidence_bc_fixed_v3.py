"""Freeze a corrected candidate; this preparer never loads keys or sends HTTP."""
import copy
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'python'))
from finrun_agent.evidence_research_experimental import canonical, digest
from finrun_agent.evidence_bc_candidate_workflow_v2 import CANDIDATE_VERSION
from finrun_agent.evidence_bc_candidate_adapter_v2 import CANDIDATE_PROMPT_VERSION
from finrun_agent.evidence_workflow_v4 import VERSION as WORKFLOW_SCHEMA_VERSION

EXTRA_FILES = ['python/finrun_agent/evidence_continuation_scope.py', 'python/finrun_agent/evidence_bc_candidate_adapter_v2.py', 'python/finrun_agent/evidence_bc_candidate_projection_v2.py', 'python/finrun_agent/evidence_bc_candidate_workflow_v2.py', 'python/finrun_agent/evidence_terminology_checks_v1.py', 'python/finrun_agent/evidence_reading_acceptance_v3.py', 'contracts/schemas/financial-evidence-reading.acceptance.v3.schema.json', 'scripts/export_evidence_acceptance_reading_v3.py', 'scripts/evidence_bc_fixed_runner_v3.py', 'scripts/prepare_evidence_bc_fixed_v3.py', 'scripts/test_evidence_bc_candidate_v2_capacity_offline.py', 'scripts/test_evidence_bc_candidate_v2_regressions_offline.py', 'tests/python/test_evidence_bc_candidate_v2_templates.py', 'tests/python/test_evidence_bc_candidate_v2_boundaries.py', 'tests/python/test_evidence_terminology_checks_v1.py', 'tests/python/test_evidence_reading_acceptance_v3.py', 'artifacts/validation/financial-evidence-specific-fixes-20261103-r1/unittest-r3-result.json', 'artifacts/acceptance/evidence-current-mda-bc-20261102-financial-evidence-executable-approval-20261102-r8/anchor.json', 'artifacts/acceptance/evidence-current-mda-bc-20261102-financial-evidence-executable-approval-20261102-r8/manifest.json', 'artifacts/acceptance/evidence-current-mda-bc-continuation-20261103-r1/anchor.json', 'artifacts/acceptance/evidence-current-mda-bc-continuation-20261103-r1/manifest.json', 'artifacts/validation/financial-evidence-provider-retry-20261103-r1/usage-reconciliation.json', 'artifacts/validation/continuation-candidate-v2-offline-20261103-r1/4da02f0156b44abc9dcb3454ab875f6a/capacity-results.json']


def expected_manifest():
    from decimal import Decimal
    from finrun_agent.evidence_run_store import RunStore
    original_scope = RunStore(ROOT / 'artifacts/acceptance/evidence-current-mda-bc-20261102-financial-evidence-executable-approval-20261102-r8').load()
    failed_scope = RunStore(ROOT / 'artifacts/acceptance/evidence-current-mda-bc-continuation-20261103-r1').load()
    diagnostic = json.loads((ROOT / 'artifacts/validation/financial-evidence-provider-retry-20261103-r1/usage-reconciliation.json').read_bytes())
    prior_sends = original_scope['ledger']['sends'] + failed_scope['ledger']['sends'] + diagnostic['new_scope_posts']
    total = (Decimal(failed_scope['actual_cost_usd']) + Decimal(diagnostic['estimated_peak_cost_usd']) +
             Decimal(original_scope['reservations']['AAPL-B_current_MDA:1']['reserved_usd']))
    if (prior_sends != 11 or total != Decimal('0.0478143') or failed_scope['pending'] is not None or
            original_scope['pending'] != 'AAPL-B_current_MDA:1'):
        raise ValueError('PRIOR_ACCEPTANCE_BUDGET_CHANGED')
    source = json.loads((ROOT / 'artifacts/validation/financial-evidence-executable-approval-20261102-r8/pack.json').read_bytes())
    if digest(source) != 'ced9a9c3deb787b8fe9b34b534929f36cf223b8ab332072c9bd7c7b7ad418b37':
        raise ValueError('ORIGINAL_PACK_CHANGED')
    result = copy.deepcopy(source)
    result.update(scope_id='evidence-current-mda-bc-corrected-20261103-r3',
                  allowance_usd='0.2521857', candidate_version=CANDIDATE_VERSION)
    result['limits']['sends'] = 13
    result['limits']['local_input_headroom_tokens'] = 128
    result['reading_version'] = 'financial-evidence-reading.acceptance.3'
    result['billing']['theoretical_max_usd'] = '0.1574976'
    result['authorization_history'] = {
        'prior_sends': 11, 'prior_reserved_and_estimated_usd': '0.0478143',
        'original_allowance_usd': '0.30', 'original_max_sends': 24,
        'old_pending_usd': '0.0121152', 'prior_known_peak_estimate_usd': '0.0356991',
    }
    for case in result['cases']:
        case['manifest']['candidate_version'] = CANDIDATE_VERSION
        case['manifest']['frozen']['candidate_prompt_version'] = CANDIDATE_PROMPT_VERSION
        case['manifest']['frozen']['schema_version'] = WORKFLOW_SCHEMA_VERSION
    result['measurements'] = json.loads((ROOT / EXTRA_FILES[-1]).read_bytes())
    if len(result['measurements']) != 12 or not all(
        r['measurement']['capacity_passed_locally'] for r in result['measurements']):
        raise ValueError('CANDIDATE_CAPACITY_NOT_READY')
    result['risks_to_approve'] += [
        'Changed prompt and lossless table metadata encoding require new explicit approval; earlier live batch0/4 passed.',
        'Remaining13 sends allow12 baseline sends plus one supplement/repair; no guarantee all4 cases finish.',
        'Offline Reviewer claims are fixtures, not proven financial quality or future request capacity.',
    ]
    for name in EXTRA_FILES:
        result['files'].append({'path': name, 'sha256': hashlib.sha256((ROOT / name).read_bytes()).hexdigest()})
    return result


def main():
    manifest = expected_manifest()
    destination = ROOT / 'artifacts/validation/financial-evidence-bc-corrected-approval-20261103-r3'
    destination.mkdir(exist_ok=False)
    objects = {'pack.json': manifest, 'seal.json': {'pack_sha256': digest(manifest)},
               'receipt-template.json': {'pack_sha256': digest(manifest), 'scope_id': manifest['scope_id'],
                                        'allowance_usd': manifest['allowance_usd'], 'mode': 'live',
                                        'approved': False, 'confirmation_record': None}}
    for name, value in objects.items():
        with (destination / name).open('xb') as stream:
            stream.write(canonical(value))
    print(json.dumps({'pack_sha256': digest(manifest), 'scope_id': manifest['scope_id'], 'live_approved': False}))


if __name__ == '__main__':
    main()
