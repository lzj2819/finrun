"""Closed model choices; compiled documents are rebuilt, never model-authored."""
from typing import Annotated, Literal, Union
from pydantic import Field, TypeAdapter
from ..models.research import ClosedModel, Binding, Identifier, References, RequiredIds, Fingerprint, ToolIntent, ToolName, StopCondition, Topic
from ..research_v22.contracts import Budget
from .capacity import MAX_FACTS,MAX_STATEMENTS,MAX_REVIEW_TARGETS,MAX_THEMES

Goal = Literal['value_state', 'sign_summary', 'cross_period_order', 'data_availability', 'accounting_definition']
Predicate = Literal['value_available', 'value_positive', 'value_negative', 'value_zero', 'formula_definition', 'period_higher', 'period_lower', 'period_equal', 'missing_dependency', 'comparison_unavailable']
ThemeID = Literal['summary', 'profitability_growth', 'cashflow_quality', 'debt_liquidity', 'period_comparability', 'data_coverage', 'definitions', 'limitations']
MissingEvidence = Literal['missing_financial_field', 'unverified_definition', 'unverified_fiscal_period', 'noncomparable_currency_scope', 'operating_context_not_in_current_data']

class Question(ClosedModel):
    question_id: Identifier
    topic: Topic
    goal_code: Goal
    required_metric_refs: References

class ToolChoice(ClosedModel):
    intent_id: Identifier
    question_ids: RequiredIds
    tool: ToolName

class PlanSelection(ClosedModel):
    schema_version: Literal['research-plan-selection.2.3']
    binding: Binding
    questions: Annotated[list[Question], Field(min_length=1, max_length=8)]
    tool_choices: Annotated[list[ToolChoice], Field(max_length=4)]
    stop_conditions: Annotated[list[StopCondition], Field(min_length=1, max_length=4)]

class CompiledPlan(ClosedModel):
    schema_version: Literal['research-plan-compiled.2.3']
    binding: Binding
    selection: PlanSelection
    questions: Annotated[list[Question], Field(min_length=1, max_length=8)]
    tool_intents: Annotated[list[ToolIntent], Field(max_length=32)]
    stop_conditions: Annotated[list[StopCondition], Field(min_length=1, max_length=4)]
    budget: Budget

class Statement(ClosedModel):
    statement_id: Identifier
    scope_id: Identifier
    predicate: Predicate

class VerificationRequest(ClosedModel):
    scope_id: Identifier
    missing_evidence: MissingEvidence

class Theme(ClosedModel):
    theme_id: ThemeID
    question_ids: RequiredIds
    statements: Annotated[list[Statement], Field(min_length=1, max_length=MAX_STATEMENTS)]
    verification_requests: Annotated[list[VerificationRequest], Field(max_length=8)]

class QuestionResult(ClosedModel):
    question_id: Identifier
    status: Literal['answered', 'partially_answered', 'data_limited']
    statement_ids: Annotated[list[Identifier], Field(min_length=1, max_length=MAX_STATEMENTS)]
    unresolved_fact_ids: Annotated[list[Identifier], Field(max_length=MAX_FACTS)]
    reason_code: Literal['none', 'source_data_limited']

class AnalysisSelection(ClosedModel):
    schema_version: Literal['research-analysis-selection.2.3']
    binding: Binding
    plan_hash: Fingerprint
    catalog_hash: Fingerprint
    themes: Annotated[list[Theme], Field(min_length=1, max_length=8)]
    question_results: Annotated[list[QuestionResult], Field(min_length=1, max_length=8)]

class CompiledFindings(ClosedModel):
    schema_version: Literal['research-findings-compiled.2.3']
    binding: Binding
    plan_hash: Fingerprint
    catalog_hash: Fingerprint
    selection: AnalysisSelection
    facts: Annotated[list[dict], Field(min_length=1, max_length=MAX_FACTS)]
    statements: Annotated[list[dict], Field(min_length=1, max_length=MAX_STATEMENTS)]
    themes: Annotated[list[dict], Field(min_length=1, max_length=8)]
    question_results: Annotated[list[dict], Field(min_length=1, max_length=8)]
    coverage: dict

Check = Literal['pass', 'fail', 'not_applicable']
ReviewReason = Literal['verified', 'unsupported_statement', 'wrong_scope', 'coverage_missing', 'selection_bias', 'rendering_mismatch', 'hypothesis_forbidden']
class ReviewDecision(ClosedModel):
    target_id: Identifier
    decision: Literal['accept', 'repair', 'stop']
    formula_period: Check
    comparability: Check
    evidence_support: Check
    limitations: Check
    no_hypothesis: Check
    coverage: Check
    rendering: Check
    reason_code: ReviewReason

class Review(ClosedModel):
    schema_version: Literal['research-review.2.3']
    binding: Binding
    findings_hash: Fingerprint
    status: Literal['pass', 'revise', 'stop']
    decisions: Annotated[list[ReviewDecision], Field(min_length=1, max_length=MAX_REVIEW_TARGETS)]

NODE_MODELS = {'planner': PlanSelection, 'analyst': AnalysisSelection, 'reviewer': Review}

def shared_schema():
    value = TypeAdapter(Union[PlanSelection, CompiledPlan, AnalysisSelection, CompiledFindings, Review]).json_schema()
    value['oneOf'] = value.pop('anyOf')
    return {'$schema':'https://json-schema.org/draft/2020-12/schema', '$id':'https://finrun.local/schemas/research-node-2.3.schema.json', **value}
