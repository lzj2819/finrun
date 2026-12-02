"""Read-only/offline diagnostics for the approved 2.1 live acceptance.

No SDK client, network, new run, budget edit or change to original manifests.
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'python'))
from finrun_agent.model import canonical, strict_object, MAX_MODEL_JSON_BYTES
from finrun_agent.research_v21.tools import ResearchToolSession
from finrun_agent.research_v21.prompts import build_node_request
from finrun_tools.history_metrics import digest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--folder', required=True)
    args = parser.parse_args()
    folder = Path(args.folder).resolve()
    base = ROOT / '.cache/agent-a21-live-artifacts/history/objects'
    manifest = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))
    record = {'created_at': datetime.now(timezone.utc).isoformat(), 'external_model_calls': 0,
        'original_manifest_sha256': hashlib.sha256((folder / 'manifest.json').read_bytes()).hexdigest(),
        'original_manifest_result': manifest['result'], 'budget': manifest['durable_budget'],
        'scope': 'Offline reconstruction only; compact projections are experiments, not deployed or live-tested fixes.',
        'cases': [], 'provider_usage': {'prompt_tokens': 0, 'completion_tokens': 0, 'total_tokens': 0}}

    def obj(ref):
        raw = (base / ref[:2] / ref).read_bytes()
        if hashlib.sha256(raw).hexdigest() != ref:
            raise ValueError('Artifact hash mismatch')
        return json.loads(raw)

    for market in ('CN', 'HK', 'US'):
        detail = json.loads((folder / (market + '-detail.json')).read_text(encoding='utf-8'))
        run = detail['run']
        source = json.loads((folder / 'frozen-inputs' / (market + '.json')).read_text(encoding='utf-8'))
        session = ResearchToolSession.from_snapshot(source, snapshot_id=run['id'], input_hash=digest(source))
        case = {'market': market, 'run_id': run['id'], 'status': run['status'],
            'sends_reserved': run['model_budget_used'], 'active_elapsed_us': run['active_elapsed_us'],
            'error_code': detail.get('error_code'), 'nodes': [], 'model_responses': [], 'planner_unions': []}
        steps = detail['data']['trace']['steps']
        accepted_plan, tools = None, []
        for step in steps:
            name = step['step']
            value = obj(step['result_ref'])
            if step['kind'] == 'model':
                usage = value.get('usage') or {}
                for key in record['provider_usage']:
                    record['provider_usage'][key] += usage.get(key, 0)
                case['model_responses'].append({'step': name, 'artifact': step['result_ref'],
                    'finish_reason': value['finish_reason'], 'content_chars': len(value['message'].get('content') or ''),
                    'usage': {key: usage.get(key) for key in record['provider_usage']}})
                if name.startswith('r_planner_'):
                    selection = strict_object(value['message']['content'])
                    questions = {q['question_id']: q for q in selection['questions']}
                    case['planner_unions'].append({'step': name, 'total_distinct_metrics': len({r for q in questions.values() for r in q['required_metric_refs']}),
                        'intents': [{'intent_id': t['intent_id'], 'question_ids': t['question_ids'],
                            'union_metrics': len({r for q in t['question_ids'] for r in questions[q]['required_metric_refs']}),
                            'max_union_metrics': 12} for t in selection['tool_choices']]})
            elif name.startswith('r_accept_'):
                result = value['stdout']['result']
                case['nodes'].append({'step': name, 'accepted': result['accepted'], 'error_code': result['error_code'],
                                      'repair_feedback': result.get('repair_feedback'), 'artifact': step['result_ref']})
                if name.startswith('r_accept_planner_') and result['accepted']:
                    accepted_plan = result['document']
            elif name.startswith('r_tool_'):
                tools.append(value['stdout']['result'])
        if accepted_plan:
            # Temporarily measure a rejected request locally. This neither raises
            # the runtime limit nor creates/sends an oversized provider request.
            with patch('finrun_agent.research_v21.prompts.MAX_MODEL_JSON_BYTES', 1 << 30):
                request = build_node_request('analyst', model='deepseek-flash', context=session.context,
                    tool_session=session, plan=accepted_plan, tool_results=tools)
            content = request['messages'][1]['content']
            data = json.loads(content.split('INPUT_DATA\n', 1)[1].split('\nOUTPUT_SCHEMA\n', 1)[0])
            cells = data['semantic_catalog']
            dependency_catalog = {}
            compact_cells = {}
            for key, cell in cells.items():
                dependencies = cell['source_contexts']
                for ref, context in dependencies.items():
                    if ref in dependency_catalog:
                        assert dependency_catalog[ref] == context
                    dependency_catalog[ref] = context
                compact_cells[key] = {k: v for k, v in cell.items() if k != 'source_contexts'}
                compact_cells[key]['source_context_refs'] = sorted(dependencies)
            reconstructed = {key: {k: v for k, v in cell.items() if k != 'source_context_refs'} |
                {'source_contexts': {ref: dependency_catalog[ref] for ref in cell['source_context_refs']}}
                for key, cell in compact_cells.items()}
            assert reconstructed == cells  # No dependency context lost.
            compact_data = {**data, 'semantic_catalog': compact_cells, 'dependency_catalog': dependency_catalog}
            compact_request = {**request, 'messages': [request['messages'][0], {'role': 'user',
                'content': 'INPUT_DATA\n' + canonical(compact_data).decode('utf-8') + '\nOUTPUT_SCHEMA\n' + content.split('\nOUTPUT_SCHEMA\n', 1)[1]}]}
            case['analyst_request'] = {'selected_metrics': len(data['metric_catalog']),
                'bytes': len(canonical(request)), 'limit_bytes': MAX_MODEL_JSON_BYTES,
                'exceeds_limit': len(canonical(request)) > MAX_MODEL_JSON_BYTES,
                'component_bytes': {key: len(canonical(value)) for key, value in data.items()},
                'dependency_context_occurrences': sum(len(c['source_contexts']) for c in cells.values()),
                'unique_dependency_contexts': len(dependency_catalog),
                'lossless_context_dedup_experiment_bytes': len(canonical(compact_request)),
                'lossless_reconstruction_verified': reconstructed == cells}
        case['report_generated'] = (folder / (market + '-report.json')).exists()
        record['cases'].append(case)
    record['provider_usage_note'] = 'Provider-reported token usage; not a billing amount. Failed sends remain charged reservations.'
    uid = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    path = folder / ('offline-diagnostics-' + uid + '.json')
    with path.open('x', encoding='utf-8') as out:
        json.dump(record, out, ensure_ascii=False, indent=2)
        out.write('\n')
    print(json.dumps({'evidence': path.relative_to(ROOT).as_posix(), 'provider_usage': record['provider_usage'],
        'cases': [{key: c[key] for key in ('market', 'status', 'sends_reserved', 'error_code', 'report_generated')}
                  | {'analyst_request': c.get('analyst_request')} for c in record['cases']]}, ensure_ascii=False))


if __name__ == '__main__':
    main()
