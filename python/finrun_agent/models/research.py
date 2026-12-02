"""Strict research-node shapes. Contextual checks live in research_validation.

Version 2 is used only by the independently pinned, default-off research graph.
"""
from __future__ import annotations

from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, TypeAdapter

Identifier = Annotated[str, StringConstraints(min_length=1, max_length=80, pattern=r'^[A-Za-z][A-Za-z0-9_-]*$')]
Reference = Annotated[str, StringConstraints(min_length=1, max_length=180)]
References = Annotated[list[Reference], Field(min_length=1, max_length=12)]
Ids = Annotated[list[Identifier], Field(max_length=12)]
RequiredIds = Annotated[list[Identifier], Field(min_length=1, max_length=12)]
Text = Annotated[str, StringConstraints(min_length=1, max_length=800)]
ShortText = Annotated[str, StringConstraints(min_length=1, max_length=400)]
PeriodId = Annotated[str, StringConstraints(pattern=r'^\d{4}-\d{2}-\d{2}$', max_length=10)]
Fingerprint = Annotated[str, StringConstraints(pattern=r'^[a-f0-9]{64}$')]
Topic = Literal['profitability_growth', 'cashflow_quality', 'debt_liquidity', 'period_comparability', 'data_coverage']
ToolName = Literal['financial_context', 'compare_period_metrics', 'analyze_cashflow_quality', 'analyze_debt_liquidity']
StopCondition = Literal['required_evidence_collected', 'evidence_unavailable', 'no_comparable_periods', 'remaining_budget_insufficient']
NodeName = Literal['planner', 'analyst', 'reviewer', 'writer']


class ClosedModel(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True, frozen=True)


class Binding(ClosedModel):
    snapshot_id: Annotated[str, StringConstraints(min_length=1, max_length=128, pattern=r'^[A-Za-z0-9][A-Za-z0-9_.:-]*$')]
    input_hash: Fingerprint


class BudgetAllocation(ClosedModel):
    planner: Annotated[int, Field(ge=1, le=1)]
    analyst: Annotated[int, Field(ge=1, le=1)]
    reviewer: Annotated[int, Field(ge=1, le=1)]
    writer: Annotated[int, Field(ge=1, le=1)]
    repair_reserve: Annotated[int, Field(ge=2, le=2)]
    max_sends: Annotated[int, Field(ge=6, le=6)]
    max_active_seconds: Annotated[int, Field(ge=600, le=600)]


class ResearchQuestion(ClosedModel):
    question_id: Identifier
    topic: Topic
    text: ShortText
    required_metric_refs: References


class ToolIntent(ClosedModel):
    intent_id: Identifier
    question_ids: RequiredIds
    tool: ToolName
    period_ids: Annotated[list[PeriodId], Field(min_length=1, max_length=12)]
    metric_refs: References
    reason: ShortText


class ResearchPlan(ClosedModel):
    schema_version: Literal['research-plan.2.0']
    binding: Binding
    questions: Annotated[list[ResearchQuestion], Field(min_length=1, max_length=8)]
    tool_intents: Annotated[list[ToolIntent], Field(max_length=4)]
    stop_conditions: Annotated[list[StopCondition], Field(min_length=1, max_length=4)]
    budget: BudgetAllocation


class Fact(ClosedModel):
    claim_id: Identifier
    metric_refs: References
    evidence_refs: References


class Interpretation(ClosedModel):
    interpretation_id: Identifier
    kind: Literal['accounting_relation', 'comparison', 'data_limitation']
    supports_claim_ids: RequiredIds
    text: Text
    limitations: Annotated[list[ShortText], Field(min_length=1, max_length=8)]


class VerificationQuestion(ClosedModel):
    question_id: Identifier
    related_metric_refs: References
    text: ShortText
    missing_evidence: Annotated[list[Literal['missing_financial_field', 'unverified_definition', 'unverified_fiscal_period', 'noncomparable_currency_scope', 'operating_context_not_in_current_data']], Field(min_length=1, max_length=5)]


class ResearchFindings(ClosedModel):
    schema_version: Literal['research-findings.2.0']
    binding: Binding
    plan_hash: Fingerprint
    facts: Annotated[list[Fact], Field(min_length=1, max_length=12)]
    interpretations: Annotated[list[Interpretation], Field(max_length=8)]
    verification_questions: Annotated[list[VerificationQuestion], Field(max_length=8)]


class ReviewIssue(ClosedModel):
    issue_id: Identifier
    target_id: Identifier
    code: Literal['unsupported_interpretation', 'unknown_reference', 'wrong_period', 'wrong_currency', 'hypothesis_forbidden', 'duplicate_finding', 'missing_limitation', 'insufficient_coverage']
    action: Literal['remove', 'repair']
    detail: ShortText


class ResearchReview(ClosedModel):
    schema_version: Literal['research-review.2.0']
    binding: Binding
    findings_hash: Fingerprint
    status: Literal['pass', 'revise', 'stop']
    issues: Annotated[list[ReviewIssue], Field(max_length=16)]
    accepted_claim_ids: Ids
    accepted_interpretation_ids: Annotated[list[Identifier], Field(max_length=8)]
    accepted_question_ids: Annotated[list[Identifier], Field(max_length=8)]


class ReportSection(ClosedModel):
    section_id: Literal['summary', 'coverage', 'profitability_growth', 'cashflow_quality', 'debt_liquidity', 'limitations']
    claim_ids: Ids
    interpretation_ids: Annotated[list[Identifier], Field(max_length=8)]
    verification_question_ids: Annotated[list[Identifier], Field(max_length=8)]


class ReportLayout(ClosedModel):
    schema_version: Literal['research-report-layout.2.0']
    binding: Binding
    findings_hash: Fingerprint
    review_hash: Fingerprint
    sections: Annotated[list[ReportSection], Field(min_length=1, max_length=6)]
    status: Literal['draft_candidate']


NODE_MODELS = {'planner': ResearchPlan, 'analyst': ResearchFindings, 'reviewer': ResearchReview, 'writer': ReportLayout}


def shared_schema() -> dict:
    schema = TypeAdapter(Union[ResearchPlan, ResearchFindings, ResearchReview, ReportLayout]).json_schema()
    schema['oneOf'] = schema.pop('anyOf')
    return {'$schema': 'https://json-schema.org/draft/2020-12/schema',
            '$id': 'https://finrun.local/schemas/research-node.schema.json',
            'title': 'Research nodes v2; A1a local validation, not a publication protocol', **schema}
