"""Freeze the 2026-10-26 three-market 2.8 live artifacts into a replay fixture.

Source: artifacts/validation/agent-a28-reading3-live-20261026T083756Z-132e59
(deepseek-flash live runs, reading3 scope). The fixture replays the compiled
planner/analyst/reviewer documents through accept_node against the frozen
inputs. It is a REPLAY: it proves contract/compiler stability, not new model
quality. The reviewer dispatch context's wire bytes are not in the repository;
the test rebuilds the request deterministically and re-derives its hashes.

Regenerate only from a new live validation round:

  python scripts/generate_research28_regressions.py
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'python'))

SOURCE = ROOT / 'artifacts/validation/agent-a28-reading3-live-20261026T083756Z-132e59'
OUT = ROOT / 'contracts/fixtures/research-2.8-live-regressions.json'
MARKETS = ('CN', 'HK', 'US')
ROLES = ('planner', 'analyst', 'reviewer')


def load(path):
    return json.loads(path.read_text(encoding='utf-8'))


def find_offline_audit():
    best = None
    for path in sorted(SOURCE.glob('offline-audit-*.json')):
        data = load(path)
        cases = {case['market']: case for case in data.get('cases', []) if isinstance(case, dict)}
        if set(cases) == set(MARKETS):
            best = cases
    if best is None:
        raise SystemExit('no offline audit covers all three markets')
    return best


def sends_by_role(responses):
    out = {}
    for row in responses:
        parts = row.get('step', '').split('_')
        if len(parts) >= 3 and parts[0] == 'r' and parts[1] in ROLES:
            out.setdefault(parts[1], []).append(
                {'step': row['step'], 'usage': row.get('usage'), 'request_bytes': row.get('request_audit', {}).get('request_bytes'),
                 'input_hash': row.get('request_audit', {}).get('input_hash'),
                 'finish_reason': row.get('finish_reason')})
    return out


def main() -> int:
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    audit_cases = find_offline_audit()
    manifest_path = SOURCE / 'manifest.json'
    cases = {}
    for market in MARKETS:
        detail = load(SOURCE / f'{market}-detail.json')
        report = detail['data']['report']
        research = report['research']
        binding = research['planner']['binding']
        frozen = load(SOURCE / 'frozen-inputs' / f'{market}.json')
        from finrun_tools.history_metrics import digest
        if digest(frozen) != binding['input_hash']:
            raise SystemExit(f'{market}: frozen input digest does not match the recorded binding')
        reviewer_source = research['reviewer'].get('source')
        if not isinstance(reviewer_source, dict) or 'model_ref' not in reviewer_source:
            raise SystemExit(f'{market}: compiled reviewer source missing')
        metadata = report['metadata']
        refs = metadata.get('model_refs', [])
        node_refs = metadata.get('node_refs', {})
        if len(refs) == len(ROLES) and set(node_refs) == set(ROLES):
            model_refs = dict(zip(ROLES, refs))
        else:
            # Repairs happened; planner/analyst refs are bookkeeping-only, the
            # reviewer ref is authoritative and comes from the compiled source.
            model_refs = {'planner': refs[0], 'analyst': refs[-2], 'reviewer': reviewer_source['model_ref']}
        sends = sends_by_role(audit_cases[market]['responses'])
        if 'reviewer' not in sends:
            raise SystemExit(f'{market}: reviewer send missing from audit')
        cases[market] = {
            'run_id': detail['run'].get('id', ''),
            'frozen': frozen,
            'binding': binding,
            'documents': {role: research[role] for role in ROLES},
            'model_refs': model_refs,
            'node_refs': node_refs,
            'reviewer_model_step': sends['reviewer'][-1]['step'],
            'model_sends': sends,
        }
        print(market, 'sends per role:', {k: len(v) for k, v in sends.items()})
    fixture = {
        'schema_version': 'research-2.8-live-regressions.1',
        'source_manifest': 'agent-a28-reading3-live-20261026T083756Z-132e59',
        'source_manifest_sha256': hashlib.sha256(manifest_path.read_bytes()).hexdigest() if manifest_path.exists() else '',
        # Era of the SOURCE run: the prompt version the live bytes were
        # produced under. The replay test pins request/document bytes only
        # while the current PROMPT_VERSION matches this era.
        'prompt_version': 'research-nodes.2.8',
        'note': 'Replay of compiled 2026-10-26 live artifacts (deepseek-flash). Proves contract and compiler stability only; not new model-quality evidence.',
        'cases': cases,
    }
    OUT.write_text(json.dumps(fixture, ensure_ascii=False, indent=1, sort_keys=True) + '\n', encoding='utf-8')
    print('wrote', OUT, OUT.stat().st_size, 'bytes')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
