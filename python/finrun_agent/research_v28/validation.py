"""Native plan admission and independent, safe diagnostics."""
import re
from collections import Counter
from finrun_tools.research import REGISTRY
from ..research_validation import document_hash
from .contracts import PlanSelection, PlanDraft, CompiledPlan, Budget
from .feedback import ContractError, parse, reject, issue
from .compiler import validate_findings, validate_review

REF = re.compile(r'^\d{4}-\d{2}-\d{2}:[a-z][a-z0-9_]*$')
TOPICS = ('profitability_growth','cashflow_quality','debt_liquidity','period_comparability','data_coverage')
SPECIAL_TOPICS = {'analyze_cashflow_quality':'cashflow_quality','analyze_debt_liquidity':'debt_liquidity'}

def tool_capabilities(session):
    ids=sorted({r.split(':',1)[1] for r in session.context.subjects})
    return [{'name':s.name,'description':s.description,
             'supported_topics':[SPECIAL_TOPICS[s.name]] if s.name in SPECIAL_TOPICS else list(TOPICS),
             'supported_metric_ids':sorted(s.metric_names) if s.metric_names is not None else ids,
             'reference_scope':'Select full metric_catalog keys; metric IDs describe capabilities only.'}
            for s in REGISTRY.values()]

def draft_view(draft,session):
    known=session.context.subjects;ids={r.split(':',1)[1] for r in known}
    counts=Counter(q.question_id for q in draft.questions)
    positions={q.question_id:i for i,q in enumerate(draft.questions) if counts[q.question_id]==1}
    questions=[]
    for index,q in enumerate(draft.questions):
        refs=[]
        for ref in q.required_metric_refs:
            metric=ref.split(':',1)[-1]
            refs.append(ref if ref in known else {'invalid_reference':True,**({'known_metric_id':metric} if metric in ids else {})})
        questions.append({'question_index':index,'slot_id':q.slot_id,'topic':q.topic,'goal_code':q.goal_code,'required_metric_refs':refs})
    return {'schema_version':'research-plan-repair-context.2.8','structure_valid':True,
            'binding':session.context.binding.model_dump(mode='json'),'draft_hash':document_hash(draft),'questions':questions,
            'tool_choices':[{'choice_index':i,'tool':c.tool,'question_indices':[positions[q] for q in c.question_ids if q in positions],
                             'unresolved_question_links':sum(q not in positions for q in c.question_ids)} for i,c in enumerate(draft.tool_choices)],
            'stop_conditions':list(draft.stop_conditions)}

