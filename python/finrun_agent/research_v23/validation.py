"""Independent 2.3 contracts with deterministic compilation and replay."""
from ..research_validation import document_hash, ResearchContractError
from ..research_v22.validation import compile_plan as compile_tool_plan
from .contracts import PlanSelection, CompiledPlan, Budget
from .feedback import ContractError, CODES, parse, reject
from .catalog import GOAL_LABELS
from .compiler import validate_findings, validate_review


def compile_plan(value, session):
    selection=parse(PlanSelection,value)
    # Reuse the existing fixed-tool batching policy, not the old Findings DTO.
    source=selection.model_dump(mode='json')
    source['schema_version']='research-plan-selection.2.2'
    for q in source['questions']:
        q['text']=GOAL_LABELS[q.pop('goal_code')]+'。'
    for choice in source['tool_choices']: choice['reason']='核对已选冻结指标及来源。'
    try: tools=compile_tool_plan(source,session)
    except ResearchContractError as exc:
        code=exc.code if exc.code in CODES else 'RESEARCH_NODE_SCHEMA'
        raise ContractError(code,'/tool_choices',stage='plan') from None
    result=CompiledPlan(schema_version='research-plan-compiled.2.3',binding=selection.binding,
        selection=selection,questions=selection.questions,tool_intents=tools.tool_intents,
        stop_conditions=selection.stop_conditions,budget=Budget())
    from .catalog import catalog_for, eligible
    catalog=catalog_for(result,session)
    for index,q in enumerate(result.questions):
        contract=catalog['answer_contracts'][q.question_id]
        covered={f for sid in contract['allowed_scope_ids'] if eligible(catalog['scopes'][sid],q.goal_code) for f in catalog['scopes'][sid]['fact_ids']}
        if set(contract['required_fact_ids'])-covered:
            raise ContractError('RESEARCH_COVERAGE_INCOMPLETE',f'/questions/{index}/goal_code',stage='plan')
    from .prompts import analyst_capacity_check
    analyst_capacity_check(result,session)
    return result


def validate_plan(value,session):
    compiled=parse(CompiledPlan,value)
    expected=compile_plan(compiled.selection,session)
    if compiled!=expected: reject('RESEARCH_COMPILED_MISMATCH')
    return expected


def validate_node_output(node,value,session,*,plan=None,findings=None,review=None,compiled=False):
    if node=='planner': return validate_plan(value,session) if compiled else compile_plan(value,session)
    plan=validate_plan(plan,session)
    if node=='analyst': return validate_findings(value,session,plan)
    if node=='reviewer': return validate_review(value,session,plan,findings)
    reject('RESEARCH_NODE_SCHEMA')
