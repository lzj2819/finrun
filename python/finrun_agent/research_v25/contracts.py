"""Closed model choices; compiled documents are rebuilt, never model-authored."""
from typing import Annotated, Literal, Union
from pydantic import Field, TypeAdapter, StringConstraints
from ..models.research import ClosedModel, Binding, Identifier, References, RequiredIds, Fingerprint, ToolIntent, ToolName, StopCondition, Topic
from ..research_v22.contracts import Budget
from .capacity import MAX_FACTS,MAX_STATEMENTS,MAX_REVIEW_TARGETS,MAX_THEMES

Goal = Literal['value_state', 'sign_summary', 'cross_period_order', 'data_availability', 'accounting_definition']
FinancialMetricRef = Annotated[str, StringConstraints(min_length=1, max_length=180, pattern=r'^\d{4}-\d{2}-\d{2}:[a-z][a-z0-9_]*$')]
MetricReferences = Annotated[list[FinancialMetricRef], Field(min_length=1, max_length=12, json_schema_extra={'uniqueItems': True}, description='Copy complete YYYY-MM-DD:metric_id keys verbatim from current metric_catalog. Bare metric names are invalid.')]
Predicate = Literal['value_available', 'value_positive', 'value_negative', 'value_zero', 'formula_definition', 'period_higher', 'period_lower', 'period_equal', 'missing_dependency', 'comparison_unavailable']
ThemeID = Literal['summary', 'profitability_growth', 'cashflow_quality', 'debt_liquidity', 'period_comparability', 'data_coverage', 'definitions', 'limitations']
MissingEvidence = Literal['missing_financial_field', 'unverified_definition', 'unverified_fiscal_period', 'noncomparable_currency_scope', 'operating_context_not_in_current_data']

class Question(ClosedModel):
    question_id: Identifier
    topic: Topic
    goal_code: Goal
    required_metric_refs: MetricReferences

class ToolChoice(ClosedModel):
    intent_id: Identifier
    question_ids: RequiredIds
    tool: ToolName

class PlanSelection(ClosedModel):
    schema_version: Literal['research-plan-selection.2.5']
    binding: Binding
    questions: Annotated[list[Question], Field(min_length=1, max_length=8)]
    tool_choices: Annotated[list[ToolChoice], Field(max_length=4)]
    stop_conditions: Annotated[list[StopCondition], Field(min_length=1, max_length=4)]

class CompiledPlan(ClosedModel):
    schema_version: Literal['research-plan-compiled.2.5']
    binding: Binding
    selection: PlanSelection
    questions: Annotated[list[Question], Field(min_length=1, max_length=8)]
    tool_intents: Annotated[list[ToolIntent], Field(max_length=32)]
    stop_conditions: Annotated[list[StopCondition], Field(min_length=1, max_length=4)]
    budget: Budget

# Diagnostic parsing only; a Draft is never admitted or published.
class QuestionDraft(Question):
    required_metric_refs: References

class PlanDraft(PlanSelection):
    questions: Annotated[list[QuestionDraft], Field(min_length=1, max_length=8)]

class InvalidDraftReference(ClosedModel):
    invalid_reference: Literal[True]
    known_metric_id: Annotated[str, Field(min_length=1,max_length=180)] | None = None

class DraftQuestionView(ClosedModel):
    question_index: Annotated[int, Field(ge=0,le=7)]
    topic: Topic
    goal_code: Goal
    required_metric_refs: Annotated[list[Union[FinancialMetricRef,InvalidDraftReference]],Field(min_length=1,max_length=12)]

class DraftToolView(ClosedModel):
    choice_index: Annotated[int, Field(ge=0,le=3)]
    tool: ToolName
    question_indices: Annotated[list[Annotated[int,Field(ge=0,le=7)]],Field(max_length=12)]
    unresolved_question_links: Annotated[int,Field(ge=0,le=12)] = 0

class PlannerRepairContext(ClosedModel):
    schema_version: Literal['research-plan-repair-context.2.5']
    structure_valid: Literal[True]
    binding: Binding
    draft_hash: Fingerprint
    questions: Annotated[list[DraftQuestionView],Field(min_length=1,max_length=8)]
    tool_choices: Annotated[list[DraftToolView],Field(max_length=4)]
    stop_conditions: Annotated[list[StopCondition],Field(min_length=1,max_length=4)]
    source_model_ref: Fingerprint | None = None

class Statement(ClosedModel):
    statement_id: Identifier
    option_id: Identifier

class VerificationRequest(ClosedModel):
    question_id: Identifier
    scope_id: Identifier
    missing_evidence: MissingEvidence

class Theme(ClosedModel):
    theme_id: ThemeID
    statements: Annotated[list[Statement], Field(min_length=1, max_length=MAX_STATEMENTS)]
    verification_requests: Annotated[list[VerificationRequest], Field(max_length=8)]

class AnalysisSelection(ClosedModel):
    schema_version: Literal['research-analysis-selection.2.5']
    binding: Binding
    plan_hash: Fingerprint
    catalog_hash: Fingerprint
    themes: Annotated[list[Theme], Field(min_length=1, max_length=8)]

class DraftStatementView(ClosedModel):
    statement_index: Annotated[int, Field(ge=0, le=MAX_STATEMENTS-1)]
    option_id: Identifier | None

class DraftVerificationView(ClosedModel):
    verification_index: Annotated[int, Field(ge=0, le=7)]
    question_index: Annotated[int, Field(ge=0, le=7)] | None
    scope_id: Identifier | None
    missing_evidence: MissingEvidence

class DraftThemeView(ClosedModel):
    theme_index: Annotated[int, Field(ge=0, le=7)]
    theme_id: ThemeID
    statements: Annotated[list[DraftStatementView], Field(min_length=1, max_length=MAX_STATEMENTS)]
    verification_requests: Annotated[list[DraftVerificationView], Field(max_length=8)]

class AnalystRepairContext(ClosedModel):
    schema_version: Literal['research-analysis-repair-context.2.5']
    structure_valid: Literal[True]
    binding: Binding
    plan_hash: Fingerprint
    catalog_hash: Fingerprint
    draft_hash: Fingerprint
    themes: Annotated[list[DraftThemeView], Field(min_length=1, max_length=8)]
    source_model_ref: Fingerprint | None = None

class CompiledFindings(ClosedModel):
    schema_version: Literal['research-findings-compiled.2.5']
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
    schema_version: Literal['research-review.2.5']
    binding: Binding
    findings_hash: Fingerprint
    status: Literal['pass', 'revise', 'stop']
    decisions: Annotated[list[ReviewDecision], Field(min_length=1, max_length=MAX_REVIEW_TARGETS)]

NODE_MODELS = {'planner': PlanSelection, 'analyst': AnalysisSelection, 'reviewer': Review}

def shared_schema():
    value = TypeAdapter(Union[PlanSelection, CompiledPlan, AnalysisSelection, CompiledFindings, Review]).json_schema()
    value['oneOf'] = value.pop('anyOf')
    return {'$schema':'https://json-schema.org/draft/2020-12/schema', '$id':'https://finrun.local/schemas/research-node-2.5.schema.json', **value}
