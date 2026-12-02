"""Explicitly synthetic review sources for offline examples, never live receipts."""
import copy
import json

from finrun_agent.research_v27.compiler import compile_findings
from finrun_agent.research_v27.reviewer import compile_review, review_request_hash
from finrun_agent.research_v27.prompts import build_node_request
from finrun_agent.research_v27.feedback import ContractError
from finrun_tools.history_metrics import digest


def preview_source(session, plan, findings, tools=(), request=None):
    request = request or build_node_request('reviewer',model='deepseek-flash',context=session.context,
        tool_session=session,plan=plan,findings=findings,tool_results=list(tools))
    refs={'planner':'b'*64,'analyst':'c'*64}
    tool_refs={'r_tool_'+str(i+1):digest(tool) for i,tool in enumerate(tools)}
    context={'schema_version':'research-review-source.2.7','binding':session.context.binding.model_dump(mode='json'),
        'model_step':'r_reviewer_1','request':request,'node_refs':refs,'tool_refs':tool_refs}
    return {'context':context,'context_ref':digest(context),'operation_id':'o_synthetic_preview',
        'attempt_id':'a_synthetic_preview','model_step':'r_reviewer_1','model_ref':'a'*64,
        'input_hash':review_request_hash(session.context.binding,request,refs,tool_refs)}


def program_review(value,session,plan,findings,tools=(),request=None):
    return compile_review(value,session,plan,findings,preview_source(session,plan,findings,tools,request))


def preview_metadata(review):
    return {'node_refs':review['source']['node_refs'],'tool_refs':review['source']['tool_refs'],
            'model_refs':[review['source']['model_ref']]}


def invalid_review(review,session,plan,findings,tools=()):
    value={'decisions':copy.deepcopy(review['decisions'])}
    row=value['decisions'][0]
    row['comparability']='not_applicable' if row['comparability']=='pass' else 'pass'
    try:program_review(value,session,plan,findings,tools)
    except ContractError as error:return value,error
    raise AssertionError('Invalid applicability admitted')


async def revision_example(session,plan,findings,tools,model):
    selection=findings.selection.model_dump(mode='json')
    from finrun_agent.research_v27.catalog import catalog_for
    catalog=catalog_for(plan,session)
    selected={s['option_id'] for t in selection['themes'] for s in t['statements']}
    for ti in reversed(range(len(selection['themes']))):
        for si in reversed(range(len(selection['themes'][ti]['statements']))):
            changed=copy.deepcopy(selection)
            if len(changed['themes'][ti]['statements'])<=1:continue
            removed=changed['themes'][ti]['statements'].pop(si);option=catalog['options'][removed['option_id']]
            covered={f for oid in selected if oid!=removed['option_id'] and catalog['options'][oid]['question_id']==option['question_id'] for f in catalog['options'][oid]['fact_ids']}
            if not set(option['fact_ids'])<=covered:continue
            try:reduced=compile_findings(changed,session,plan)
            except ContractError:continue
            request=build_node_request('reviewer',model=model.model,context=session.context,tool_session=session,plan=plan,findings=reduced,tool_results=tools)
            review=json.loads((await model.complete(request))['message']['content'])
            decision=next(d for d in review['decisions'] if d['target_id']==option['question_id'])
            decision.update(decision='repair',coverage='fail',reason_code='selection_bias',objections=[{
                'kind':'selection_bias','check':'coverage','fact_ids':option['fact_ids'],'statement_ids':[],
                'action':'add_option','option_id':removed['option_id']}])
            return reduced,program_review(review,session,plan,reduced,tools,request).model_dump(mode='json')
    return None
