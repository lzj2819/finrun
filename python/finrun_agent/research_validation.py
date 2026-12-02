"""Pure contextual validation; never grants permits or publishes reports.

References and review dispositions are deterministic checks. Supported prose,
causality, and absence of implicit hypotheses require semantic review; valid
links alone cannot establish them.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import hashlib
import re
from types import MappingProxyType
from typing import Mapping

from pydantic import BaseModel, ValidationError

from .model import AgentError, canonical, strict_object, MAX_MODEL_JSON_BYTES
from .models.research import Binding, NODE_MODELS, ResearchPlan, ResearchFindings, ResearchReview, ReportLayout

MAX_RESEARCH_SUBJECTS = 312  # Twelve periods, twenty basic + six existing supplemental metrics.
MAX_DERIVED_DECIMAL_CHARS = 224  # Existing 220-digit calculation context plus sign/decimal punctuation.


class ResearchContractError(AgentError):
    def __init__(self, code: str):
        super().__init__(code)


def reject(code: str):
    raise ResearchContractError(code)


@dataclass(frozen=True, repr=False)
class Subject:
    metric_ref: str
    period_end: str
    value_decimal: str | None
    unit: str
    currency: str | None
    state: str
    reason: str | None
    evidence_refs: tuple[str, ...]


@dataclass(frozen=True, repr=False)
class ResearchContext:
    """Construct only from program-owned evidence for the actual frozen run.

    Comparing a binding is not source verification or owner authorization.
    Go must establish those before supplying this context to the future graph.
    """
    binding: Binding
    subjects: Mapping[str, Subject]

    @classmethod
    def from_evidence(cls, evidence: dict, *, snapshot_id: str, input_hash: str):
        try:
            binding = Binding.model_validate({'snapshot_id': snapshot_id, 'input_hash': input_hash})
            if evidence['snapshot_id'] != snapshot_id or evidence['input_hash'] != input_hash:
                reject('RESEARCH_CONTEXT_BINDING')
            subjects = {}
            if not isinstance(evidence['subjects'], dict) or not 1 <= len(evidence['subjects']) <= MAX_RESEARCH_SUBJECTS:
                reject('RESEARCH_CONTEXT_SUBJECTS')
            for key, value in evidence['subjects'].items():
                if (not isinstance(key, str) or not 1 <= len(key) <= 180
                        or value['subject_id'] != key or date.fromisoformat(value['period_end']).isoformat() != value['period_end']):
                    reject('RESEARCH_CONTEXT_SUBJECTS')
                val = value['value_decimal']
                if val is not None and (not isinstance(val, str) or len(val) > MAX_DERIVED_DECIMAL_CHARS or not re.fullmatch(r'-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?', val)):
                    reject('RESEARCH_CONTEXT_SUBJECTS')
                if value['state'] not in ('available', 'unknown') or (val is None) != (value['state'] == 'unknown'):
                    reject('RESEARCH_CONTEXT_SUBJECTS')
                refs = value['evidence_ids']
                if (not isinstance(refs, list) or not 1 <= len(refs) <= 12 or len(set(refs)) != len(refs)
                        or any(not isinstance(item, str) or not 1 <= len(item) <= 180 for item in refs)):
                    reject('RESEARCH_CONTEXT_SUBJECTS')
                if (not isinstance(value['unit'], str) or not 1 <= len(value['unit']) <= 80
                        or value['currency'] is not None and (not isinstance(value['currency'], str) or len(value['currency']) > 16)
                        or value['reason'] is not None and (not isinstance(value['reason'], str) or len(value['reason']) > 400)):
                    reject('RESEARCH_CONTEXT_SUBJECTS')
                subjects[key] = Subject(key, value['period_end'], val, value['unit'], value['currency'], value['state'], value['reason'], tuple(refs))
            return cls(binding, MappingProxyType(subjects))
        except ResearchContractError:
            raise
        except (KeyError, TypeError, ValueError, ValidationError):
            reject('RESEARCH_CONTEXT_INVALID')


def parse_node(node: str, value, *, max_bytes: int = MAX_MODEL_JSON_BYTES):
    if node not in NODE_MODELS:
        reject('RESEARCH_NODE_UNKNOWN')
    try:
        if isinstance(value, BaseModel):
            value = value.model_dump(mode='json')
        elif isinstance(value, str):
            value = strict_object(value, max_bytes=max_bytes)
        if len(canonical(value)) > max_bytes:
            reject('RESEARCH_OUTPUT_LIMIT')
        return NODE_MODELS[node].model_validate(value)
    except ResearchContractError:
        raise
    except (ValidationError, AgentError, TypeError, ValueError, RecursionError):
        reject('RESEARCH_NODE_SCHEMA')


def check_binding(value, context):
    if value.binding != context.binding:
        reject('RESEARCH_BINDING_MISMATCH')


def document_hash(value) -> str:
    if isinstance(value, BaseModel):
        value = value.model_dump(mode='json')
    return hashlib.sha256(canonical(value)).hexdigest()


def check_prose(text: str):
    # Literal amounts/dates/percentages must be rendered from metric references.
    # This deliberately does not claim to detect semantic/worded numeric claims.
    if not text.strip() or any(character.isdecimal() for character in text):
        reject('RESEARCH_PROSE_LITERAL_NUMBER')


def unique(values, code='RESEARCH_DUPLICATE_ID'):
    if len(values) != len(set(values)):
        reject(code)


def known_metrics(refs, context):
    unique(refs, 'RESEARCH_DUPLICATE_REFERENCE')
    if not set(refs) <= context.subjects.keys():
        reject('RESEARCH_METRIC_UNKNOWN')


def validate_plan(value, context: ResearchContext) -> ResearchPlan:
    plan = parse_node('planner', value)
    check_binding(plan, context)
    questions = {q.question_id: q for q in plan.questions}
    unique([q.question_id for q in plan.questions] + [i.intent_id for i in plan.tool_intents])
    unique(plan.stop_conditions)
    if 'remaining_budget_insufficient' not in plan.stop_conditions:
        reject('RESEARCH_STOP_CONDITION')
    for question in plan.questions:
        known_metrics(question.required_metric_refs, context)
        check_prose(question.text)
    seen = set()
    for intent in plan.tool_intents:
        check_prose(intent.reason)
        unique(intent.question_ids)
        unique(intent.period_ids)
        known_metrics(intent.metric_refs, context)
        if not set(intent.question_ids) <= questions.keys():
            reject('RESEARCH_QUESTION_UNKNOWN')
        required = {ref for key in intent.question_ids for ref in questions[key].required_metric_refs}
        if not set(intent.metric_refs) <= required:
            reject('RESEARCH_TOOL_UNPLANNED_METRIC')
        if set(intent.period_ids) != {context.subjects[ref].period_end for ref in intent.metric_refs}:
            reject('RESEARCH_TOOL_PERIOD_MISMATCH')
        expected_topic = {'analyze_cashflow_quality': 'cashflow_quality', 'analyze_debt_liquidity': 'debt_liquidity'}.get(intent.tool)
        if expected_topic and any(questions[key].topic != expected_topic for key in intent.question_ids):
            reject('RESEARCH_TOOL_TOPIC_MISMATCH')
        signature = (intent.tool, tuple(sorted(intent.period_ids)), tuple(sorted(intent.metric_refs)))
        if signature in seen:
            reject('RESEARCH_DUPLICATE_TOOL_INTENT')
        seen.add(signature)
    return plan


def finding_ids(findings):
    return ({f.claim_id for f in findings.facts}, {i.interpretation_id for i in findings.interpretations},
            {q.question_id for q in findings.verification_questions})


def validate_findings(value, context: ResearchContext, plan, *, max_bytes: int = MAX_MODEL_JSON_BYTES) -> ResearchFindings:
    plan = validate_plan(plan, context)
    findings = parse_node('analyst', value, max_bytes=max_bytes)
    check_binding(findings, context)
    if findings.plan_hash != document_hash(plan):
        reject('RESEARCH_PLAN_HASH_MISMATCH')
    identifiers = [f.claim_id for f in findings.facts] + [i.interpretation_id for i in findings.interpretations] + [q.question_id for q in findings.verification_questions]
    unique(identifiers)
    if 'findings' in identifiers:
        reject('RESEARCH_RESERVED_ID')
    required = {ref for q in plan.questions for ref in q.required_metric_refs}
    facts = {f.claim_id: f for f in findings.facts}
    signatures = set()
    for fact in findings.facts:
        known_metrics(fact.metric_refs, context)
        unique(fact.evidence_refs, 'RESEARCH_DUPLICATE_REFERENCE')
        if not set(fact.metric_refs) <= required:
            reject('RESEARCH_FACT_UNPLANNED')
        if set(fact.evidence_refs) != {ref for key in fact.metric_refs for ref in context.subjects[key].evidence_refs}:
            reject('RESEARCH_EVIDENCE_MISMATCH')
        signature = tuple(sorted(fact.metric_refs))
        if signature in signatures:
            reject('RESEARCH_DUPLICATE_FACT')
        signatures.add(signature)
    for interpretation in findings.interpretations:
        check_prose(interpretation.text)
        for limitation in interpretation.limitations:
            check_prose(limitation)
        unique(interpretation.supports_claim_ids)
        if not set(interpretation.supports_claim_ids) <= facts.keys():
            reject('RESEARCH_SUPPORT_UNKNOWN')
        refs = {ref for key in interpretation.supports_claim_ids for ref in facts[key].metric_refs}
        if interpretation.kind != 'data_limitation' and any(context.subjects[ref].state == 'unknown' for ref in refs):
            reject('RESEARCH_INTERPRETATION_UNKNOWN_DATA')
    for question in findings.verification_questions:
        check_prose(question.text)
        known_metrics(question.related_metric_refs, context)
        unique(question.missing_evidence)
        if not set(question.related_metric_refs) <= required:
            reject('RESEARCH_QUESTION_UNPLANNED')
    return findings


def validate_review(value, context: ResearchContext, plan, findings, *, max_bytes: int = MAX_MODEL_JSON_BYTES) -> ResearchReview:
    findings = validate_findings(findings, context, plan, max_bytes=max_bytes)
    review = parse_node('reviewer', value, max_bytes=max_bytes)
    check_binding(review, context)
    if review.findings_hash != document_hash(findings):
        reject('RESEARCH_FINDINGS_HASH_MISMATCH')
    groups = finding_ids(findings)
    accepted = (review.accepted_claim_ids, review.accepted_interpretation_ids, review.accepted_question_ids)
    for ids, known in zip(accepted, groups):
        unique(ids)
        if not set(ids) <= known:
            reject('RESEARCH_REVIEW_UNKNOWN_TARGET')
    unique([issue.issue_id for issue in review.issues])
    targets = {issue.target_id for issue in review.issues}
    all_ids = set.union(*groups)
    all_accepted = set().union(*accepted)
    if not targets <= all_ids | {'findings'}:
        reject('RESEARCH_REVIEW_UNKNOWN_TARGET')
    if targets & all_accepted:
        reject('RESEARCH_REVIEW_CONTRADICTORY')
    if not all_ids <= all_accepted | targets:
        reject('RESEARCH_REVIEW_INCOMPLETE')
    for interpretation in findings.interpretations:
        if interpretation.interpretation_id in review.accepted_interpretation_ids and not set(interpretation.supports_claim_ids) <= set(review.accepted_claim_ids):
            reject('RESEARCH_REVIEW_UNACCEPTED_SUPPORT')
    if review.status == 'pass':
        if review.issues or not review.accepted_claim_ids or all_accepted != all_ids:
            reject('RESEARCH_REVIEW_NOT_PASSABLE')
    elif not review.issues:
        reject('RESEARCH_REVIEW_ISSUES_REQUIRED')
    return review


def validate_layout(value, context: ResearchContext, plan, findings, review) -> ReportLayout:
    review = validate_review(review, context, plan, findings)
    layout = parse_node('writer', value)
    check_binding(layout, context)
    if layout.findings_hash != review.findings_hash or layout.review_hash != document_hash(review):
        reject('RESEARCH_REVIEW_HASH_MISMATCH')
    if review.status != 'pass':
        reject('RESEARCH_REVIEW_NOT_PASSED')
    unique([section.section_id for section in layout.sections])
    required = (set(review.accepted_claim_ids), set(review.accepted_interpretation_ids), set(review.accepted_question_ids))
    used = (set(), set(), set())
    for section in layout.sections:
        refs = (section.claim_ids, section.interpretation_ids, section.verification_question_ids)
        if not any(refs):
            reject('RESEARCH_EMPTY_SECTION')
        for ids, allowed, aggregate in zip(refs, required, used):
            unique(ids)
            if not set(ids) <= allowed:
                reject('RESEARCH_LAYOUT_UNAPPROVED_REFERENCE')
            aggregate.update(ids)
    if used != required:
        reject('RESEARCH_LAYOUT_INCOMPLETE')
    return layout


def validate_node_output(node: str, value, context: ResearchContext, *, plan=None, findings=None, review=None):
    if node not in NODE_MODELS:
        reject('RESEARCH_NODE_UNKNOWN')
    if node == 'planner':
        return validate_plan(value, context)
    if plan is None:
        reject('RESEARCH_PLAN_REQUIRED')
    if node == 'analyst':
        return validate_findings(value, context, plan)
    if findings is None:
        reject('RESEARCH_FINDINGS_REQUIRED')
    if node == 'reviewer':
        return validate_review(value, context, plan, findings)
    if node == 'writer':
        if review is None:
            reject('RESEARCH_REVIEW_REQUIRED')
        return validate_layout(value, context, plan, findings, review)
    reject('RESEARCH_NODE_UNKNOWN')
