"""Offline 2.2 outbound review from retained, hash-verified frozen inputs.

No key/config, provider client, Docker, financial source or network access.
"""
from __future__ import annotations
import argparse
import asyncio
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'python'))
from finrun_agent.model import canonical
from finrun_agent.research_validation import document_hash
from finrun_agent.research_v22 import ROLES, WORKFLOW_VERSION, PROMPT_VERSION
from finrun_agent.research_v22.__main__ import MockModel
from finrun_agent.research_v22.tools import ResearchToolSession
from finrun_agent.research_v22.prompts import build_node_request, prompt_manifest
from finrun_agent.research_v22.validation import ContractError, validate_node_output
from finrun_agent.research_v22.semantics import binding_for, semantic_catalog
from finrun_tools.research import execute_request


async def prepare():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--image', required=True)
    args = parser.parse_args()
    uid = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex[:6]
    folder = ROOT / 'artifacts/validation' / ('agent-a22-live-review-' + uid)
    folder.mkdir()
    original = ROOT / 'docs/evidence/agent-a1-live-payload-review-20261023T032817Z-287517.json'
    prior = json.loads(original.read_text(encoding='utf-8'))
    review = {'id': uid, 'proposal_only': True, 'workflow_version': WORKFLOW_VERSION,
        'prompt_version': PROMPT_VERSION, 'image_id': args.image,
        'source_review': original.relative_to(ROOT).as_posix(), 'source_review_sha256': hashlib.sha256(original.read_bytes()).hexdigest(),
        'endpoint': 'https://api.deepseek.com/chat/completions', 'model': 'deepseek-flash',
        'purpose': 'Evaluate remediated single-agent planning/compiler, evidence-bound interpretations, per-item review and deterministic final reports.',
        'scope_proposed': 'agent-a22-live-20261023', 'max_runs_proposed': 3,
        'max_send_reservations_proposed': 18, 'per_run_max_sends': 6, 'per_run_active_seconds': 600,
        'failed_reservations_refunded': False, 'capacity_profile': {'max_output_tokens': 393216, 'request_bytes': 524288, 'response_bytes': 2097152, 'tool_batches_max': 32}, 'external_model_calls': 0, 'external_source_requests': 0,
        'payload_categories': ['Versioned instructions and closed JSON schemas',
            'Company identity and selected existing frozen native-currency financial metrics or null',
            'Formula IDs, exact fiscal intervals, dependency field definitions/scope/currency, evidence IDs and comparability states',
            'Validated plan, model-produced findings and per-interpretation review; bounded program-owned repair feedback'],
        'excluded': ['API keys in JSON/prompts', 'User login tokens', 'Database/checkpoint DSNs', 'Raw source HTML/PDF/Base64'],
        'examples_note': 'Frozen data are actual retained inputs; subsequent documents are illustrative deterministic MockModel outputs, not provider results. Actual later requests depend on validated model choices within the same data categories and schema limits. Preview run IDs change at dispatch.',
        'budget_note': 'A fresh explicit approval and durable scope are required. The exhausted agent-a1-live-20261023 and history-live-20261020 scopes are not reusable. Runtime 2.2 live dispatch remains blocked pending fresh approval and a separately bound durable scope; all three run slots in both earlier agent scopes are exhausted.',
        'prompts': {role: prompt_manifest(role) for role in ROLES}, 'cases': []}
    for source in prior['cases']:
        market, sha = source['market'], source['frozen_hash']
        raw = (ROOT / '.cache/agent-a1-live-artifacts/history/objects' / sha[:2] / sha).read_bytes()
        if hashlib.sha256(raw).hexdigest() != sha:
            raise RuntimeError('Retained frozen input hash mismatch')
        frozen = json.loads(raw)
        session = ResearchToolSession.from_snapshot(frozen, snapshot_id='preview-' + market + '-new-run', input_hash=sha)
        docs, results, examples = {}, [], []
        mock = MockModel(review['model'])
        for role in ROLES:
            kwargs = {'model': review['model'], 'context': session.context, 'tool_session': session,
                'plan': docs.get('planner'), 'findings': docs.get('analyst'),
                'tool_results': results if role != 'planner' else None}
            payload = build_node_request(role, **kwargs)
            variants = [('normal', payload), ('invalid-output-repair', build_node_request(role, **kwargs,
                repair_error=ContractError('RESEARCH_NODE_SCHEMA'), repair_feedback={'path': 'document', 'allowed': []}))]
            for kind, value in variants:
                encoded = canonical(value) + b'\n'
                path = folder / (market.lower() + '-' + role + '-' + kind + '.json')
                path.write_bytes(encoded)
                examples.append({'role': role, 'kind': kind, 'path': path.relative_to(ROOT).as_posix(),
                    'sha256': hashlib.sha256(encoded).hexdigest(), 'bytes': len(encoded)})
            response = await mock.complete(payload)
            value = json.loads(response['message']['content'])
            if role == 'analyst':
                # Exercise the new interpretation/check fields in the concrete
                # review, rather than showing only empty mock arrays.
                available = next((f for f in value['facts'] if all(session.context.subjects[r].state == 'available' for r in f['metric_refs'])), None)
                if available:
                    catalog = semantic_catalog(session._data, available['metric_refs'])
                    value['interpretations'] = [{'interpretation_id': 'formula_example',
                        'kind': 'accounting_relation', 'usage': 'definition', 'text': None,
                        'supports_claim_ids': [available['claim_id']],
                        'metric_bindings': [binding_for(r, catalog) for r in available['metric_refs']],
                        'limitations': ['现有数据不包含经营原因。']}]
            elif role == 'reviewer':
                value['interpretation_checks'] = [{'interpretation_id': item['interpretation_id'],
                    'metric_bindings': item['metric_bindings'], 'formula_period': 'pass',
                    'comparability': 'not_applicable', 'evidence_support': 'pass',
                    'limitations': 'pass', 'no_hypothesis': 'pass',
                    'rationale': '合成审查示例：已按程序口径核对。'} for item in docs['analyst']['interpretations']]
            checked = validate_node_output(role, value, session, plan=docs.get('planner'), findings=docs.get('analyst'))
            docs[role] = checked.model_dump(mode='json')
            if role == 'planner':
                results = [execute_request(p['tool_name'], p) for p in session.prepare_requests(checked)]
        revision = {**docs['reviewer'], 'status': 'revise', 'issues': [{'issue_id': 'coverage',
            'target_id': 'findings', 'code': 'insufficient_coverage', 'action': 'repair', 'detail': '请复核问题覆盖。'}]}
        value = build_node_request('analyst', model=review['model'], context=session.context, tool_session=session,
            plan=docs['planner'], findings=docs['analyst'], review=revision, tool_results=results,
            repair_error=ContractError('RESEARCH_REVIEW_REVISION'))
        encoded = canonical(value) + b'\n'
        path = folder / (market.lower() + '-analyst-review-revision.json')
        path.write_bytes(encoded)
        examples.append({'role': 'analyst', 'kind': 'review-revision', 'path': path.relative_to(ROOT).as_posix(),
            'sha256': hashlib.sha256(encoded).hexdigest(), 'bytes': len(encoded)})
        review['cases'].append({'market': market, 'company': frozen['company'], 'frozen_hash': sha,
            'source_run': source['source_run'], 'selected_metric_count': len({r for q in docs['planner']['questions'] for r in q['required_metric_refs']}), 'tool_batches': len(docs['planner']['tool_intents']), 'examples': examples})
    path = ROOT / 'docs/evidence' / ('agent-a22-live-payload-review-' + uid + '.json')
    with path.open('x', encoding='utf-8') as out:
        json.dump(review, out, ensure_ascii=False, indent=2)
        out.write('\n')
    print(json.dumps({'review': path.relative_to(ROOT).as_posix(), 'samples': sum(len(c['examples']) for c in review['cases']),
                      'external_model_calls': 0}, ensure_ascii=False))


if __name__ == '__main__':
    asyncio.run(prepare())
