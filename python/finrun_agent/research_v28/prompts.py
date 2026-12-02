"""Finite choices with program-owned evidence and complete per-node admission."""
import hashlib
from pathlib import Path
from ..model import canonical
from ..research_validation import document_hash
from .contracts import NODE_MODELS, PlannerRepairContext, AnalystRepairContext, ReviewerRepairContext
from . import PROMPT_VERSION
from .capacity import REQUEST_BYTES,MAX_OUTPUT_TOKENS,CONTEXT_TOKEN_ALLOWANCE
from .feedback import ContractError
from .catalog import catalog_for,GOAL_LABELS

PROMPTS=Path(__file__).parent.parent/'prompts/research-v2.8'

def prompt_text(node,*,repair=False):
    from .reviewer import FAIRNESS_REVIEW
    name='reviewer-fairness' if node=='reviewer' and FAIRNESS_REVIEW else node
    return '\n\n'.join((PROMPTS/(p+'.md')).read_text(encoding='utf-8').strip() for p in ['base',name]+(['repair'] if repair else []))

def node_schema(node,context=None,catalog=None):
    from .reviewer import FAIRNESS_REVIEW
    from .contracts import FairnessSelection
    schema=(FairnessSelection if node=='reviewer' and FAIRNESS_REVIEW else NODE_MODELS[node]).model_json_schema()
    if node=='planner' and context is not None:
        schema['$defs']['Question']['properties']['required_metric_refs']['items']['enum']=sorted(context.subjects)
    if node=='analyst' and catalog is not None:
        schema['$defs']['Statement']['properties']['option_id']['enum']=sorted(catalog['options'])
    if node=='reviewer' and catalog is not None:
        if FAIRNESS_REVIEW:
            # catalog is the review contract; fairness judgments exist only
            # for question targets.
            enum=(catalog.get('question_order') or [t for t in catalog['target_order']
                  if catalog['targets'][t]['target_kind']=='question'])
            schema['$defs']['FairnessVerdict']['properties']['question_id']['enum']=enum
        else:
            schema['$defs']['ReviewDecision']['properties']['target_id']['enum']=catalog['target_order']
    if node=='interpreter' and catalog is not None:
        schema['$defs']['InterpretationChoice']['properties']['relation_id']['enum']=list(catalog['relation_order'])
    return schema

def prompt_manifest(node,*,repair=False,context=None,catalog=None):
    return {'prompt_version':PROMPT_VERSION,'node':node,'repair':repair,
        'prompt_hash':hashlib.sha256(prompt_text(node,repair=repair).encode('utf-8')).hexdigest(),
        'schema_hash':document_hash(node_schema(node)),
        'effective_schema_hash':document_hash(node_schema(node,context,catalog)),
        'schema_catalog_hash':catalog['catalog_hash'] if catalog is not None else None,
        'schema_binding':context.binding.model_dump(mode='json') if context is not None else None}

def encode_request(node,model,data,*,repair=False,context=None):
    schema_catalog=(data.get('catalog') or data.get('fairness_contract')
                    or data.get('interpretation_contract') or data.get('review_contract'))
    result={'model':model,'messages':[{'role':'system','content':prompt_text(node,repair=repair)},
        {'role':'user','content':'INPUT_DATA\n'+canonical(data).decode('utf-8')+'\nOUTPUT_SCHEMA\n'+canonical(node_schema(node,context,schema_catalog)).decode('utf-8')}],
        'response_format':{'type':'json_object'},'temperature':0,'max_tokens':MAX_OUTPUT_TOKENS,
        'stream':False,'extra_body':{'thinking':{'type':'disabled'}}}
    size=len(canonical(result))
    if size>REQUEST_BYTES or size+MAX_OUTPUT_TOKENS>CONTEXT_TOKEN_ALLOWANCE:
        raise ContractError('RESEARCH_REQUEST_LIMIT')
    return result

