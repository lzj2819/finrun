"""Closed model choices; compiled documents are rebuilt, never model-authored."""
from typing import Annotated, Literal, Union
from pydantic import Field, TypeAdapter, StringConstraints, model_validator
from ..models.research import ClosedModel, Binding, Identifier, References, RequiredIds, Fingerprint, ToolIntent, ToolName, StopCondition, Topic
from ..research_v22.contracts import Budget
from .capacity import MAX_FACTS,MAX_STATEMENTS,MAX_REVIEW_TARGETS,MAX_THEMES

Goal = Literal['value_state', 'sign_summary', 'cross_period_order', 'data_availability', 'accounting_definition', 'growth_direction_pair', 'cashflow_profit_relation']
FinancialMetricRef = Annotated[str, StringConstraints(min_length=1, max_length=180, pattern=r'^\d{4}-\d{2}-\d{2}:[a-z][a-z0-9_]*$')]
MetricReferences = Annotated[list[FinancialMetricRef], Field(min_length=1, max_length=12, json_schema_extra={'uniqueItems': True}, description='Copy complete YYYY-MM-DD:metric_id keys verbatim from current metric_catalog. Bare metric names are invalid.')]
Predicate = Literal['value_available', 'value_positive', 'value_negative', 'value_zero', 'formula_definition', 'period_higher', 'period_lower', 'period_equal', 'missing_dependency', 'comparison_unavailable']
ThemeID = Literal['summary', 'profitability_growth', 'cashflow_quality', 'debt_liquidity', 'period_comparability', 'data_coverage', 'definitions', 'limitations']
MissingEvidence = Literal['missing_financial_field', 'unverified_definition', 'unverified_fiscal_period', 'noncomparable_currency_scope', 'operating_context_not_in_current_data']

Slot = Literal['latest_scale', 'latest_change', 'liquidity', 'availability', 'cashflow_gap', 'history', 'growth_direction', 'cashflow_relation']

class Question(ClosedModel):
    slot_id: Slot
    question_id: Identifier
    topic: Topic
    goal_code: Goal
    required_metric_refs: MetricReferences

class ToolChoice(ClosedModel):
    intent_id: Identifier
    question_ids: RequiredIds
    tool: ToolName

class PlanSelection(ClosedModel):
    schema_version: Literal['research-plan-selection.2.8']
    binding: Binding
    questions: Annotated[list[Question], Field(min_length=1, max_length=8)]
    tool_choices: Annotated[list[ToolChoice], Field(max_length=4)]
    stop_conditions: Annotated[list[StopCondition], Field(min_length=1, max_length=4)]

class CompiledPlan(ClosedModel):
    schema_version: Literal['research-plan-compiled.2.8']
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
    slot_id: Slot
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
    schema_version: Literal['research-plan-repair-context.2.8']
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
    schema_version: Literal['research-analysis-selection.2.8']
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
    schema_version: Literal['research-analysis-repair-context.2.8']
    structure_valid: Literal[True]
    binding: Binding
    plan_hash: Fingerprint
    catalog_hash: Fingerprint
    draft_hash: Fingerprint
    themes: Annotated[list[DraftThemeView], Field(min_length=1, max_length=8)]
    source_model_ref: Fingerprint | None = None

class CompiledFindings(ClosedModel):
    schema_version: Literal['research-findings-compiled.2.8']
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
ReviewCheck = Literal['formula_period', 'comparability', 'evidence_support', 'limitations', 'no_hypothesis', 'coverage', 'rendering']
ObjectionKind = Literal['unsupported_statement', 'wrong_scope', 'coverage_missing', 'selection_bias', 'rendering_mismatch', 'hypothesis_forbidden']

class ReviewObjection(ClosedModel):
    kind: ObjectionKind
    check: ReviewCheck
    fact_ids: Annotated[list[Identifier], Field(min_length=1, max_length=12)]
    statement_ids: Annotated[list[Identifier], Field(max_length=192)]
    action: Literal['add_option', 'stop']
    option_id: Identifier | None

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
    objections: Annotated[list[ReviewObjection], Field(max_length=8)]

class ReviewSelection(ClosedModel):
    """Only judgement belongs to the model; all identity is program-owned."""
    decisions: Annotated[list[ReviewDecision], Field(min_length=1, max_length=MAX_REVIEW_TARGETS)]

class ReviewSource(ClosedModel):
    operation_id: Identifier
    attempt_id: Identifier
    model_step: Identifier
    model_ref: Fingerprint
    input_hash: Fingerprint
    context_ref: Fingerprint
    selection_hash: Fingerprint
    node_refs: dict[str, Fingerprint]
    tool_refs: dict[str, Fingerprint]

class Review(ClosedModel):
    schema_version: Literal['research-review.2.8']
    binding: Binding
    findings_hash: Fingerprint
    review_contract_hash: Fingerprint
    status: Literal['pass', 'revise', 'stop']
    decisions: Annotated[list[ReviewDecision], Field(min_length=1, max_length=MAX_REVIEW_TARGETS)]
    source: ReviewSource

class DraftReviewObjection(ClosedModel):
    kind: ObjectionKind
    check: ReviewCheck
    fact_indices: Annotated[list[Annotated[int, Field(ge=0, le=95)]], Field(max_length=12)]
    statement_indices: Annotated[list[Annotated[int, Field(ge=0, le=191)]], Field(max_length=192)]
    unresolved_fact_links: Annotated[int, Field(ge=0, le=12)]
    unresolved_statement_links: Annotated[int, Field(ge=0, le=192)]
    action: Literal['add_option', 'stop']
    option_id: Identifier | None

