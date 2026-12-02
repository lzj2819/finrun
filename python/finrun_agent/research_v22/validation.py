"""2.2 compiler and checks; legacy validation defaults remain unchanged."""
import re

from pydantic import BaseModel, ValidationError

from ..model import AgentError, canonical, strict_object, MAX_MODEL_JSON_BYTES
from .. import research_validation as old
from .contracts import (PlanSelection, CompiledPlan, Findings, Review, Layout, Budget)
from .semantics import semantic_catalog, binding_for, comparisons
from .capacity import RESPONSE_BYTES, MAX_TOOL_BATCHES


class ContractError(old.ResearchContractError):
    def __init__(self, code, path='document', allowed=None):
        super().__init__(code)
        self.feedback = {'path': path, 'allowed': allowed or []}


def reject(code, path='document', allowed=None):
    raise ContractError(code, path, allowed)


def parse(model, value):
    try:
        if isinstance(value, BaseModel):
            value = value.model_dump(mode='json')
        elif isinstance(value, str):
            value = strict_object(value, max_bytes=RESPONSE_BYTES)
        if len(canonical(value)) > RESPONSE_BYTES:
            reject('RESEARCH_OUTPUT_LIMIT')
        return model.model_validate(value)
    except old.ResearchContractError:
        raise
    except ValidationError as exc:
        # Schema-owned field names only. Never echo rejected text/values.
        location = exc.errors(include_input=False, include_context=False)[0]['loc']
        known = set(model.model_fields)
        first = location[0] if location and location[0] in known else 'document'
        reject('RESEARCH_NODE_SCHEMA', first)
    except (ValueError, TypeError, AgentError, RecursionError):
        reject('RESEARCH_NODE_SCHEMA')


def old_plan(plan):
    value = plan.model_dump(mode='json')
    value.pop('selection')
    # The legacy checker handles fact/prose/review invariants, not the new
    # compiler's batched tool plan. validate_plan independently rebuilds it.
    value['tool_intents'] = []
    value.update(schema_version='research-plan.2.0', budget={
        'planner': 1, 'analyst': 1, 'reviewer': 1, 'writer': 1,
        'repair_reserve': 2, 'max_sends': 6, 'max_active_seconds': 600})
    return value