def analyst_data(plan,session):
    return {'expected_binding':session.context.binding.model_dump(mode='json'),'expected_plan_hash':document_hash(plan),
        'catalog':catalog_for(plan,session),'questions':[q.model_dump(mode='json') for q in plan.questions]}

def analyst_capacity_check(plan,session):
    request=encode_request('analyst','deepseek-flash',analyst_data(plan,session))
    if len(canonical(request))+48*1024>REQUEST_BYTES: raise ContractError('RESEARCH_REQUEST_LIMIT')

def build_node_request(node,*,model,context,tool_session,plan=None,findings=None,review=None,
                       repair_error=None,repair_feedback=None,tool_results=None,repair_context=None):
    from .validation import validate_plan,validate_findings,validate_review,tool_capabilities
    if context!=tool_session.context: raise ContractError('RESEARCH_BINDING_MISMATCH')
    data={'expected_binding':context.binding.model_dump(mode='json')}
    if node=='planner':
        if tool_results is not None: raise ContractError('RESEARCH_NODE_SCHEMA')
        data.update(metric_catalog={r:{'value_decimal':s.value_decimal,'state':s.state} for r,s in sorted(context.subjects.items())},
            goal_codes=GOAL_LABELS,tool_registry=tool_capabilities(tool_session),
            snapshot_context={k:tool_session._data.analysis_input[k] for k in ('company','mapping_version','source_quality')},
            limits={'questions':8,'tool_choices':4,'tool_batches':32,'max_sends':7,'active_seconds':900})
        from .profile import profile_for
        data['research_profile'] = profile_for(tool_session)
        data['tool_group_contract'] = {
            'max_groups': 4,
            'coverage': 'Each question must be linked to a compatible tool; multiple questions may share a group.',
            'repair': 'Keep question IDs and required refs. First repair the rejected group tool using allowed feedback candidates; do not split one group into one group per question.',
            'group_rule': 'financial_context supports multiple selected questions when its registry capabilities cover all their topics and metric IDs; question_ids is always an array of actual selected question IDs.',
            'invalid': 'Five groups are rejected even if every individual tool is compatible.',
            'compatibility_source': '/tool_registry supported_topics and supported_metric_ids must both contain every covered question.'}
        refs=sorted(context.subjects)
        example=next((r for r in reversed(refs) if context.subjects[r].state=='available'),refs[-1])
        data['reference_examples']={'valid':example,'invalid_metric_name_only':example.split(':',1)[1],
            'instruction':'Copy exact catalog keys. Dates are actual reporting dates; never invent calendar quarter ends.'}
    else:
        plan=validate_plan(plan,tool_session)
        receipts=tool_session.validate_results(plan,tool_results or []) if node in ('analyst','reviewer') else {}
        if node=='interpreter':
            findings=validate_findings(findings,tool_session,plan)
            from .interpreter import interpretation_contract_for
            data['interpretation_contract']=interpretation_contract_for(findings)
        elif node=='analyst':
            data=analyst_data(plan,tool_session)
            if repair_error and repair_error.code=='RESEARCH_REVIEW_REVISION':
                prior=validate_findings(findings,tool_session,plan)
                checked=validate_review(review,tool_session,plan,prior)
                if checked.status!='revise': raise ContractError('RESEARCH_REVIEW_CONTRADICTION')
                data['revision']={'selection':prior.selection.model_dump(mode='json'),'review':checked.model_dump(mode='json')}
        else:
            findings=validate_findings(findings,tool_session,plan)
            from ..research_v22.prompts import selected_projection
            from .reviewer import review_contract_for, model_review_contract, model_findings, FAIRNESS_REVIEW
            if FAIRNESS_REVIEW:
                # Era 3.0 (附J 方向 1): the model judges fairness only. The
                # compiled findings, semantic catalogs and check grammar are
                # not sent; the fairness contract carries per-question selected
                # and addable legal options.
                from .reviewer import fairness_contract_for
                data['fairness_contract']=fairness_contract_for(findings,catalog_for(plan,tool_session))
            else:
                refs={f['metric_ref'] for f in findings.facts}
                projection=selected_projection(tool_session,refs)
                review_contract=review_contract_for(findings,catalog_for(plan,tool_session))
                data['review_contract']=review_contract
                # Every selected option is already present on its compiled atom.
                # Avoid a second copy of the model selection, not evidence or prose.
                data.update(compiled_findings=model_findings(findings),
                    questions=[q.model_dump(mode='json') for q in plan.questions],
                    semantic_catalog=projection['semantic_catalog'],dependency_catalog=projection['dependency_catalog'])
        data['tool_receipts']=[{'call_id':k,'tool_name':v['tool_name'],'tool_result_ref':v['tool_result_ref']} for k,v in sorted(receipts.items())]
    if repair_error:
        from .effects import safe_feedback
        data['REPAIR_DATA']={'node':node,'error_code':repair_error.code,'feedback':safe_feedback(repair_feedback)}
        if repair_context is not None:
            from .feedback import parse
            context_model = PlannerRepairContext if node=='planner' else AnalystRepairContext if node=='analyst' else ReviewerRepairContext if node=='reviewer' else None
            if context_model is None:
                raise ContractError('RESEARCH_BINDING_MISMATCH')
            checked=parse(context_model,repair_context)
            if checked.binding!=context.binding or len(canonical(repair_context))>24*1024:
                raise ContractError('RESEARCH_BINDING_MISMATCH')
            if node=='planner':
                metric_ids={r.split(':',1)[1] for r in context.subjects}
                for q in checked.questions:
                    for ref in q.required_metric_refs:
                        if isinstance(ref,str) and ref not in context.subjects or not isinstance(ref,str) and ref.known_metric_id is not None and ref.known_metric_id not in metric_ids:
                            raise ContractError('RESEARCH_METRIC_REF_UNKNOWN')
            elif node=='analyst':
                catalog=data['catalog']
                if checked.plan_hash!=catalog['plan_hash'] or checked.catalog_hash!=catalog['catalog_hash']:
                    raise ContractError('RESEARCH_CATALOG_MISMATCH')
                if sum(len(t.statements) for t in checked.themes)>192:
                    raise ContractError('RESEARCH_TOTAL_STATEMENT_LIMIT')
                for theme in checked.themes:
                    if any(s.option_id is not None and s.option_id not in catalog['options'] for s in theme.statements):
                        raise ContractError('RESEARCH_OPTION_UNKNOWN')
                    for v in theme.verification_requests:
                        if v.question_index is not None and v.question_index>=len(catalog['answer_contracts']) or v.scope_id is not None and v.scope_id not in catalog['scopes']:
                            raise ContractError('RESEARCH_REFERENCE_UNKNOWN')
            else:
                if FAIRNESS_REVIEW:
                    # Fairness-era reviewer rejections carry bounded feedback
                    # only; there is no legacy draft view to replay.
                    raise ContractError('RESEARCH_BINDING_MISMATCH')
                from .reviewer import validate_repair_view
                validate_repair_view(checked,data['review_contract'])
            data['REPAIR_DATA']['previous_draft_view']=repair_context
    if node == 'reviewer':
        data.pop('expected_binding', None)
        if not FAIRNESS_REVIEW:
            data['review_contract'] = model_review_contract(data['review_contract'])
        data['contract'] = {'prompt_version': PROMPT_VERSION, 'node': node, 'repair': repair_error is not None}
        if 'previous_draft_view' in data.get('REPAIR_DATA', {}):
            data['REPAIR_DATA']['previous_draft_view'] = {k: v for k, v in repair_context.items() if k in {'structure_valid', 'rows'}}
    else:
        data['contract']=prompt_manifest(node,repair=repair_error is not None,context=context,
            catalog=data.get('catalog') or data.get('interpretation_contract') or data.get('review_contract'))
    return encode_request(node,model,data,repair=repair_error is not None,context=context)
