"""Strict selections, compiled plans and evidence-bound interpretations."""
from typing import Annotated, Literal, Union

from pydantic import Field, TypeAdapter

from ..models.research import (ClosedModel, Binding, Identifier, References, RequiredIds,
    Ids, ShortText, Text, Fingerprint, ResearchQuestion, ToolIntent, ToolName,
    StopCondition, Fact, VerificationQuestion, ReviewIssue, ReportSection)


class ToolChoice(ClosedModel):
    intent_id: Identifier
    question_ids: RequiredIds
    tool: ToolName
    reason: ShortText


class PlanSelection(ClosedModel):
    schema_version: Literal['research-plan-selection.2.2']
    binding: Binding
    questions: Annotated[list[ResearchQuestion], Field(min_length=1, max_length=8)]
    tool_choices: Annotated[list[ToolChoice], Field(max_length=4)]
    stop_conditions: Annotated[list[StopCondition], Field(min_length=1, max_length=4)]


class Budget(ClosedModel):
    planner: Annotated[int, Field(ge=1, le=1)] = 1
    analyst: Annotated[int, Field(ge=1, le=1)] = 1
    reviewer: Annotated[int, Field(ge=1, le=1)] = 1
    writer: Annotated[int, Field(ge=0, le=0)] = 0
    repair_reserve: Annotated[int, Field(ge=3, le=3)] = 3
    max_sends: Annotated[int, Field(ge=6, le=6)] = 6
    max_active_seconds: Annotated[int, Field(ge=600, le=600)] = 600


class CompiledPlan(ClosedModel):
    schema_version: Literal['research-plan-compiled.2.2']
    binding: Binding
    selection: PlanSelection
    questions: Annotated[list[ResearchQuestion], Field(min_length=1, max_length=8)]
    tool_intents: Annotated[list[ToolIntent], Field(max_length=32)]
    stop_conditions: Annotated[list[StopCondition], Field(min_length=1, max_length=4)]
    budget: Budget


class MetricBinding(ClosedModel):
    metric_ref: Annotated[str, Field(min_length=1, max_length=180)]
    formula_id: Annotated[str, Field(min_length=1, max_length=180)]
    semantic_hash: Fingerprint


class Interpretation(ClosedModel):
    interpretation_id: Identifier
    kind: Literal['accounting_relation', 'comparison', 'data_limitation']
    supports_claim_ids: RequiredIds
    metric_bindings: Annotated[list[MetricBinding], Field(min_length=1, max_length=12)]
    usage: Literal['definition', 'single_period', 'cross_period', 'data_limitation']
    # Formula prose is program-owned. Other prose remains subject to review.
    text: Text | None
    limitations: Annotated[list[ShortText], Field(min_length=1, max_length=8)]


class Findings(ClosedModel):
    schema_version: Literal['research-findings.2.2']
    binding: Binding
    plan_hash: Fingerprint
    facts: Annotated[list[Fact], Field(min_length=1, max_length=12)]
    interpretations: Annotated[list[Interpretation], Field(max_length=8)]
    verification_questions: Annotated[list[VerificationQuestion], Field(max_length=8)]


class InterpretationCheck(ClosedModel):
    interpretation_id: Identifier
    metric_bindings: Annotated[list[MetricBinding], Field(min_length=1, max_length=12)]
    formula_period: Literal['pass', 'fail']
    comparability: Literal['pass', 'fail', 'not_applicable']
    evidence_support: Literal['pass', 'fail']
    limitations: Literal['pass', 'fail']
    no_hypothesis: Literal['pass', 'fail']
    rationale: ShortText


class Review(ClosedModel):
    schema_version: Literal['research-review.2.2']
    binding: Binding
    findings_hash: Fingerprint
    status: Literal['pass', 'revise', 'stop']
    issues: Annotated[list[ReviewIssue], Field(max_length=16)]
    accepted_claim_ids: Ids
    accepted_interpretation_ids: Annotated[list[Identifier], Field(max_length=8)]
    accepted_question_ids: Annotated[list[Identifier], Field(max_length=8)]
    interpretation_checks: Annotated[list[InterpretationCheck], Field(max_length=8)]


class Layout(ClosedModel):
    schema_version: Literal['research-report-layout.2.2']
    binding: Binding
    findings_hash: Fingerprint
    review_hash: Fingerprint
    sections: Annotated[list[ReportSection], Field(min_length=1, max_length=6)]
    status: Literal['draft_candidate']


NODE_MODELS = {'planner': PlanSelection, 'analyst': Findings, 'reviewer': Review}


def shared_schema():
    schema = TypeAdapter(Union[PlanSelection, CompiledPlan, Findings, Review, Layout]).json_schema()
    schema['oneOf'] = schema.pop('anyOf')
    return {'$schema': 'https://json-schema.org/draft/2020-12/schema',
            '$id': 'https://finrun.local/schemas/research-node-2.2.schema.json', **schema}
