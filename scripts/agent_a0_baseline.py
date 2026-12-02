"""Run A0 offline contracts/legacy tests and preserve a new evidence directory.

No application tasks, source requests, model sends or service mutations are made.
Use --group to bound a failing dependency to one test group.
"""
from __future__ import annotations

import argparse
import copy
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
from pathlib import Path
import subprocess
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
DRAFT = ROOT / 'contracts/drafts/agent-research-v2'
GROUPS = {
    'contracts': ['test_agent_research_drafts'],
    'financial': ['test_history_metrics', 'test_history_reports', 'test_contract_schema'],
    'history': ['test_history_data', 'test_history_analysis', 'test_history_hk_mapping', 'test_history_identity', 'test_history_quota', 'test_history_worker'],
    'graph': ['test_history_workflow'],
}

CHILD = r'''
import faulthandler, json, sys, unittest
faulthandler.enable()
faulthandler.dump_traceback_later(25, exit=True)
sys.path.insert(0, str(__import__('pathlib').Path.cwd() / 'tests/python'))
suite = unittest.defaultTestLoader.loadTestsFromNames(sys.argv[1:])
class RecordedResult(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.records = {}
    def addSuccess(self, test):
        super().addSuccess(test)
        self.records[test.id()] = 'passed'
    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self.records[test.id()] = 'skipped: ' + reason
    def addFailure(self, test, err):
        super().addFailure(test, err)
        self.records[test.id()] = 'failed'
    def addError(self, test, err):
        super().addError(test, err)
        self.records[test.id()] = 'error'
    def addSubTest(self, test, subtest, err):
        super().addSubTest(test, subtest, err)
        if err is not None:
            self.records[test.id()] = 'failed'
result = unittest.TextTestRunner(verbosity=2, resultclass=RecordedResult).run(suite)
print('A0_RESULTS_JSON=' + json.dumps({'tests_run': result.testsRun, 'failures': len(result.failures), 'errors': len(result.errors), 'skips': len(result.skipped), 'tests': result.records}, sort_keys=True))
sys.exit(0 if result.wasSuccessful() else 1)
'''


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def characterize_current_behavior(output: Path) -> None:
    """Save actual current-v1 accept/reject examples over synthetic data."""
    sys.path.insert(0, str(ROOT / 'tests/python'))
    from test_history_reports import inputs
    from finrun_agent.history_reports import validate_claims
    from finrun_agent.reports import ReportValidationError
    from finrun_tools.history import supplemental
    data, basics, claims, metadata, evidence = inputs()
    examples = []
    for name in ['valid_observation', 'nonempty_hypothesis', 'fabricated_amount', 'fabricated_reference', 'unstructured_explanation']:
        candidate = copy.deepcopy(claims)
        if name == 'nonempty_hypothesis':
            candidate['hypotheses'] = [{'cause': 'unsupported operating cause'}]
        elif name == 'fabricated_amount':
            candidate['observations'][0]['value_decimal'] = '999'
        elif name == 'fabricated_reference':
            candidate['observations'][0]['evidence_ids'] = ['invented']
        elif name == 'unstructured_explanation':
            candidate['interpretation'] = 'Any free-form explanation is outside the v1 contract.'
        try:
            accepted = validate_claims(candidate, evidence)
            outcome = {'accepted': True, 'validated_subjects': accepted}
        except ReportValidationError as exc:
            outcome = {'accepted': False, 'error_code': exc.code}
        examples.append({'name': name, 'claims': candidate, 'actual_result': outcome})
    selected = basics['periods'][0]
    value = {
        'provenance': 'synthetic controlled test fixture; not real company data or a formal report',
        'workflow_version': metadata['workflow_version'],
        'prompt_version': metadata['prompt_version'],
        'display_period_count': len(basics['periods']),
        'latest_metrics': selected,
        'latest_rules': basics['rules'],
        'supplemental': {name: supplemental(data, name) for name in ['history_cashflow_analysis', 'history_debt_analysis']},
        'examples': examples,
    }
    (output / 'current-behavior.synthetic.json').write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--group', choices=list(GROUPS), action='append')
    args = parser.parse_args()
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex[:6]
    output = ROOT / 'artifacts/validation' / ('agent-a0-' + stamp)
    output.mkdir(parents=True, exist_ok=False)
    files = set(DRAFT.rglob('*.json')) | set(DRAFT.rglob('*.md'))
    for relative, pattern in [('python/finrun_agent', '*.py'), ('python/finrun_tools', '*.py'), ('python/finrun_data', '*.py'), ('tests/python', 'test_history*.py'), ('contracts/schemas', '*.json'), ('contracts/fixtures', 'history*.json')]:
        files.update((ROOT / relative).glob(pattern))
    files.update([Path(__file__).resolve(), ROOT / 'tests/python/test_agent_research_drafts.py', ROOT / 'tests/python/test_contract_schema.py', ROOT / 'deploy/requirements-agent.txt'])
    manifest = {
        'stage': 'A0_offline_candidate_contracts_and_current_baseline',
        'created_at': datetime.now(timezone.utc).isoformat(),
        'python': sys.version,
        'dependencies': {},
        'source_hashes': {p.relative_to(ROOT).as_posix(): sha(p) for p in sorted(files)},
        'runtime_changed': False,
        'external_source_requests': 0,
        'external_model_calls': 0,
        'scope': 'Existing controlled tests and structural draft validation, not new-agent acceptance or real PostgreSQL/Docker verification.',
        'groups': [],
    }
    for name in ['langgraph', 'openai', 'jsonschema']:
        try:
            manifest['dependencies'][name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            manifest['dependencies'][name] = None
    known = {}
    for name in args.group or GROUPS:
        command = [sys.executable, '-c', CHILD, *GROUPS[name]]
        log = output / (name + '.log')
        try:
            result = subprocess.run(command, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=35)
            raw = result.stdout
            exit_code = result.returncode
        except subprocess.TimeoutExpired as exc:
            raw = exc.stdout or b''
            exit_code = 'timeout_35s'
        log.write_bytes(raw)
        row = {'name': name, 'modules': GROUPS[name], 'exit_code': exit_code, 'log': log.name}
        for line in raw.decode('utf-8', errors='replace').splitlines():
            if line.startswith('A0_RESULTS_JSON='):
                row['result'] = json.loads(line.split('=', 1)[1])
                known.update(row['result']['tests'])
        manifest['groups'].append(row)
        # Persist partial results even if a later group cannot complete.
        (output / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    matrix = json.loads((DRAFT / 'evaluation-matrix.json').read_text(encoding='utf-8'))
    for case in matrix['cases']:
        if case['existing_test'] in known:
            case['a0_status'] = known[case['existing_test']]
        elif case['a0_status'] == 'pending_execution':
            case['a0_status'] = 'not_completed_or_not_selected'
    (output / 'evaluation-results.json').write_text(json.dumps(matrix, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    characterize_current_behavior(output)
    manifest['artifact_hashes'] = {p.name: sha(p) for p in output.iterdir() if p.name != 'manifest.json'}
    (output / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'artifact_dir': output.relative_to(ROOT).as_posix(), 'groups': [{key: value for key, value in row.items() if key != 'result'} for row in manifest['groups']]}, ensure_ascii=False))
    return 0 if all(row['exit_code'] == 0 for row in manifest['groups']) else 1


if __name__ == '__main__':
    raise SystemExit(main())
