"""Read-only audit of the approved 2.8 live run and published report semantics.

Does not send models, fetch sources, modify budgets, or normalize model output.
"""
from __future__ import annotations

import argparse
import io
import zipfile
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'python'))
from finrun_agent.research_v28.tools import ResearchToolSession
from finrun_agent.research_v28.reporting import candidate
from finrun_agent.research_v28.markdown import bundle
from finrun_agent.research_v28.contracts import CompiledPlan, CompiledFindings, AnalysisSelection, Review
from finrun_agent.research_v28.catalog import catalog_for, eligible
from finrun_agent.research_v28.compiler import compile_findings
from finrun_agent.research_v28.validation import validate_review
from finrun_agent.research_v28.effects import SAFE_REPAIR_CODES
from finrun_agent.research_v28.prompts import build_node_request
from finrun_agent.research_v28.reviewer import compile_review, review_request_hash
from finrun_agent.research_v28.feedback import ContractError
from finrun_agent.model import canonical
from finrun_tools.history_metrics import digest


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def scalar_paths(value, scalar, path=''):
    if isinstance(value, dict):
        return [p for key, item in value.items() for p in scalar_paths(item, scalar, path + '/' + key)]
    if isinstance(value, list):
        return [p for index, item in enumerate(value) for p in scalar_paths(item, scalar, path + '/' + str(index))]
    return [path] if value == scalar else []


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--folder', required=True)
    args = parser.parse_args()
    folder = Path(args.folder).resolve()
    assert folder.is_relative_to((ROOT / 'artifacts/validation').resolve())
    manifest_path = folder / 'manifest.json'
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    approval_path=ROOT/manifest['approval']
    assert sha(approval_path)==manifest['approval_sha256']
    approval=json.loads(approval_path.read_text(encoding='utf-8'))
    assert all(sha(ROOT/n)==h for n,h in approval['implementation_sha256'].items())
    assert manifest['scope'] == 'agent-a28-reading3-live-20261026'
    assert all(sha(folder / n) == h for n, h in manifest['artifact_sha256'].items())
    assert all(sha(ROOT / n) == h for n, h in manifest['source_sha256'].items())
    record = {'external_model_calls': 0, 'external_source_requests': 0,
              'original_manifest_sha256': sha(manifest_path),'approval_sha256':manifest['approval_sha256'],'all_bound_implementation_hashes_match':True,
              'original_result': manifest['result'], 'budget': manifest.get('durable_budget'),
              'cases': [], 'referenced_objects': {},
              'provider_usage': dict.fromkeys(('prompt_tokens', 'completion_tokens', 'total_tokens'), 0),
              'note': 'Original 2.8 choices and exact published reports only. No corrected replies, new calls, or ledger changes. Provider token usage is not money.'}
    objects = ROOT / '.cache/agent-a28-reading3-live-artifacts/history/objects'
    sources = json.loads((folder / 'review-dispatch-contexts.json').read_text('utf-8'))
    source_by_step = {(s['run_id'], s['model_step']): s for s in sources}

    def obj(ref):
        assert len(ref) == 64 and all(c in '0123456789abcdef' for c in ref)
        path = objects / ref[:2] / ref
        assert sha(path) == ref
        record['referenced_objects'][path.relative_to(ROOT).as_posix()] = ref
        return json.loads(path.read_text(encoding='utf-8'))

    for market in ('CN', 'HK', 'US'):
        detail_path = folder / (market + '-detail.json')
        if not detail_path.exists():
            record['cases'].append({'market': market, 'not_executed': True})
            continue
        detail = json.loads(detail_path.read_text(encoding='utf-8'))
        run = detail['run']
        frozen = json.loads((folder / 'frozen-inputs' / (market + '.json')).read_text(encoding='utf-8'))
        session = ResearchToolSession.from_snapshot(frozen, snapshot_id=run['id'], input_hash=digest(frozen))
        case = {'market': market, 'run_id': run['id'], 'status': run['status'],
                'sends_reserved': run['model_budget_used'], 'active_elapsed_us': run['active_elapsed_us'],
                'error_code': detail.get('error_code'), 'responses': [], 'nodes': [],
                'tool_steps': 0, 'report_generated': (folder / (market + '-report.json')).exists()}
        accepted_plan = None
        accepted_findings = None
        accepted_review = None
        findings_history = []
        tool_results = []
        last_rejection = None
        node_refs = {}
        tool_refs = {}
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
                row = {'step': step['step'], 'artifact_ref': ref,
                       'finish_reason': value.get('finish_reason'),
                       'content_bytes': len(content.encode('utf-8')), 'usage': usage}
                node = step['step'].split('_')[1]
                request = build_node_request(node, model='deepseek-flash', context=session.context,
                                             tool_session=session, plan=accepted_plan,
                                             findings=accepted_findings, review=accepted_review,
                                             tool_results=tool_results if node != 'planner' else None,
                                             repair_error=ContractError(last_rejection['error_code']) if last_rejection else None,
                                             repair_feedback=last_rejection.get('repair_feedback') if last_rejection else None,
                                             repair_context=last_rejection.get('repair_context') if last_rejection else None)
                expected_input = (review_request_hash(session.context.binding, request,
                                  {k: node_refs[k] for k in ('planner', 'analyst')}, tool_refs)
                                  if node == 'reviewer' else digest({'snapshot_hash': digest(frozen), 'request': request}))
                assert expected_input == step['input_hash']
                prompt_data = json.loads(request['messages'][1]['content'].split('INPUT_DATA\n', 1)[1].split('\nOUTPUT_SCHEMA\n', 1)[0])
                row['request_audit'] = {
                    'exact_trace_hash_match': True, 'input_hash': step['input_hash'],
                    'request_bytes': len(canonical(request)), 'data_fields': sorted(prompt_data),
                    'repair_fields': sorted(prompt_data.get('REPAIR_DATA', {})),
                    'has_previous_draft_view': 'previous_draft_view' in prompt_data.get('REPAIR_DATA', {}),
                    'answer_contract_fields': sorted(next(iter(prompt_data['catalog']['answer_contracts'].values()))) if 'catalog' in prompt_data else None}
                try:
                    parsed = json.loads(content)
                    row['json_object'] = isinstance(parsed, dict)
                    row['top_level_fields'] = sorted(parsed) if isinstance(parsed, dict) else []
                except ValueError:
                    row['json_object'] = False
                if step['step'].startswith('r_analyst_') and row['json_object'] and accepted_plan is not None:
                    catalog = catalog_for(accepted_plan, session)
                    try:
                        checked = compile_findings(parsed, session, accepted_plan)
                        row['compiled_document_sha256'] = digest(checked.model_dump(mode='json'))
                        selected_options=[s.option_id for t in checked.selection.themes for s in t.statements]
                        row['selected_option_count']=len(selected_options)
                        row['unknown_option_count']=sum(o not in catalog['options'] for o in selected_options)
                        row['original_reply_replay_accepted'] = True
                    except Exception as exc:
                        row['original_reply_replay_accepted'] = False
                        row['original_reply_replay_code'] = getattr(exc, 'code', type(exc).__name__)
                        row['original_reply_replay_report'] = getattr(exc, 'validation_report', None)
                elif step['step'].startswith('r_reviewer_') and row['json_object']:
                    source_row = source_by_step[(run['id'], step['step'])]
                    source = {k: source_row[k] for k in ('context_ref','input_hash','operation_id','attempt_id','model_step','model_ref')}
                    source['context'] = obj(source['context_ref'])
                    assert source['model_ref'] == ref and source['input_hash'] == step['input_hash']
                    assert source['context']['request'] == request
                    assert source['context']['node_refs'] == {k: node_refs[k] for k in ('planner','analyst')}
                    assert source['context']['tool_refs'] == tool_refs
                    row['program_bound_source_verified'] = True
                    row['model_output_fields'] = sorted(parsed)
                    row['nonaccept_decisions'] = [d for d in parsed.get('decisions', []) if d.get('decision') != 'accept']
                    targets = {s['statement_id']: s for s in accepted_findings['statements']}
                    targets.update({q['question_id']: q for q in accepted_findings['question_results']})
                    row['disputed_targets'] = {d['target_id']: targets.get(d['target_id']) for d in row['nonaccept_decisions']}
                    try:
                        compiled_review = compile_review(parsed, session, accepted_plan, accepted_findings, source)
                        row['review_status'] = compiled_review.status
                        row['compiled_review_sha256'] = digest(compiled_review.model_dump(mode='json'))
                        row['compiled_document_sha256'] = row['compiled_review_sha256']
                        row['original_reply_replay_accepted'] = True
                    except Exception as exc:
                        row['original_reply_replay_accepted'] = False
                        row['original_reply_replay_code'] = getattr(exc, 'code', type(exc).__name__)
                        row['original_reply_replay_report'] = getattr(exc, 'validation_report', None)
                case['responses'].append(row)
            elif step['step'].startswith('r_accept_'):
                result = value['stdout']['result']
                if result['accepted']:
                    node_refs[step['step'].split('_')[2]] = ref
                    original = next((r for r in case['responses'] if r['step'] == step['step'].replace('r_accept_', 'r_', 1)), None)
                    if original and 'compiled_document_sha256' in original:
                        assert digest(result['document']) == original['compiled_document_sha256']
                last_rejection = None if result['accepted'] else result
                if last_rejection and last_rejection['error_code'] not in SAFE_REPAIR_CODES:
                    last_rejection = {**last_rejection, 'error_code': 'RESEARCH_NODE_REJECTED'}
                if step['step'].startswith('r_accept_analyst_') and result['accepted']:
                    document = result['document']
                    previous = accepted_findings
                    revision_check = None
                    if previous is not None and accepted_review and accepted_review['status'] == 'revise':
                        from finrun_agent.research_v28.reviewer import verify_revision_changed
                        try:
                            verify_revision_changed(previous, CompiledFindings.model_validate(document), Review.model_validate(accepted_review))
                            revision_check = {'changed_and_required_actions_completed': True}
                        except ContractError as exc:
                            revision_check = {'changed_and_required_actions_completed': False, 'error_code': exc.code}
                            assert case['error_code'] == exc.code
                    findings_history.append({'step': step['step'], 'findings_hash': digest(document),
                        'section_hashes': {key: digest(document[key]) for key in ('statements', 'facts', 'question_results', 'coverage', 'themes', 'selection')},
                        'sections_changed_from_previous': [key for key in document if previous is not None and document[key] != previous[key]],
                        'statement_count': len(document['statements']), 'revision_check': revision_check})
                    accepted_findings = result['document']
                elif step['step'].startswith('r_accept_reviewer_') and result['accepted']:
                    accepted_review = result['document']
                    if accepted_review['status'] == 'revise':
                        last_rejection = {'error_code': 'RESEARCH_REVIEW_REVISION'}
                if step['step'].startswith('r_accept_planner_') and result['accepted']:
                    accepted_plan = CompiledPlan.model_validate(result['document'])
                    catalog = catalog_for(accepted_plan, session)
                    reachability = []
                    for qid, contract in catalog['answer_contracts'].items():
                        reachable = set()
                        for sid in contract['allowed_scope_ids']:
                            scope = catalog['scopes'][sid]
                            if eligible(scope, contract['goal_code']):
                                reachable.update(scope['fact_ids'])
                        unreachable = set(contract['required_fact_ids']) - reachable
                        reachability.append({'question_id': qid, 'goal': contract['goal_code'],
                                             'required_count': len(contract['required_fact_ids']),
                                             'unreachable_fact_ids': sorted(unreachable)})
                    case['plan_reachability'] = reachability
                    case['planned_metric_count'] = len(catalog['facts'])
                    case['all_planned_facts_have_eligible_choices'] = all(not q['unreachable_fact_ids'] for q in reachability)
                case['nodes'].append({k: result.get(k) for k in
                                     ('accepted', 'error_code', 'repair_feedback', 'validation_report')}
                                    | {'step': step['step'], 'artifact_ref': ref,
                                       'review_status': (result.get('document') or {}).get('status') if 'reviewer' in step['step'] else None})
            elif step['step'].startswith('r_tool_'):
                case['tool_steps'] += 1
                tool_results.append(value['stdout']['result'])
                tool_refs[step['step']] = ref
        case['accepted_roles'] = [n['step'].split('_')[2] for n in case['nodes'] if n['accepted']]
        case['compiled_findings_history'] = findings_history
        case['rejection_counts'] = dict(Counter(n['error_code'] for n in case['nodes'] if not n['accepted']))
        replies = {r['step'].replace('r_', 'r_accept_', 1): r for r in case['responses']
                   if r['step'].startswith(('r_analyst_', 'r_reviewer_'))}
        for node in case['nodes']:
            if node['step'] in replies:
                reply = replies[node['step']]
                assert reply['original_reply_replay_accepted'] == node['accepted']
                assert reply.get('original_reply_replay_code') == node['error_code']
                assert reply.get('original_reply_replay_report') == node['validation_report']
        case['original_analyst_and_reviewer_replies_replayed_exactly'] = bool(replies)
        if accepted_findings:
            case['last_compiled_coverage'] = accepted_findings['coverage']
            case['last_compiled_question_results'] = accepted_findings['question_results']
        if case['report_generated']:
            path = folder / (market + '-report.json')
            published = json.loads(path.read_text(encoding='utf-8'))
            assert published['formal_report'] and published['status'] == 'published'
            assert published['schema_version'] == 'history-report.2.8'
            assert published['reading']['schema_version'] == 'research-reading.3.0'
            assert set(published['reading']['reader']['block_locations']) == {b['block_id'] for b in published['reading']['blocks']}
            assert published['metadata']['model_mode'] == 'live'
            rebuilt = candidate(session, {'documents': published['research'],
                                          'tool_results': published['tool_results'],
                                          'metadata': published['metadata']})
            normalized = {k: v for k, v in published.items() if k != 'published_at'}
            normalized.update(formal_report=False, status='validated_candidate')
            assert normalized == rebuilt['report'], 'Published JSON differs from deterministic reconstruction'
            assert (folder / (market + '-report.markdown')).read_text(encoding='utf-8') == rebuilt['markdown']
            with zipfile.ZipFile(folder / (market + '-report.zip')) as actual_zip, zipfile.ZipFile(io.BytesIO(bundle(published))) as rebuilt_zip:
                assert set(actual_zip.namelist()) == set(rebuilt_zip.namelist())
                assert all(actual_zip.read(n) == rebuilt_zip.read(n) for n in actual_zip.namelist()), 'Actual Go bundle members differ from Python'
            findings = published['research']['analyst']
            review = published['research']['reviewer']
            case['report_audit'] = {
                'report_sha256': sha(path), 'exact_bundle_rebuild': True,
                'reading_version': published['reading']['schema_version'],
                'chart_count': len(published['reading']['charts']),
                'markdown_characters': len(rebuilt['markdown']), 'exact_json_rebuild': True, 'exact_markdown_rebuild': True,
                'period_count': len(published['periods']),
                'metric_cells': sum(len(p['metrics']) for p in published['periods']),
                'theme_count': len(findings['themes']), 'statement_count': len(findings['statements']),
                'fact_count': len(findings['facts']),
                'unknown_fact_count': sum(f['state'] == 'unknown' for f in findings['facts']),
                'review_status': review['status'], 'coverage': findings['coverage'],
                'question_statuses': dict(Counter(q['status'] for q in findings['question_results']))}
        record['cases'].append(case)
    record['active_elapsed_us'] = sum(c.get('active_elapsed_us', 0) for c in record['cases'])
    record['all_three_reports_verified'] = len(record['cases']) == 3 and all(
        c.get('status') == 'succeeded' and c.get('report_audit', {}).get('exact_json_rebuild')
        and c.get('report_audit', {}).get('review_status') == 'pass' for c in record['cases'])
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex[:6]
    path = folder / ('offline-audit-' + stamp + '.json')
    with path.open('x', encoding='utf-8') as out:
        json.dump(record, out, ensure_ascii=False, indent=2)
        out.write('\n')
    print(json.dumps({'evidence': path.relative_to(ROOT).as_posix(), 'budget': record['budget'],
                      'usage': record['provider_usage'], 'all_three_reports_verified': record['all_three_reports_verified'],
                      'cases': [{k: c.get(k) for k in ('market', 'status', 'sends_reserved', 'report_generated', 'rejection_counts')}
                                for c in record['cases']]}))


if __name__ == '__main__':
    main()
