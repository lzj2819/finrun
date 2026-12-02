"""Read-only, offline 2.2 outcome reconstruction; no SDK/network or ledger edits."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import re
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'python'))
from finrun_agent.model import canonical
from finrun_agent.research_v22.tools import ResearchToolSession
from finrun_agent.research_v22.prompts import build_node_request
from finrun_agent.research_v22.contracts import Findings
from finrun_agent.research_v22.validation import validate_findings
from finrun_agent.research_v22.semantics import comparisons, semantic_catalog, binding_for
from pydantic import ValidationError
from finrun_tools.history_metrics import digest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--folder', required=True)
    args = parser.parse_args()
    folder = Path(args.folder).resolve()
    base = ROOT / '.cache/agent-a22-live-artifacts/history/objects'
    manifest_path = folder / 'manifest.json'
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    record = {'external_model_calls': 0, 'external_source_requests': 0,
        'original_manifest_sha256': hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
        'original_result': manifest['result'], 'budget': manifest.get('durable_budget'), 'cases': [],
        'provider_usage': dict.fromkeys(('prompt_tokens', 'completion_tokens', 'total_tokens'), 0),
        'note': 'Provider-reported usage, not billing. Request reconstructions are offline measurements of accepted documents, not additional provider sends or a replacement for semantic review.'}

    def obj(ref):
        raw = (base / ref[:2] / ref).read_bytes()
        if hashlib.sha256(raw).hexdigest() != ref:
            raise ValueError('Artifact hash mismatch')
        return json.loads(raw)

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
            'error_code': detail.get('error_code'), 'nodes': [], 'responses': [], 'tool_batches': [],
            'report_generated': (folder / (market + '-report.json')).exists()}
        documents, results = {}, []
        for step in detail['data']['trace']['steps']:
            name, ref = step['step'], step.get('result_ref')
            if not ref:
                continue
            value = obj(ref)
            if step['kind'] == 'model':
                usage = value.get('usage') or {}
                for key in record['provider_usage']:
                    record['provider_usage'][key] += usage.get(key, 0)
                content = value['message'].get('content') or ''
                case['responses'].append({'step': name, 'artifact_ref': ref, 'finish_reason': value['finish_reason'],
                    'content_utf8_bytes': len(content.encode('utf-8')),
                    'usage': {key: usage.get(key) for key in record['provider_usage']}})
                if name.startswith('r_analyst_'):
                    doc = json.loads(content)
                    diagnostic = case['responses'][-1]
                    diagnostic['interpretation_count'] = len(doc.get('interpretations', []))
                    try:
                        Findings.model_validate(doc)
                    except ValidationError as exc:
                        diagnostic['schema_errors'] = [{key: error[key] for key in ('type', 'loc', 'msg')}
                                                      for error in exc.errors(include_input=False, include_context=False)]
                    try:
                        validate_findings(doc, session, documents['planner'])
                    except Exception as exc:
                        diagnostic['offline_validation_code'] = getattr(exc, 'code', type(exc).__name__)
                    matches = []
                    for index, item in enumerate(doc.get('interpretations', [])):
                        for field in ('text', 'limitations'):
                            strings = item.get(field)
                            strings = strings if isinstance(strings, list) else [strings]
                            for text in strings:
                                if not isinstance(text, str):
                                    continue
                                numeric = any(c.isdecimal() for c in text)
                                formula = bool(re.search(r'(?i)TTM|YTD|公式|分子|分母|派生|滚动|累计|计算口径', text))
                                if numeric or formula:
                                    matches.append({'interpretation_id': item['interpretation_id'], 'index': index,
                                        'field': field, 'contains_decimal_character': numeric,
                                        'contains_forbidden_formula_word': formula, 'excerpt': text[:180]})
                    diagnostic['prose_policy_matches'] = matches
                    # Audit independent constraints too: the live validator stops
                    # at its first error, which can hide other errors in one reply.
                    facts = {f['claim_id']: f for f in doc.get('facts', [])}
                    invariants = []
                    for item in doc.get('interpretations', []):
                        refs = {r for claim in item['supports_claim_ids'] for r in facts[claim]['metric_refs']}
                        catalog = semantic_catalog(session._data, refs)
                        expected = [binding_for(r, catalog) for r in sorted(refs)]
                        actual = sorted(item['metric_bindings'], key=lambda b: b['metric_ref'])
                        codes = []
                        if actual != expected:
                            codes.append('RESEARCH_SEMANTIC_BINDING_MISMATCH')
                        if item['kind'] != 'data_limitation' and any(session.context.subjects[r].state == 'unknown' for r in refs):
                            codes.append('RESEARCH_INTERPRETATION_UNKNOWN_DATA')
                        if item['usage'] == 'cross_period':
                            groups = comparisons(session._data, refs)
                            if len(groups) != 1 or groups[0]['state'] != 'comparable':
                                codes.append('RESEARCH_COMPARISON_INCOMPARABLE')
                        if codes:
                            invariants.append({'interpretation_id': item['interpretation_id'], 'codes': codes,
                                'required_binding_count': len(expected), 'actual_binding_count': len(actual)})
                    diagnostic['independent_invariant_audit'] = invariants
            elif name.startswith('r_accept_'):
                result = value['stdout']['result']
                case['nodes'].append({'step': name, 'accepted': result['accepted'], 'error_code': result['error_code'],
                    'repair_feedback': result.get('repair_feedback'), 'artifact_ref': ref})
                if result['accepted']:
                    documents[name.split('_')[2]] = result['document']
            elif name.startswith('r_tool_'):
                result = value['stdout']['result']
                results.append(result)
                case['tool_batches'].append({'step': name, 'tool': result['tool_name'], 'artifact_ref': ref})
        if 'planner' in documents:
            plan = documents['planner']
            case['selected_metrics'] = len({r for q in plan['questions'] for r in q['required_metric_refs']})
            case['compiled_batches'] = len(plan['tool_intents'])
            if len(results) == len(plan['tool_intents']):
                payload = build_node_request('analyst', model='deepseek-flash', context=session.context,
                    tool_session=session, plan=plan, tool_results=results)
                case['analyst_request_bytes'] = len(canonical(payload))
                if 'analyst' in documents:
                    payload = build_node_request('reviewer', model='deepseek-flash', context=session.context,
                        tool_session=session, plan=plan, findings=documents['analyst'], tool_results=results)
                    case['reviewer_request_bytes'] = len(canonical(payload))
        record['cases'].append(case)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    path = folder / ('offline-diagnostics-' + stamp + '.json')
    with path.open('x', encoding='utf-8') as out:
        json.dump(record, out, ensure_ascii=False, indent=2)
        out.write('\n')
    print(json.dumps({'evidence': path.relative_to(ROOT).as_posix(), 'budget': record['budget'],
        'cases': [{key: c.get(key) for key in ('market', 'status', 'sends_reserved', 'error_code', 'report_generated')}
                  for c in record['cases']], 'provider_usage': record['provider_usage']}, ensure_ascii=True))


if __name__ == '__main__':
    main()
