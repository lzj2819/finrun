"""Offline Planner design audit; preserves original responses and runtime code."""
from collections import Counter
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'python'))
from finrun_agent.model import canonical, AgentError
from finrun_agent.research_v23.tools import ResearchToolSession
from finrun_agent.research_v23.prompts import build_node_request
from finrun_tools.history_metrics import digest
from finrun_tools.research import REGISTRY


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    folder = ROOT / 'artifacts/validation/agent-a23-live-20261023T081242Z-f22e8f'
    base = ROOT / '.cache/agent-a23-live-artifacts/history/objects'
    manifest_path = folder / 'manifest.json'
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    assert all(sha(folder / n) == h for n, h in manifest['artifact_sha256'].items())
    result = {'purpose': 'Design analysis only, no implementation or model dispatch',
              'external_model_calls': 0, 'external_source_requests': 0,
              'original_manifest_sha256': sha(manifest_path), 'cases': [], 'model_objects': {},
              'measurement_note': 'Canonical request UTF-8 bytes used by local admission, not HTTP transport bytes or provider tokens. Proposed enum is changed only in a local request copy; no runtime schema/prompt changed.'}
    for market in ('CN', 'HK', 'US'):
        frozen = json.loads((folder / 'frozen-inputs' / (market + '.json')).read_text(encoding='utf-8'))
        detail = json.loads((folder / (market + '-detail.json')).read_text(encoding='utf-8'))
        session = ResearchToolSession.from_snapshot(frozen, snapshot_id=detail['run']['id'], input_hash=digest(frozen))
        request = build_node_request('planner', model='deepseek-flash', context=session.context, tool_session=session)
        steps = detail['data']['trace']['steps']
        first = next(s for s in steps if s['step'] == 'r_planner_1')
        assert digest({'snapshot_hash': digest(frozen), 'request': request}) == first['input_hash']
        accepted = next(s for s in steps if s['step'] == 'r_accept_planner_1')
        accepted_ref = accepted['result_ref']
        accepted_path = base / accepted_ref[:2] / accepted_ref
        assert sha(accepted_path) == accepted_ref
        rejected = json.loads(accepted_path.read_text(encoding='utf-8'))['stdout']['result']
        repair = build_node_request('planner', model='deepseek-flash', context=session.context,
                                    tool_session=session, repair_error=AgentError(rejected['error_code']),
                                    repair_feedback=rejected['repair_feedback'])
        second = next(s for s in steps if s['step'] == 'r_planner_2')
        assert digest({'snapshot_hash': digest(frozen), 'request': repair}) == second['input_hash']
        repair_data = json.loads(repair['messages'][1]['content'].split('INPUT_DATA\n', 1)[1].split('\nOUTPUT_SCHEMA\n', 1)[0])
        text = request['messages'][1]['content']
        data = json.loads(text.split('INPUT_DATA\n', 1)[1].split('\nOUTPUT_SCHEMA\n', 1)[0])
        schema = json.loads(text.split('\nOUTPUT_SCHEMA\n', 1)[1])
        original_item_schema = deepcopy(schema['$defs']['Question']['properties']['required_metric_refs']['items'])
        proposed = deepcopy(request)
        schema['$defs']['Question']['properties']['required_metric_refs']['items'].update(
            pattern=r'^\d{4}-\d{2}-\d{2}:[a-z][a-z0-9_]*$',
            enum=sorted(session.context.subjects),
            description='Copy a complete reference verbatim from metric_catalog. A bare metric_id is invalid.')
        proposed['messages'][1]['content'] = 'INPUT_DATA\n' + canonical(data).decode() + '\nOUTPUT_SCHEMA\n' + canonical(schema).decode()
        case = {'market': market, 'catalog_references': len(session.context.subjects),
                'first_and_repair_request_hashes_match_original_trace': True,
                'original_first_request_hash': first['input_hash'], 'original_repair_request_hash': second['input_hash'],
                'repair_payload_keys': list(repair_data['REPAIR_DATA']),
                'original_reference_schema': original_item_schema, 'original_request_bytes': len(canonical(request)),
                'proposed_enum_request_bytes': len(canonical(proposed)), 'request_limit_bytes': 524288,
                'complete_reference_examples': sorted(r for r in session.context.subjects if r.endswith(':revenue_ttm'))[-3:],
                'responses': []}
        for step in detail['data']['trace']['steps']:
            if step['kind'] != 'model' or not step.get('result_ref'):
                continue
            ref = step['result_ref']
            path = base / ref[:2] / ref
            assert sha(path) == ref
            result['model_objects'][path.relative_to(ROOT).as_posix()] = ref
            response = json.loads(path.read_text(encoding='utf-8'))
            doc = json.loads(response['message']['content'])
            questions = {q['question_id']: q for q in doc['questions']}
            invalid_refs = []
            for qi, q in enumerate(doc['questions']):
                for ri, metric in enumerate(q['required_metric_refs']):
                    if metric not in session.context.subjects:
                        invalid_refs.append(f'/questions/{qi}/required_metric_refs/{ri}')
            topic_issues, metric_issues = [], []
            for ti, tool in enumerate(doc['tool_choices']):
                expected = {'analyze_cashflow_quality': 'cashflow_quality', 'analyze_debt_liquidity': 'debt_liquidity'}.get(tool['tool'])
                spec = REGISTRY[tool['tool']]
                for qi, qid in enumerate(tool['question_ids']):
                    q = questions[qid]
                    if expected and q['topic'] != expected:
                        topic_issues.append({'path': f'/tool_choices/{ti}/question_ids/{qi}', 'question_id': qid,
                                             'tool': tool['tool'], 'actual_topic': q['topic'], 'expected_topic': expected})
                    if spec.metric_names is not None:
                        # Names-only compatibility is independent of missing
                        # periods; this does not repair/accept any reference.
                        for mi, metric in enumerate(q['required_metric_refs']):
                            if metric not in spec.metric_names:
                                metric_issues.append({'path': f'/questions/{list(questions).index(qid)}/required_metric_refs/{mi}',
                                                      'tool': tool['tool'], 'metric_id': metric,
                                                      'question_id': qid})
            case['responses'].append({'step': step['step'], 'model_ref': ref,
                                      'invalid_reference_occurrences': len(invalid_refs),
                                      'invalid_reference_paths': invalid_refs,
                                      'independent_tool_topic_issues': topic_issues,
                                      'independent_tool_metric_name_issues': metric_issues})
        result['cases'].append(case)
    result['summary'] = {
        'responses': sum(len(c['responses']) for c in result['cases']),
        'invalid_reference_occurrences': sum(r['invalid_reference_occurrences'] for c in result['cases'] for r in c['responses']),
        'responses_with_tool_topic_mismatch': sum(bool(r['independent_tool_topic_issues']) for c in result['cases'] for r in c['responses']),
        'tool_topic_mismatch_occurrences': sum(len(r['independent_tool_topic_issues']) for c in result['cases'] for r in c['responses']),
        'responses_with_tool_metric_name_mismatch': sum(bool(r['independent_tool_metric_name_issues']) for c in result['cases'] for r in c['responses']),
        'tool_metric_name_mismatch_occurrences': sum(len(r['independent_tool_metric_name_issues']) for c in result['cases'] for r in c['responses']),
    }
    assert result['summary']['responses'] == 6 and result['summary']['invalid_reference_occurrences'] == 143
    sources = [ROOT / 'python/finrun_agent/models/research.py',
               *sorted((ROOT / 'python/finrun_agent/research_v23').glob('*.py')),
               *sorted((ROOT / 'python/finrun_agent/prompts/research-v2.3').glob('*.md')),
               ROOT / 'python/finrun_agent/research_v22/validation.py', ROOT / 'python/finrun_tools/research.py',
               ROOT / 'tests/python/test_research_structured_workflow.py', Path(__file__).resolve()]
    result['source_sha256'] = {p.relative_to(ROOT).as_posix(): sha(p) for p in sources}
    uid = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex[:6]
    path = ROOT / 'docs/evidence' / ('agent-a23-planner-design-audit-' + uid + '.json')
    with path.open('x', encoding='utf-8') as out:
        json.dump(result, out, ensure_ascii=False, indent=2)
        out.write('\n')
    print(json.dumps({'evidence': path.relative_to(ROOT).as_posix(), **result['summary'],
                      'request_bytes': {c['market']: [c['original_request_bytes'], c['proposed_enum_request_bytes']] for c in result['cases']}}))


if __name__ == '__main__':
    main()
