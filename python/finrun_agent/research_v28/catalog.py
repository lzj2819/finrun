"""Program-owned atomic evidence and bounded scopes from one frozen snapshot."""
from collections import defaultdict
from decimal import Decimal

from ..research_validation import document_hash
from .semantics import semantic_catalog, metric_definitions
from finrun_tools.history_metrics import Engine
from finrun_tools.research import comparison_groups

GOAL_LABELS = {'value_state':'核对所选指标数值与状态', 'sign_summary':'核对所选指标数值符号',
    'cross_period_order':'核对所选同指标期间的大小关系', 'data_availability':'核对所选数据可用性',
    'accounting_definition':'核对已有公式及实际依赖区间', 'growth_direction_pair':'核对收入与归母利润的TTM同比方向', 'cashflow_profit_relation':'核对同期现金流与合并利润的数量关系'}
GOAL_PREDICATES = {'value_state':{'value_available'}, 'sign_summary':{'value_positive','value_negative','value_zero'},
    'accounting_definition':{'formula_definition'}, 'data_availability':{'value_available'},
    'cross_period_order':{'period_higher','period_lower','period_equal','comparison_unavailable'}}
LIMIT_PREDICATES = {'missing_dependency','comparison_unavailable','relation_unavailable'}


def verification_reasons(scope):
    reason = str(scope['reason'] or '')
    allowed = {'operating_context_not_in_current_data'}
    if 'missing_field' in reason: allowed.add('missing_financial_field')
    if any(x in reason for x in ('definition', 'unverified', 'dependency')): allowed.add('unverified_definition')
    if any(x in reason for x in ('period', 'stage', 'calendar')): allowed.add('unverified_fiscal_period')
    if any(x in reason for x in ('currency', 'scope')): allowed.add('noncomparable_currency_scope')
    return sorted(allowed)


def catalog_for(plan, session):
    binding = session.context.binding.model_dump(mode='json')
    refs = sorted({r for q in plan.questions for r in q.required_metric_refs})
    semantics = semantic_catalog(session._data, refs)
    # One immutable frozen input, one parsed Engine. The existing comparison
    # function and exact selected operands stay unchanged for every scope.
    metrics=metric_definitions(session._data)
    engine=Engine(session._data.analysis_input)
    facts, scopes, by_ref = {}, {}, {}
    for ref in refs:
        s, sem = session.context.subjects[ref], semantics[ref]
        fid = 'f_' + document_hash({'binding':binding,'ref':ref})[:20]
        by_ref[ref] = fid
        facts[fid] = {'fact_id':fid,'metric_ref':ref,'period_end':s.period_end,
            'value_decimal':s.value_decimal,'state':s.state,'reason':s.reason,'unit':s.unit,'currency':s.currency,
            'formula_id':sem['formula_id'],'semantic_hash':sem['semantic_hash'],
            'evidence_refs':list(s.evidence_refs),'formula_text':sem['formula_text']}

    def add(selected):
        ids = [by_ref[r] for r in selected]
        sid = 'scope_' + document_hash({'binding':binding,'refs':selected})[:20]
        if len(selected)==1:
            f=facts[ids[0]]
            if f['state']=='unknown': predicates=['missing_dependency']
            else:
                number=Decimal(f['value_decimal'])
                predicates=['value_available','formula_definition','value_positive' if number>0 else 'value_negative' if number<0 else 'value_zero']
            state,reason='single_period',f['reason']
        else:
            group=comparison_groups(engine,{r:metrics[r] for r in selected})
            assert len(group)==1
            state,reason=group[0]['state'],group[0]['reason']
            if state!='comparable': predicates=['comparison_unavailable']
            else:
                left,right=[Decimal(facts[i]['value_decimal']) for i in ids]
                predicates=['period_higher' if right>left else 'period_lower' if right<left else 'period_equal']
        scopes[sid]={'scope_id':sid,'fact_ids':ids,'allowed_predicates':predicates,
            'comparison_state':state,'reason':reason}
        scopes[sid]['allowed_missing_evidence'] = verification_reasons(scopes[sid])
        return sid

    for ref in refs: add([ref])
    contracts={}
    for q in plan.questions:
        allowed=[]
        from .profile import RELATION_GOALS
        if q.goal_code in RELATION_GOALS:
            from .relations import relation_scope
            scope = relation_scope(q.goal_code, q.required_metric_refs,
                                   {ref: facts[by_ref[ref]] for ref in q.required_metric_refs},
                                   semantics, binding)
            scope['allowed_missing_evidence'] = verification_reasons(scope)
            scopes[scope['scope_id']] = scope
            contracts[q.question_id] = {'goal_code': q.goal_code,
                'required_fact_ids': sorted(by_ref[r] for r in q.required_metric_refs),
                'allowed_scope_ids': [scope['scope_id']], 'text': GOAL_LABELS[q.goal_code],
                'slot_id': q.slot_id}
            continue
        for ref in q.required_metric_refs: allowed.append(add([ref]))
        groups=defaultdict(list)
        for ref in q.required_metric_refs: groups[ref.split(':',1)[1]].append(ref)
        pairs=[]
        for values in groups.values():
            values=sorted(values)
            if len(values)>1:
                pairs.extend(zip(values,values[1:]))
                pairs.append((values[0],values[-1]))
        for pair in sorted(set(pairs)): allowed.append(add(list(pair)))
        contracts[q.question_id]={'goal_code':q.goal_code,'required_fact_ids':sorted(by_ref[r] for r in q.required_metric_refs),
            'allowed_scope_ids':sorted(set(allowed)), 'text':GOAL_LABELS[q.goal_code], 'slot_id':q.slot_id}
    options = {}
    for qid, contract in contracts.items():
        permitted = []
        for sid in contract['allowed_scope_ids']:
            scope = scopes[sid]
            predicates = sorted(eligible(scope, contract['goal_code']))
            if predicates:
                permitted.append(sid)
            for predicate in predicates:
                option_id = 'opt_' + document_hash({'binding': binding, 'question_id': qid,
                                                    'scope_id': sid, 'predicate': predicate, 'rule': scope.get('relation')})[:20]
                options[option_id] = {'option_id': option_id, 'question_id': qid,
                                     'scope_id': sid, 'predicate': predicate,
                                     'fact_ids': list(scope['fact_ids']),
                                     'coverage_role': 'blocked' if predicate in LIMIT_PREDICATES else 'analysed'}
        contract['allowed_scope_ids'] = permitted
        contract['allowed_option_ids'] = sorted(o for o, option in options.items() if option['question_id'] == qid)
    core={'schema_version':'research-evidence-catalog.2.8','binding':binding,'plan_hash':document_hash(plan),
          'facts':facts,'scopes':scopes,'options':options,'answer_contracts':contracts}
    return {**core,'catalog_hash':document_hash(core)}


def eligible(scope, goal):
    from .profile import RELATION_GOALS
    if goal in RELATION_GOALS:
        return set(scope['allowed_predicates']) if scope.get('scope_type') == 'cross_metric_relation' else set()
    return set(scope['allowed_predicates']) & (GOAL_PREDICATES[goal] | LIMIT_PREDICATES)
