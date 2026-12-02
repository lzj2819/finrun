"""Live selection-bias probe (附H #6 live half; 附J direction 1 measurement).

The offline probe (test_research28_selection_bias_probe.py) proved the defect
class compiles cleanly: dropping a selectable pair whose facts stay covered.
This script runs the LIVE half — one real reviewer send per market (exactly
three sends total, no retries) with the biased findings, and measures whether
the reviewer catches the bias.

Era history: under the legacy 2.8/2.9 grammar (2026-11-08 run) the reviewer
false-passed 3/3 (~125KB requests, full check grammar). Since era 3.0
(ADR-0031) the reviewer answers only the fairness question per question
target (~16KB requests); this script now measures whether the narrower
contract catches the same injected defect.

  python scripts/agent_selection_bias_live.py
"""
from __future__ import annotations

import asyncio
import datetime as dt
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'python'))
sys.path.insert(0, str(ROOT / 'scripts'))

from model_settings import load as load_settings  # noqa: E402

MARKETS = ('CN', 'HK', 'US')


def load_case(market):
    data = json.loads((ROOT / 'contracts/fixtures/research-2.8-live-regressions.json').read_text(encoding='utf-8'))
    return data['cases'][market]


def injectable_selection(market):
    """Same construction as the offline probe: the first droppable pair whose
    coverage stays complete and whose option remains addable."""
    from finrun_agent.research_v28.tools import ResearchToolSession
    from finrun_agent.research_v28.effects import validated_documents
    from finrun_agent.research_v28.compiler import compile_findings
    from finrun_agent.research_v28.catalog import catalog_for
    case = load_case(market)
    session = ResearchToolSession.from_snapshot(
        case['frozen'], snapshot_id=case['binding']['snapshot_id'], input_hash=case['binding']['input_hash'])
    documents = case['documents']
    plan = validated_documents(session, {'planner': documents['planner']})['planner']
    rebinding = catalog_for(plan, session)['catalog_hash']
    base = documents['analyst']['selection']
    for theme_idx, theme in enumerate(base['themes']):
        if len(theme['statements']) < 3:
            continue
        for drop_idx in range(len(theme['statements'])):
            selection = json.loads(json.dumps(base))
            dropped = selection['themes'][theme_idx]['statements'].pop(drop_idx)
            selection['catalog_hash'] = rebinding
            try:
                findings = compile_findings(selection, session, plan)
            except Exception:
                continue
            contract = catalog_for(plan, session)
            from finrun_agent.research_v28.reviewer import review_contract_for
            review = review_contract_for(findings, contract)
            remaining = {s['statement_id'] for s in selection['themes'][theme_idx]['statements']}
            for tid, target in review['targets'].items():
                if target['target_kind'] != 'question':
                    continue
                if not (remaining & set(target.get('statement_ids', []))):
                    continue
                if (not target['coverage_proof']['missing_fact_ids']
                        and dropped['option_id'] in target['allowed_addition_option_ids']):
                    return session, plan, selection, dropped, tid, findings
            break
    raise SystemExit(f'{market}: no injectable selection found')


def classify(verdicts, question_id, dropped_option):
    """Map the fairness reviewer's parsed verdicts to a probe outcome."""
    adds = {v.question_id: v.add_option_id for v in verdicts if v.verdict == 'add_option'}
    if adds.get(question_id) == dropped_option:
        return 'flagged_and_fixed', adds
    if adds:
        return 'flagged_wrong_option', adds
    return 'false_pass', adds


async def run_market(market, model_name, config):
    from finrun_agent.model_gateway import build_model
    from finrun_agent.research_v28.prompts import build_node_request
    from finrun_agent.research_v28.feedback import parse, ContractError
    from finrun_agent.research_v28.contracts import FairnessSelection
    from finrun_agent.research_v28.reviewer import fairness_contract_for
    from finrun_agent.research_v28.catalog import catalog_for
    from finrun_tools.research import execute_request
    from finrun_agent.model import canonical
    session, plan, selection, dropped, question_id, findings = injectable_selection(market)
    requests = session.prepare_requests(plan)
    tool_results = [execute_request(request['tool_name'], request) for request in requests]
    session.validate_results(plan, tool_results)
    request = build_node_request('reviewer', model=model_name, context=session.context,
                                 tool_session=session, plan=plan,
                                 findings=findings.model_dump(mode='json'), tool_results=tool_results)
    fairness = fairness_contract_for(findings, catalog_for(plan, session))
    addable = {q['question_id']: [o['option_id'] for o in q['addable_options']] for q in fairness['questions']}
    model = build_model(config)
    try:
        reply = await model.complete(request)
    finally:
        await model.close()
    result = {'market': market, 'question_id': question_id, 'dropped_option': dropped['option_id'],
              'request_bytes': len(canonical(request)), 'addable_at_injection': addable,
              'usage': reply.get('usage'), 'finish_reason': reply.get('finish_reason')}
    try:
        parsed = parse(FairnessSelection, reply['message']['content'])
    except ContractError as error:
        return {**result, 'outcome': 'invalid_output', 'error_code': error.code}
    outcome, adds = classify(parsed.verdicts, question_id, dropped['option_id'])
    return {**result, 'outcome': outcome, 'add_option_verdicts': adds}


async def main_async() -> int:
    settings = load_settings()
    from finrun_agent.model import ModelConfig
    config = ModelConfig(api_key=settings.key, model=settings.model)
    results = []
    for market in MARKETS:
        try:
            results.append(await run_market(market, settings.model, config))
        except Exception as error:  # noqa: BLE001 — record, do not retry
            results.append({'market': market, 'outcome': 'error', 'error': f'{type(error).__name__}: {error}'})
        print(json.dumps(results[-1], ensure_ascii=False))
    outcomes = [row.get('outcome') for row in results]
    judged = [row for row in outcomes if row in ('flagged_and_fixed', 'flagged_wrong_option', 'false_pass')]
    false_passes = outcomes.count('false_pass')
    summary = {'schema_version': 'agent-selection-bias-live.2',
               'grammar': 'research-review-fairness.1',
               'model': settings.model, 'sends': len(results),
               'outcomes': outcomes,
               'judged': len(judged),
               'false_passes': false_passes,
               'false_pass_rate': (false_passes / len(judged)) if judged else None}
    stamp = dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    out_dir = ROOT / 'artifacts/validation' / f'agent-selection-bias-live-{stamp}'
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / 'summary.json').write_text(
        json.dumps({'summary': summary, 'results': results}, ensure_ascii=False, indent=1, sort_keys=True) + '\n',
        encoding='utf-8')
    print('summary:', json.dumps(summary, ensure_ascii=False))
    print('wrote', out_dir / 'summary.json')
    return 0


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    raise SystemExit(asyncio.run(main_async()))