def compile_plan(value,session):
    draft=parse(PlanDraft,value);known=session.context.subjects
    known_ids={r.split(':',1)[1] for r in known};issues=[];invalid_refs=False;seen=set()
    def add(code,path,**kwargs): issues.append(issue(code,path,**kwargs))
    if draft.binding!=session.context.binding: add('RESEARCH_BINDING_MISMATCH','/binding')
    for qi,q in enumerate(draft.questions):
        path=f'/questions/{qi}'
        if q.question_id in seen: add('RESEARCH_DUPLICATE_ID',path+'/question_id')
        seen.add(q.question_id);refs=set()
        for ri,ref in enumerate(q.required_metric_refs):
            rp=path+f'/required_metric_refs/{ri}'
            if ref in refs: add('RESEARCH_DUPLICATE_REFERENCE',rp)
            refs.add(ref)
            if ref not in known:
                invalid_refs=True
                code='RESEARCH_METRIC_REF_FORMAT' if not REF.fullmatch(ref) else 'RESEARCH_METRIC_REF_UNKNOWN'
                metric=ref.split(':',1)[-1]
                candidates=sorted((r for r in known if r.split(':',1)[1]==metric),reverse=True) if metric in known_ids else []
                row=issue(code,rp,allowed=candidates or None,allowed_limit=3,action='select_complete_reference')
                row['catalog_path']='/metric_catalog';issues.append(row)
    from .profile import validate_profile
    validate_profile(draft.questions, session)
    questions={q.question_id:q for q in draft.questions};signatures=set()
    for ti,choice in enumerate(draft.tool_choices):
        path=f'/tool_choices/{ti}'
        if choice.intent_id in seen: add('RESEARCH_DUPLICATE_ID',path+'/intent_id')
        seen.add(choice.intent_id);qseen=set();selected=[]
        for ji,qid in enumerate(choice.question_ids):
            jp=path+f'/question_ids/{ji}'
            if qid in qseen: add('RESEARCH_DUPLICATE_REFERENCE',jp)
            qseen.add(qid);q=questions.get(qid)
            if q is None: add('RESEARCH_QUESTION_UNKNOWN',jp);continue
            selected.extend(q.required_metric_refs);topic=SPECIAL_TOPICS.get(choice.tool)
            if topic and q.topic!=topic:
                add('RESEARCH_TOOL_TOPIC_MISMATCH',path+'/tool',allowed=['financial_context','compare_period_metrics'],
                    action='select_compatible_tool',related_path=f'/questions/{draft.questions.index(q)}/topic')
            spec=REGISTRY[choice.tool]
            if spec.metric_names is not None:
                qi=draft.questions.index(q)
                for ri,ref in enumerate(q.required_metric_refs):
                    metric=ref.split(':',1)[-1]
                    if metric in known_ids and metric not in spec.metric_names:
                        add('RESEARCH_TOOL_METRIC_SCOPE',path+'/tool',allowed=['financial_context','compare_period_metrics'],
                            action='select_compatible_tool',related_path=f'/questions/{qi}/required_metric_refs/{ri}')
        signature=(choice.tool,tuple(sorted(set(selected))))
        if signature in signatures: add('RESEARCH_DUPLICATE_TOOL_INTENT',path+'/tool')
        signatures.add(signature)
    if len(set(draft.stop_conditions))!=len(draft.stop_conditions): add('RESEARCH_DUPLICATE_REFERENCE','/stop_conditions')
    if 'remaining_budget_insufficient' not in draft.stop_conditions: add('RESEARCH_STOP_CONDITION','/stop_conditions',allowed=['remaining_budget_insufficient'])
    if issues:
        raise ContractError(issues[0]['code'],issues=issues,stage='plan',
                            blocked_checks=['goal_answerability','tool_batches','analyst_capacity'] if invalid_refs else ['plan_compilation'],repair_context=draft_view(draft,session))
    selection=parse(PlanSelection,draft);intents=[]
    for choice in selection.tool_choices:
        refs=sorted({r for qid in choice.question_ids for r in questions[qid].required_metric_refs})
        for offset in range(0,len(refs),12):
            batch=refs[offset:offset+12];arguments={'metric_refs':batch,'period_ids':sorted({known[r].period_end for r in batch})}
            session._data.validate_arguments(choice.tool,arguments)
            identifier='batch_'+document_hash(choice)[:32]+'_'+str(offset//12+1)
            intents.append({**choice.model_dump(mode='json'),'intent_id':identifier,**arguments,'reason':'核对已选冻结指标及来源。'})
    if len(intents)>32: raise ContractError('RESEARCH_TOOL_REFERENCE_LIMIT','/tool_choices')
    result=CompiledPlan(schema_version='research-plan-compiled.2.8',binding=selection.binding,selection=selection,questions=selection.questions,tool_intents=intents,stop_conditions=selection.stop_conditions,budget=Budget())
    from .catalog import catalog_for,eligible
    catalog=catalog_for(result,session);issues=[]
    for index,q in enumerate(result.questions):
        contract=catalog['answer_contracts'][q.question_id]
        covered={f for sid in contract['allowed_scope_ids'] if eligible(catalog['scopes'][sid],q.goal_code) for f in catalog['scopes'][sid]['fact_ids']}
        if set(contract['required_fact_ids'])-covered: add('RESEARCH_COVERAGE_INCOMPLETE',f'/questions/{index}/goal_code')
    if issues: raise ContractError(issues[0]['code'],issues=issues,stage='plan',repair_context=draft_view(draft,session))
    from .prompts import analyst_capacity_check
    analyst_capacity_check(result,session)
    return result

def validate_plan(value,session):
    compiled=parse(CompiledPlan,value);expected=compile_plan(compiled.selection,session)
    if compiled!=expected: reject('RESEARCH_COMPILED_MISMATCH')
    return expected

def validate_node_output(node,value,session,*,plan=None,findings=None,review=None,compiled=False,source=None):
    if node=='planner': return validate_plan(value,session) if compiled else compile_plan(value,session)
    plan=validate_plan(plan,session)
    if node=='analyst': return validate_findings(value,session,plan)
    if node=='reviewer':
        if compiled: return validate_review(value,session,plan,findings)
        from .reviewer import compile_model_review
        return compile_model_review(value,session,plan,findings,source)
    if node=='interpreter':
        from .interpreter import compile_interpretations, validate_interpretation
        if compiled: return validate_interpretation(value,session,plan,findings)
        return compile_interpretations(value,session,plan,findings,source)
    reject('RESEARCH_NODE_SCHEMA')
