"""Offline original-reply rejection and explicitly synthetic correction reachability."""
import asyncio
import copy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'python'), str(ROOT/'scripts')]
from finrun_agent.research_v28 import WORKFLOW_VERSION, PROMPT_VERSION
from finrun_agent.research_v28.__main__ import MockModel
from finrun_agent.research_v28.tools import ResearchToolSession
from finrun_agent.research_v28.validation import compile_plan
from finrun_agent.research_v28.compiler import compile_findings
from finrun_agent.research_v28.feedback import ContractError
from finrun_agent.research_v28.prompts import build_node_request, node_schema
from finrun_agent.research_v28.reporting import candidate
from finrun_tools.history_metrics import digest
from finrun_tools.research import execute_request
from research28_preview import program_review, preview_metadata


async def main():
    live = ROOT/'artifacts/validation/agent-a28-reader-recovery-live-20261026T031812Z-68d41c'
    target = ROOT/'artifacts/validation'/('reader28-planner-remediation-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
    target.mkdir(exist_ok=False)
    objects = ROOT/'.cache/agent-a28-reader-recovery-live-artifacts/history/objects'
    record = {'live_model_calls': 0, 'new_source_requests': 0, 'synthetic_corrections_only': True,
              'deployed': False, 'cases': []}
    for market in ('HK', 'US'):
        detail = json.loads((live/(market+'-detail.json')).read_text(encoding='utf-8'))
        frozen = json.loads((live/'frozen-inputs'/(market+'.json')).read_text(encoding='utf-8'))
        session = ResearchToolSession.from_snapshot(frozen, snapshot_id=detail['run']['id'], input_hash=digest(frozen))
        replies = []
        for step in detail['data']['trace']['steps']:
            if step['kind'] != 'model':
                continue
            ref = step['result_ref']
            raw = (objects/ref[:2]/ref).read_bytes()
            assert hashlib.sha256(raw).hexdigest() == ref
            selection = json.loads(json.loads(raw)['message']['content'])
            try:
                compile_plan(selection, session)
            except ContractError as error:
                expected = 'RESEARCH_TOOL_TOPIC_MISMATCH' if not replies else 'RESEARCH_NODE_SCHEMA'
                assert error.code == expected
                replies.append({'step': step['step'], 'model_ref': ref, 'selection': selection,
                                'still_rejected': True, 'error_code': error.code,
                                'validation_report': error.validation_report})
            else:
                raise AssertionError('Original rejected reply was silently admitted')
        assert len(replies) == 2 and len(replies[1]['selection']['tool_choices']) == 5
        first = replies[0]['selection']
        original_choice = first['tool_choices'][1]
        question_map = {q['question_id']: q for q in first['questions']}
        incompatibilities = [{'question_id': qid, 'topic': question_map[qid]['topic'],
                              'slot_id': question_map[qid]['slot_id'],
                              'metric_ids': [r.split(':', 1)[1] for r in question_map[qid]['required_metric_refs']]}
                             for qid in original_choice['question_ids']]
        corrected = copy.deepcopy(first)
        corrected['tool_choices'][1]['tool'] = 'financial_context'
        assert len(corrected['tool_choices']) == len(first['tool_choices']) <= 4
        assert corrected['questions'] == first['questions']
        plan = compile_plan(corrected, session)
        # Also demonstrate legal merging of the second, oversized reply without changing any question.
        merged = copy.deepcopy(replies[1]['selection'])
        merged['tool_choices'] = [{'intent_id': 'synthetic_merged_context', 'tool': 'financial_context',
                                  'question_ids': [q['question_id'] for q in merged['questions']]}]
        merged_plan = compile_plan(merged, session)
        tools = [execute_request(r['tool_name'], r) for r in session.prepare_requests(plan)]
        model = MockModel('controlled')
        request = build_node_request('analyst', model=model.model, context=session.context,
                                     tool_session=session, plan=plan, tool_results=tools)
        findings = compile_findings(json.loads((await model.complete(request))['message']['content']), session, plan)
        request = build_node_request('reviewer', model=model.model, context=session.context,
                                     tool_session=session, plan=plan, findings=findings, tool_results=tools)
        review = program_review(json.loads((await model.complete(request))['message']['content']),
                                session, plan, findings, tools, request)
        metadata = {'run_id': session.context.binding.snapshot_id, 'workflow_version': WORKFLOW_VERSION,
                    'prompt_version': PROMPT_VERSION, 'model_mode': 'mock', 'model': 'controlled',
                    'model_calls': 3, 'generated_at': '2026-10-26T00:00:00Z',
                    **preview_metadata(review.model_dump(mode='json'))}
        result = candidate(session, {'documents': {'planner': plan.model_dump(mode='json'),
                         'analyst': findings.model_dump(mode='json'), 'reviewer': review.model_dump(mode='json')},
                         'tool_results': tools, 'metadata': metadata})
        assert not result['report']['formal_report'] and result['report']['metadata']['model_mode'] == 'mock'
        limit = node_schema('planner')['properties']['tool_choices']['maxItems']
        assert limit == 4
        (target/(market+'-human-corrections.json')).write_text(json.dumps({
            'synthetic_human_correction': True, 'never_submitted_to_model': True,
            'single_tool_change': corrected, 'merged_oversized_selection': merged}, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
        (target/(market+'-synthetic-candidate.json')).write_text(json.dumps(result['report'], ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
        record['cases'].append({'market': market, 'original_replies': replies,
            'incompatible_tool': original_choice['tool'], 'covered_questions': incompatibilities,
            'minimal_human_change': '/tool_choices/1/tool -> financial_context',
            'original_questions_and_metric_refs_preserved': True, 'tool_choices_maximum_unchanged': limit,
            'corrected_choice_count': len(corrected['tool_choices']), 'corrected_tool_batches': len(plan.tool_intents),
            'merged_choice_count': 1, 'merged_tool_batches': len(merged_plan.tool_intents),
            'metadata_budget_is_synthetic_fixture': True, 'full_synthetic_contract_candidate_passed': True, 'review_status': review.status,
            'facts': len(findings.facts), 'statements': len(findings.statements)})
    record['result'] = 'pass'
    record['prompt_sha256'] = hashlib.sha256((ROOT/'python/finrun_agent/prompts/research-v2.8/planner.md').read_bytes()).hexdigest()
    record['files'] = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in target.iterdir() if p.is_file()}
    (target/'result.json').write_text(json.dumps(record, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    print(json.dumps({'result': 'pass', 'path': str(target/'result.json'), 'live_model_calls': 0}))


if __name__ == '__main__':
    asyncio.run(main())