CheckCodes = Annotated[list[Literal[0, 1, 2]], Field(min_length=7, max_length=7,
    description='In review_contract.check_order: 0=pass, 1=fail, 2=not_applicable.')]
DraftReviewRow = Annotated[tuple[Annotated[int, Field(ge=0, le=199)] | None,
                       Literal['accept', 'repair', 'stop'], CheckCodes, ReviewReason,
                       Annotated[list[DraftReviewObjection], Field(max_length=8)]], Field(strict=False)]

class ReviewerRepairContext(ClosedModel):
    schema_version: Literal['research-review-repair-context.2.8']
    structure_valid: Literal[True]
    binding: Binding
    findings_hash: Fingerprint
    review_contract_hash: Fingerprint
    draft_hash: Fingerprint
    rows: Annotated[list[DraftReviewRow], Field(min_length=1, max_length=MAX_REVIEW_TARGETS,
        description='Original decision order; row=[target_index or null, decision, check_codes, reason_code, objections]. Indices refer to review_contract target_order/fact_order/statement_order. Unknown IDs are omitted and counted.')]
    source_model_ref: Fingerprint | None = None

NODE_MODELS = {'planner': PlanSelection, 'analyst': AnalysisSelection, 'reviewer': ReviewSelection}


class InterpretationChoice(ClosedModel):
    """Era 3.2 model grammar: select a program-owned relation, never prose."""
    relation_id: Identifier
    hypothesis: Annotated[str | None, StringConstraints(max_length=300)]


class InterpretationItem(InterpretationChoice):
    """Compiled interpretation; statement binding and observation are program-owned."""
    statement_ids: Annotated[list[Identifier], Field(min_length=2, max_length=12)]
    observation: Annotated[str, StringConstraints(min_length=8, max_length=300)]
    item_id: str | None = None


class InterpretationSelection(ClosedModel):
    schema_version: Literal['research-interpret-selection.2']
    items: Annotated[list[InterpretationChoice], Field(min_length=1, max_length=6)]


class LegacyInterpretationItem(ClosedModel):
    """Read-only 3.1 grammar retained for immutable historical reports."""
    statement_ids: Annotated[list[Identifier], Field(min_length=2, max_length=12)]
    observation: Annotated[str, StringConstraints(min_length=8, max_length=300)]
    hypothesis: Annotated[str | None, StringConstraints(max_length=300)]
    item_id: str | None = None


class LegacyInterpretationSelection(ClosedModel):
    schema_version: Literal['research-interpret-selection.1']
    items: Annotated[list[LegacyInterpretationItem], Field(min_length=1, max_length=6)]


class InterpretationSource(ClosedModel):
    operation_id: Identifier
    attempt_id: Identifier
    model_step: Identifier
    model_ref: Fingerprint
    input_hash: Fingerprint
    context_ref: Fingerprint
    selection_hash: Fingerprint
    node_refs: dict[str, Fingerprint]
    tool_refs: dict[str, Fingerprint]


class Interpretation(ClosedModel):
    schema_version: Literal['research-interpret.2']
    binding: Binding
    findings_hash: Fingerprint
    items: Annotated[list[InterpretationItem], Field(min_length=1, max_length=6)]
    source: InterpretationSource


class LegacyInterpretation(ClosedModel):
    schema_version: Literal['research-interpret.1']
    binding: Binding
    findings_hash: Fingerprint
    items: Annotated[list[LegacyInterpretationItem], Field(min_length=1, max_length=6)]
    source: InterpretationSource


# Era 3.2: the interpreter selects relation IDs; free-form numeric prose is
# inexpressible. Legacy .1 models above are never registered as a node grammar.
NODE_MODELS['interpreter'] = InterpretationSelection


class FairnessVerdict(ClosedModel):
    """One question target, one closed judgment (附J 方向 1 / era 3.0).

    The model no longer declares mechanical checks — the compiler guarantees
    them and synthesizes the compiled review. The only remaining judgment is
    fairness: is the selected legal subset the least misleading one?
    """
    question_id: Identifier
    verdict: Literal['accept', 'add_option']
    add_option_id: Identifier | None


class FairnessSelection(ClosedModel):
    """Only fairness belongs to the model; all identity and checks stay program-owned."""
    schema_version: Literal['research-review-fairness.1']
    verdicts: Annotated[list[FairnessVerdict], Field(min_length=1, max_length=MAX_REVIEW_TARGETS)]

    @model_validator(mode='after')
    def _verdict_shape(self):
        for verdict in self.verdicts:
            if verdict.verdict == 'accept' and verdict.add_option_id is not None:
                raise ValueError('accept verdicts carry no option')
            if verdict.verdict == 'add_option' and verdict.add_option_id is None:
                raise ValueError('add_option verdicts must name an option')
        return self


def shared_schema():
    value = TypeAdapter(Union[PlanSelection, CompiledPlan, AnalysisSelection, CompiledFindings, ReviewSelection, Review]).json_schema()
    value['oneOf'] = value.pop('anyOf')
    return {'$schema':'https://json-schema.org/draft/2020-12/schema', '$id':'https://finrun.local/schemas/research-node-2.8.schema.json', **value}
