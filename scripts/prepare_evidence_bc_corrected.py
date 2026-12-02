"""Freeze a corrected candidate; this preparer never loads keys or sends HTTP."""
import copy
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'python'))
from finrun_agent.evidence_research_experimental import canonical, digest
from finrun_agent.evidence_bc_candidate_workflow import CANDIDATE_VERSION

EXTRA_FILES = [
    'python/finrun_agent/evidence_continuation_scope.py',
    'python/finrun_agent/evidence_bc_candidate_adapter.py',
    'python/finrun_agent/evidence_bc_candidate_projection.py',
    'python/finrun_agent/evidence_bc_candidate_workflow.py',
    'scripts/evidence_bc_corrected_runner.py',
    'scripts/prepare_evidence_bc_corrected.py',
    'scripts/test_evidence_bc_candidate_capacity_offline.py',
    'scripts/test_evidence_bc_candidate_regressions_offline.py',
    'artifacts/validation/continuation-candidate-offline-20261103-r1/capacity-results.json',
]


def expected_manifest():
    source = json.loads((ROOT / 'artifacts/validation/financial-evidence-executable-approval-20261102-r8/pack.json').read_bytes())
    if digest(source) != 'ced9a9c3deb787b8fe9b34b534929f36cf223b8ab332072c9bd7c7b7ad418b37':
        raise ValueError('ORIGINAL_PACK_CHANGED')
    result = copy.deepcopy(source)
    result.update(scope_id='evidence-current-mda-bc-corrected-20261103-r1',
                  allowance_usd='0.2521857', candidate_version=CANDIDATE_VERSION)
    result['limits']['sends'] = 13
    result['billing']['theoretical_max_usd'] = '0.1574976'
    result['authorization_history'] = {
        'prior_sends': 11, 'prior_reserved_and_estimated_usd': '0.0478143',
        'original_allowance_usd': '0.30', 'original_max_sends': 24,
        'old_pending_usd': '0.0121152', 'prior_known_peak_estimate_usd': '0.0356991',
    }
    for case in result['cases']:
        case['manifest']['candidate_version'] = CANDIDATE_VERSION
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
    destination = ROOT / 'artifacts/validation/financial-evidence-bc-corrected-approval-20261103-r1'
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
