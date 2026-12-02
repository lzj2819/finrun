"""Read-only reconstruction of retained 2.3 live outcomes; no network/ledger edits."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'python'))
from finrun_agent.model import canonical
from finrun_agent.research_v23.tools import ResearchToolSession
from finrun_agent.research_v23.prompts import build_node_request
from finrun_agent.research_v23.contracts import PlanSelection
from finrun_agent.research_v23.validation import compile_plan
from finrun_tools.history_metrics import digest


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--folder', required=True)
    args = parser.parse_args()
    folder = Path(args.folder).resolve()
    base = ROOT / '.cache/agent-a23-live-artifacts/history/objects'
    manifest_path = folder / 'manifest.json'
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    assert all(sha(folder / n) == h for n, h in manifest['artifact_sha256'].items())
    assert all(sha(ROOT / n) == h for n, h in manifest['source_sha256'].items())
    record = {'external_model_calls': 0, 'external_source_requests': 0,
              'original_manifest_sha256': sha(manifest_path), 'original_result': manifest['result'],
              'budget': manifest['durable_budget'], 'cases': [], 'referenced_objects': {},
              'provider_usage': dict.fromkeys(('prompt_tokens', 'completion_tokens', 'total_tokens'), 0),
              'note': 'Read-only replay of original responses, without fixing references, changing periods, dispatching models or resetting budgets. Usage is provider-reported tokens, not money.'}

    def obj(ref):
        path = base / ref[:2] / ref
        assert sha(path) == ref
        record['referenced_objects'][path.relative_to(ROOT).as_posix()] = ref
        return json.loads(path.read_text(encoding='utf-8'))

    for market in ('CN', 'HK', 'US'):
        detail = json.loads((folder / (market + '-detail.json')).read_text(encoding='utf-8'))
        run = detail['run']
        frozen = json.loads((folder / 'frozen-inputs' / (market + '.json')).read_text(encoding='utf-8'))
        session = ResearchToolSession.from_snapshot(frozen, snapshot_id=run['id'], input_hash=digest(frozen))
        request = build_node_request('planner', model='deepseek-flash', context=session.context, tool_session=session)
        case = {'market': market, 'run_id': run['id'], 'status': run['status'],
                'sends_reserved': run['model_budget_used'], 'active_elapsed_us': run['active_elapsed_us'],
                'error_code': detail.get('error_code'), 'planner_request_bytes': len(canonical(request)),
                'catalog_metric_reference_count': len(session.context.subjects),
                'valid_reference_examples': sorted(session.context.subjects)[:3],
                'responses': [], 'nodes': [], 'report_generated': (folder / (market + '-report.json')).exists()}
        accepted_roles = []
        tool_steps = 0
        for step in detail['data']['trace']['steps']:
            ref = step.get('result_ref')
            if not ref:
                continue
            value = obj(ref)
            if step['kind'] == 'model':
                usage = value.get('usage') or {}
                for key in record['provider_usage']:
                    record['provider_usage'][key] += usage.get(key, 0)
                content = (value.get('message') or {}).get('content') or ''
                row = {'step': step['step'], 'artifact_ref': ref, 'finish_reason': value.get('finish_reason'),
                       'content_bytes': len(content.encode('utf-8')), 'usage': {k: usage.get(k) for k in record['provider_usage']}}
                parsed = json.loads(content)
                selection = PlanSelection.model_validate(parsed)
                row['schema_shape_passed'] = True
                row['binding_matches_snapshot'] = selection.binding == session.context.binding
                invalid = []
                refs = []
                for qi, q in enumerate(selection.questions):
                    for ri, metric in enumerate(q.required_metric_refs):
                        refs.append(metric)
                        if metric not in session.context.subjects:
                            invalid.append({'path': f'/questions/{qi}/required_metric_refs/{ri}',
                                            'model_value': metric, 'has_period_prefix': ':' in metric})
                row.update(question_count=len(selection.questions), total_metric_reference_occurrences=len(refs),
                           distinct_model_references=len(set(refs)), invalid_metric_references=invalid,
                           all_references_invalid=len(invalid) == len(refs),
                           question_goals=dict(Counter(q.goal_code for q in selection.questions)))
                try:
                    compile_plan(parsed, session)
                    row['offline_accepted'] = True
                except Exception as exc:
                    row.update(offline_accepted=False, offline_validation_code=getattr(exc, 'code', type(exc).__name__),
                               offline_feedback=getattr(exc, 'feedback', None))
                case['responses'].append(row)
            elif step['step'].startswith('r_accept_'):
                result = value['stdout']['result']
                case['nodes'].append({'step': step['step'], 'accepted': result['accepted'],
                                      'error_code': result['error_code'], 'repair_feedback': result.get('repair_feedback'),
                                      'validation_report': result.get('validation_report'), 'artifact_ref': ref})
                if result['accepted']:
                    accepted_roles.append(step['step'].split('_')[2])
            elif step['step'].startswith('r_tool_'):
                tool_steps += 1
        case.update(accepted_roles=accepted_roles, tool_steps=tool_steps)
        record['cases'].append(case)
    record['active_elapsed_us'] = sum(c['active_elapsed_us'] for c in record['cases'])
    record['observed_causes'] = [
        'All six original Planner responses are JSON/shape-valid and correctly bound, but every selected metric reference lacks its period prefix and is absent from metric_catalog.',
        'The Reference shape accepts bare metric identifiers; catalog membership is checked later.',
        'The 2.3 wrapper replaces the legacy questions.required_metric_refs feedback with /tool_choices and discards legal options, so repair receives an inaccurate path without a usable reference example.',
        'Planner prompt requires catalog-based selection but gives no concrete complete-reference positive/negative example; registry descriptions also use metric identifiers. This is a prompt/interface ambiguity, not proof of a provider defect.',
        'No accepted plan, analytical tool execution, Analyst, Reviewer or final report occurred. Their real-model quality is untested.'
    ]
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    path = folder / ('offline-diagnostics-' + stamp + '.json')
    with path.open('x', encoding='utf-8') as out:
        json.dump(record, out, ensure_ascii=False, indent=2)
        out.write('\n')
    print(json.dumps({'evidence': path.relative_to(ROOT).as_posix(), 'budget': record['budget'],
                      'usage': record['provider_usage'], 'cases': [{k: c[k] for k in ('market', 'status', 'sends_reserved', 'active_elapsed_us', 'report_generated')} for c in record['cases']]}))


if __name__ == '__main__':
    main()