def compile_plan(value, session):
    selection = parse(PlanSelection, value)
    context = session.context
    old.check_binding(selection, context)
    old.unique([q.question_id for q in selection.questions] + [t.intent_id for t in selection.tool_choices])
    questions = {q.question_id: q for q in selection.questions}
    for q in selection.questions:
        if not set(q.required_metric_refs) <= context.subjects.keys():
            reject('RESEARCH_METRIC_UNKNOWN', 'questions.required_metric_refs', sorted(context.subjects))
    intents = []
    signatures = set()
    for choice in selection.tool_choices:
        old.check_prose(choice.reason)
        old.unique(choice.question_ids)
        if not set(choice.question_ids) <= questions.keys():
            reject('RESEARCH_QUESTION_UNKNOWN', 'tool_choices.question_ids', sorted(questions))
        refs = sorted({r for q in choice.question_ids for r in questions[q].required_metric_refs})
        signature = (choice.tool, tuple(refs))
        if signature in signatures:
            reject('RESEARCH_DUPLICATE_TOOL_INTENT', 'tool_choices.tool')
        signatures.add(signature)
        topic = {'analyze_cashflow_quality': 'cashflow_quality', 'analyze_debt_liquidity': 'debt_liquidity'}.get(choice.tool)
        if topic and any(questions[q].topic != topic for q in choice.question_ids):
            reject('RESEARCH_TOOL_TOPIC_MISMATCH', 'tool_choices.question_ids',
                   [{'intent_id': choice.intent_id, 'required_topic': topic}])
        # Keep every selected reference; batch only the fixed-tool wire protocol.
        for offset in range(0, len(refs), 12):
            batch = refs[offset:offset + 12]
            arguments = {'metric_refs': batch, 'period_ids': sorted({context.subjects[r].period_end for r in batch})}
            try:
                session._data.validate_arguments(choice.tool, arguments)
            except ValueError:
                reject('RESEARCH_TOOL_METRIC_SCOPE', 'tool_choices.tool',
                       [{'intent_id': choice.intent_id, 'tool': choice.tool, 'metric_refs': batch}])
            identifier = 'batch_' + old.document_hash(choice)[:32] + '_' + str(offset // 12 + 1)
            intents.append({**choice.model_dump(mode='json'), 'intent_id': identifier, **arguments})
    if len(intents) > MAX_TOOL_BATCHES:
        reject('RESEARCH_TOOL_REFERENCE_LIMIT', 'tool_choices.question_ids',
               [{'actual_batches': len(intents), 'max_batches': MAX_TOOL_BATCHES}])
    plan = CompiledPlan(schema_version='research-plan-compiled.2.2', binding=selection.binding,
        selection=selection, questions=selection.questions, tool_intents=intents,
        stop_conditions=selection.stop_conditions, budget=Budget())
    old.validate_plan(old_plan(plan), context)
    # Reject an unusable plan during Planner acceptance, before executing tools
    # or charging Analyst. This uses the actual frozen projection and schema.
    from .prompts import analyst_capacity_check
    analyst_capacity_check(plan, session)
    return plan


def validate_plan(value, session):
    plan = parse(CompiledPlan, value)
    expected = compile_plan(plan.selection, session)
    if plan != expected:
        reject('RESEARCH_COMPILED_PLAN_MISMATCH')
    return plan


def legacy_findings(findings, plan):
    value = findings.model_dump(mode='json')
    value.update(schema_version='research-findings.2.0', plan_hash=old.document_hash(old_plan(plan)))
    value['interpretations'] = [{key: item[key] for key in ('interpretation_id', 'kind', 'supports_claim_ids', 'limitations')}
        | {'text': item['text'] or '公式及期间说明由程序生成。'} for item in value['interpretations']]
    return value


def validate_findings(value, session, plan):
    plan = validate_plan(plan, session)
    findings = parse(Findings, value)
    old.check_binding(findings, session.context)
    if findings.plan_hash != old.document_hash(plan):
        reject('RESEARCH_PLAN_HASH_MISMATCH')
    old.validate_findings(legacy_findings(findings, plan), session.context, old_plan(plan), max_bytes=RESPONSE_BYTES)
    facts = {f.claim_id: f for f in findings.facts}
    for item in findings.interpretations:
        refs = {ref for claim in item.supports_claim_ids for ref in facts[claim].metric_refs}
        catalog = semantic_catalog(session._data, refs)
        bindings = [b.model_dump(mode='json') for b in item.metric_bindings]
        if sorted(bindings, key=lambda b: b['metric_ref']) != [binding_for(ref, catalog) for ref in sorted(refs)]:
            reject('RESEARCH_SEMANTIC_BINDING_MISMATCH', 'interpretations.metric_bindings', [binding_for(r, catalog) for r in sorted(refs)])
        expected_usage = {'accounting_relation': {'definition'}, 'comparison': {'single_period', 'cross_period'},
                          'data_limitation': {'data_limitation'}}[item.kind]
        if item.usage not in expected_usage:
            reject('RESEARCH_INTERPRETATION_USAGE', 'interpretations.usage', sorted(expected_usage))
        if item.kind == 'accounting_relation':
            if item.text is not None:
                reject('RESEARCH_FORMULA_PROSE_FORBIDDEN', 'interpretations.text')
        elif item.text is None:
            reject('RESEARCH_INTERPRETATION_TEXT_REQUIRED', 'interpretations.text')
        elif re.search(r'(?i)TTM|YTD|公式|分子|分母|派生|滚动|累计|计算口径', item.text):
            # Formula/time-basis prose belongs to the program-owned explanation.
            reject('RESEARCH_FORMULA_PROSE_FORBIDDEN', 'interpretations.text')
        # Limitations can also contain a false formula claim; keep their scope clear.
        if any(re.search(r'(?i)TTM|YTD|公式|分子|分母|派生|滚动|累计|计算口径', s) for s in item.limitations):
            reject('RESEARCH_FORMULA_PROSE_FORBIDDEN', 'interpretations.limitations')
        if item.usage == 'single_period' and len({session.context.subjects[r].period_end for r in refs}) != 1:
            reject('RESEARCH_SINGLE_PERIOD_SCOPE', 'interpretations.supports_claim_ids')
        if item.usage == 'cross_period':
            groups = comparisons(session._data, refs)
            if len(groups) != 1 or groups[0]['state'] != 'comparable':
                reject('RESEARCH_COMPARISON_INCOMPARABLE', 'interpretations.supports_claim_ids')
    return findings


def legacy_review(review, findings):
    value = review.model_dump(mode='json')
    value.pop('interpretation_checks')
    value.update(schema_version='research-review.2.0', findings_hash=old.document_hash(findings))
    return value


def validate_review(value, session, plan, findings):
    findings = validate_findings(findings, session, plan)
    plan = validate_plan(plan, session)
    review = parse(Review, value)
    old.check_binding(review, session.context)
    if review.findings_hash != old.document_hash(findings):
        reject('RESEARCH_FINDINGS_HASH_MISMATCH')
    prior = legacy_findings(findings, plan)
    old.validate_review(legacy_review(review, prior), session.context, old_plan(plan), prior, max_bytes=RESPONSE_BYTES)
    checks = {c.interpretation_id: c for c in review.interpretation_checks}
    old.unique([c.interpretation_id for c in review.interpretation_checks])
    if set(checks) != {i.interpretation_id for i in findings.interpretations}:
        reject('RESEARCH_REVIEW_CHECKS_INCOMPLETE', 'interpretation_checks')
    for item in findings.interpretations:
        check = checks[item.interpretation_id]
        old.check_prose(check.rationale)
        if check.metric_bindings != item.metric_bindings:
            reject('RESEARCH_REVIEW_BINDING_MISMATCH', 'interpretation_checks.metric_bindings')
        if (item.usage == 'cross_period') != (check.comparability != 'not_applicable'):
            reject('RESEARCH_REVIEW_COMPARABILITY_SCOPE', 'interpretation_checks.comparability')
        accepted = item.interpretation_id in review.accepted_interpretation_ids
        failed = any(getattr(check, key) == 'fail' for key in
                     ('formula_period', 'comparability', 'evidence_support', 'limitations', 'no_hypothesis'))
        if accepted and failed or not accepted and not failed:
            reject('RESEARCH_REVIEW_CHECK_CONTRADICTION', 'interpretation_checks')
    return review


def deterministic_layout(session, plan, findings, review):
    review = validate_review(review, session, plan, findings)
    if review.status != 'pass':
        reject('RESEARCH_REVIEW_NOT_PASSED')
    return Layout(schema_version='research-report-layout.2.2', binding=review.binding,
        findings_hash=review.findings_hash, review_hash=old.document_hash(review), status='draft_candidate',
        sections=[{'section_id': 'summary', 'claim_ids': review.accepted_claim_ids,
                   'interpretation_ids': review.accepted_interpretation_ids,
                   'verification_question_ids': review.accepted_question_ids}])


def validate_node_output(node, value, session, *, plan=None, findings=None, review=None, compiled=False):
    if node == 'planner':
        return validate_plan(value, session) if compiled else compile_plan(value, session)
    if node == 'analyst':
        return validate_findings(value, session, plan)
    if node == 'reviewer':
        return validate_review(value, session, plan, findings)
    reject('RESEARCH_NODE_UNKNOWN')
