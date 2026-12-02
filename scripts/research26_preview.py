"""Synthetic review/revision examples for offline measurement, never provider calls."""
import copy
import json

from finrun_agent.research_v26.compiler import compile_findings, validate_review
from finrun_agent.research_v26.prompts import build_node_request
from finrun_agent.research_v26.feedback import ContractError


def invalid_review(review, session, plan, findings):
    value = copy.deepcopy(review)
    row = value['decisions'][0]
    row['comparability'] = 'not_applicable' if row['comparability'] == 'pass' else 'pass'
    try:
        validate_review(value, session, plan, findings)
    except ContractError as error:
        return value, error
    raise AssertionError('Invalid applicability was admitted')


async def revision_example(session, plan, findings, tools, model):
    """Omit one redundant choice, preserving required fact proof, then request it explicitly."""
    selection = findings.selection.model_dump(mode='json')
    from finrun_agent.research_v26.catalog import catalog_for
    catalog = catalog_for(plan, session)
    selected = {s['option_id'] for t in selection['themes'] for s in t['statements']}
    for ti in reversed(range(len(selection['themes']))):
        for si in reversed(range(len(selection['themes'][ti]['statements']))):
            changed = copy.deepcopy(selection)
            if len(changed['themes'][ti]['statements']) <= 1:
                continue
            removed = changed['themes'][ti]['statements'].pop(si)
            option = catalog['options'][removed['option_id']]
            other_facts = {f for oid in selected if oid != removed['option_id']
                           and catalog['options'][oid]['question_id'] == option['question_id']
                           for f in catalog['options'][oid]['fact_ids']}
            if not set(option['fact_ids']) <= other_facts:
                continue
            try:
                reduced = compile_findings(changed, session, plan)
            except ContractError:
                continue
            request = build_node_request('reviewer', model=model.model, context=session.context,
                tool_session=session, plan=plan, findings=reduced, tool_results=tools)
            response = await model.complete(request)
            review = json.loads(response['message']['content'])
            data = json.loads(request['messages'][1]['content'].split('INPUT_DATA\n')[1].split('\nOUTPUT_SCHEMA')[0])
            option = data['review_contract']['addition_options'][removed['option_id']]
            decision = next(d for d in review['decisions'] if d['target_id'] == option['question_id'])
            decision.update(decision='repair', coverage='fail', reason_code='selection_bias', objections=[{
                'kind': 'selection_bias', 'check': 'coverage', 'fact_ids': option['fact_ids'], 'statement_ids': [],
                'action': 'add_option', 'option_id': option['option_id']}])
            review['status'] = 'revise'
            validate_review(review, session, plan, reduced)
            return reduced, review
    return None
