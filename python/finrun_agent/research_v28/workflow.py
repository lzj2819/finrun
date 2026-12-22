"""Versioned four-role graph with deterministic report layout. Go remains the authority for every effect."""
from __future__ import annotations

import re
import sys
from typing import TypedDict

from langgraph.graph import START, END, StateGraph
from langgraph.runtime import Runtime
from langgraph.types import Command, interrupt

from ..history_workflow import AttemptContext, WorkflowPaused, digest, gated_model
from ..model import AgentError, PauseRequested, canonical
from .effects import ROLES, WORKFLOW_VERSION, PROMPT_VERSION, SAFE_REPAIR_CODES
from .prompts import build_node_request
from .tools import ResearchToolSession
from .validation import ContractError as ResearchContractError, validate_node_output

PHASES = {'fetch', 'metrics', 'tool', 'propose', 'done', *ROLES}
NODES = {'fetch', 'metrics', 'tool', 'propose', *ROLES, *('accept_' + role for role in ROLES)}
STEP = re.compile(r'^(fetch|metrics|r_(planner|analyst)_[1-3]|r_(reviewer|interpreter)_[1-3]|r_accept_(planner|analyst)_[1-3]|r_accept_(reviewer|interpreter)_[1-3]|r_tool_([1-9]|[12][0-9]|3[0-2])|propose)$')
HASH = re.compile(r'^[a-f0-9]{64}$')


class ResearchState(TypedDict, total=False):
    run_id: str
    workflow_version: str
    prompt_version: str
    phase: str
    snapshot_id: str
    snapshot_hash: str
    snapshot: dict
    metrics_ref: str
    basics: dict
    documents: dict
    node_refs: dict
    tool_results: list[dict]
    supplemental_refs: dict
    model_refs: list[str]
    model_calls: int
    model_budget_limit: int
    attempts: dict
    repairs_used: int
    pending_model_step: str | None
    correction_code: str | None
    correction_feedback: dict | None
    correction_context: dict | None
    revision: dict
    # Review-telemetry counters (附H #3): per-code reviewer accept rejections,
    # accumulated across repairs. Objections/attempts are derivable from the
    # final documents and attempts map.
    reviewer_rejections: dict
    report_ref: str
    markdown_ref: str


def phase_model(ctx, state):
    """The reviewer role may run on a separate tier (附H #6); every other
    role shares the base model."""
    review = getattr(ctx, 'review_model', None)
    if state['phase'] == 'reviewer' and review is not None:
        return review
    return ctx.model


def session_for(state):
    return ResearchToolSession.from_snapshot(state['snapshot'], snapshot_id=state['snapshot_id'], input_hash=state['snapshot_hash'])


def node_for(state):
    phase = state['phase']
    return 'accept_' + phase if phase in ROLES and state.get('pending_model_step') else phase


def plan(state, model):
    phase = state['phase']
    if phase == 'fetch':
        return 'fetch', digest({}), {}
    if phase == 'metrics':
        return 'metrics', digest({'snapshot_hash': state['snapshot_hash']}), {}
    if phase == 'tool':
        index = len(state['tool_results'])
        payload = {'operation': 'task', 'plan_ref': state['node_refs']['planner'], 'index': index}
        return 'r_tool_' + str(index + 1), digest({'snapshot_hash': state['snapshot_hash'], **payload}), payload
    if phase == 'propose':
        payload = {'node_refs': state['node_refs'], 'tool_refs': state['supplemental_refs'], 'model_refs': state['model_refs']}
        return 'propose', digest(payload), payload
    if phase not in ROLES:
        raise AgentError('RESEARCH_PHASE')
    number = state['attempts'][phase]
    if state.get('pending_model_step'):
        payload = {'operation': 'accept', 'node': phase, 'model_step': state['pending_model_step'],
                   'node_refs': {key: state['node_refs'][key] for key in ROLES[:ROLES.index(phase)]},
                   'tool_refs': state['supplemental_refs'] if phase in ('analyst', 'reviewer', 'interpreter') else {}}
        return 'r_accept_' + phase + '_' + str(number), digest({'snapshot_hash': state['snapshot_hash'], **payload}), payload
    session = session_for(state)
    docs = state['documents']
    kwargs = {'plan': docs.get('planner'), 'findings': docs.get('analyst'), 'review': docs.get('reviewer')}
    if phase == 'analyst' and state.get('correction_code') == 'RESEARCH_REVIEW_REVISION':
        kwargs.update(findings=state['revision']['analyst'], review=state['revision']['reviewer'])
    request = build_node_request(phase, model=model, context=session.context, **kwargs,
        repair_error=ResearchContractError(state['correction_code']) if state.get('correction_code') else None,
        tool_session=session, repair_feedback=state.get('correction_feedback'),repair_context=state.get('correction_context'),
        tool_results=state['tool_results'] if phase in ('analyst', 'reviewer') else None)
    step = 'r_' + phase + '_' + str(number)
    if phase in ('reviewer', 'interpreter'):
        from .reviewer import review_request_hash
        parents = {key: state['node_refs'][key] for key in ROLES[:ROLES.index(phase)]}
        return step, review_request_hash(session.context.binding, request,
            parents, state['supplemental_refs']), request
    return step, digest({'snapshot_hash': state['snapshot_hash'], 'request': request}), request


async def bound_model(state, ctx, step, hashed, request):
    if state['phase'] not in ('reviewer', 'interpreter'):
        return await gated_model(state, ctx, step, hashed, request)

    parents = {key: state['node_refs'][key] for key in ROLES[:ROLES.index(state['phase'])]}

    class DispatchContext:
        model = phase_model(ctx, state)

        async def action(self, name, payload, step_id, input_hash):
            if name == 'model_begin':
                payload = {**payload, 'review_request': request,
                    'node_refs': parents,
                    'tool_refs': state['supplemental_refs']}
            return await ctx.action(name, payload, step_id, input_hash)

    return await gated_model(state, DispatchContext(), step, hashed, request)


async def gate(state, runtime: Runtime[AttemptContext]):
    step, hashed, _ = plan(state, phase_model(runtime.context, state).model)
    if interrupt({'step_id': step, 'input_hash': hashed}) != {'continue': True}:
        raise AgentError('GATE_RESUME_CONTRACT')
    return {}


async def effect(state, runtime: Runtime[AttemptContext]):
    ctx = runtime.context
    step, hashed, payload = plan(state, phase_model(ctx, state).model)
    phase = state['phase']
    if ctx._permit is None or ctx._permit[:2] != (step, hashed):
        raise AgentError('STEP_PERMIT_MISSING')
    if phase == 'fetch':
        frozen = await ctx.action('fetch', {}, step, hashed)
        session = ResearchToolSession.from_snapshot(frozen['snapshot'], snapshot_id=frozen['snapshot_id'], input_hash=frozen['snapshot_hash'])
        if session.context.binding.snapshot_id != state['run_id']:
            raise AgentError('RESEARCH_SNAPSHOT_ID')
        limit = frozen.get('model_budget_limit', 7)
        if type(limit) is not int or limit not in (4, 5, 7):
            raise AgentError('RESEARCH_TOTAL_SEND_LIMIT')
        return {'phase': 'metrics', 'model_budget_limit': limit, 'snapshot_id': frozen['snapshot_id'], 'snapshot_hash': frozen['snapshot_hash'], 'snapshot': frozen['snapshot']}
    if phase == 'metrics':
        computed = await ctx.action('metrics', {}, step, hashed)
        return {'phase': 'planner', 'metrics_ref': computed['metrics_ref'], 'basics': computed['result']}
    if phase == 'tool':
        reply = await ctx.action('tool', payload, step, hashed)
        responses = [*state['tool_results'], reply['result']]
        requests = session_for(state).prepare_requests(state['documents']['planner'])
        if len(responses) > len(requests):
            raise AgentError('RESEARCH_TOOL_RESULTS_INVALID')
        # Full exact replay occurs before Analyst request construction.
        return {'tool_results': responses, 'supplemental_refs': {**state['supplemental_refs'], step: reply['tool_ref']},
                'phase': 'analyst' if len(responses) == len(requests) else 'tool'}
    if phase == 'propose':
        # Review telemetry (附H #3): long-zero counters mean the review grammar
        # never bites; spikes mean the contract wording is ambiguous.
        decisions = state.get('documents', {}).get('reviewer', {}).get('decisions', [])
        objections = sum(len(decision.get('objections', [])) for decision in decisions)
        print(f'review trace: attempts={state["attempts"].get("reviewer", 0)} objections={objections} '
              f'repair_rounds={1 if state.get("revision") else 0} '
              f'grounding_rejections={state.get("reviewer_rejections", {}).get("RESEARCH_REVIEW_GROUNDING", 0)}',
              file=sys.stderr)
        reply = await ctx.action('propose', payload, step, hashed)
        if reply.get('accepted') is not True:
            raise AgentError('RESEARCH_PROPOSE_REJECTED')
        return {'phase': 'done', 'report_ref': reply['report_ref'], 'markdown_ref': reply['markdown_ref']}
    if not state.get('pending_model_step'):
        # Keep enough sends for all remaining mandatory roles, including review.
        if state['model_calls'] + len(ROLES) - ROLES.index(phase) > state.get('model_budget_limit', 7):
            raise AgentError('RESEARCH_TOTAL_SEND_LIMIT')
        _, ref = await bound_model(state, ctx, step, hashed, payload)
        # Measurement for the request-budget question: bytes per send, no bodies.
        print(f'model send {phase}: request_bytes={len(canonical(payload))}', file=sys.stderr)
        return {'model_refs': [*state['model_refs'], ref], 'model_calls': state['model_calls'] + 1, 'pending_model_step': step}
    reply = await ctx.action('tool', payload, step, hashed)
    result = reply['result']
    # Measurement for the planner-attempt question: every accept outcome and
    # its error code distribution.
    print(f'accept {phase} #{state["attempts"][phase]}: '
          f'{"ok" if result.get("accepted") is True else result.get("error_code")}', file=sys.stderr)
    if result.get('accepted') is not True:
        if result.get('error_code') == 'RESEARCH_MODEL_TRUNCATED':
            # Never consume the remaining sends repeating the same capped output.
            raise AgentError('RESEARCH_MODEL_TRUNCATED')
        remaining_required = len(ROLES) - ROLES.index(phase)
        if state['attempts'][phase] >= (2 if phase in ('planner', 'interpreter') else 3):
            raise AgentError('RESEARCH_NODE_ATTEMPT_LIMIT')
        if state['repairs_used'] >= 3:
            raise AgentError('RESEARCH_REPAIR_EXHAUSTED')
        if state.get('model_budget_limit', 7) - state['model_calls'] < remaining_required:
            raise AgentError('RESEARCH_TOTAL_SEND_LIMIT')
        previous = state.get('correction_feedback') or {}
        current = result.get('repair_feedback') or {}
        if (state.get('correction_code') == result.get('error_code') and
                previous.get('report_ref') and previous['report_ref'] == current.get('report_ref') and
                state.get('correction_context') == result.get('repair_context')):
            raise AgentError('RESEARCH_REPAIR_EXHAUSTED')
        rejections = {**state.get('reviewer_rejections', {})}
        if phase == 'reviewer':
            code = result.get('error_code') if result.get('error_code') in SAFE_REPAIR_CODES else 'RESEARCH_NODE_REJECTED'
            rejections[code] = rejections.get(code, 0) + 1
        return {'pending_model_step': None, 'repairs_used': state['repairs_used'] + 1,
                'attempts': {**state['attempts'], phase: state['attempts'][phase] + 1},
                'reviewer_rejections': rejections,
                'correction_code': result['error_code'] if result.get('error_code') in SAFE_REPAIR_CODES else 'RESEARCH_NODE_REJECTED',
                'correction_feedback': result.get('repair_feedback'),'correction_context':result.get('repair_context')}
    session = session_for(state)
    docs = state['documents']
    checked = validate_node_output(phase, result['document'], session, compiled=True,
        plan=docs.get('planner'), findings=docs.get('analyst'), review=docs.get('reviewer'))
    updates = {'documents': {**docs, phase: checked.model_dump(mode='json')},
               'node_refs': {**state['node_refs'], phase: reply['tool_ref']},
               'pending_model_step': None, 'correction_code': None, 'correction_feedback': None,'correction_context':None}
    if phase == 'planner':
        requests = session.prepare_requests(checked)
        updates['phase'] = 'tool' if requests else 'analyst'
    elif phase == 'analyst':
        if state.get('revision'):
            from .reviewer import verify_revision_changed
            from .contracts import Review
            verify_revision_changed(state['revision']['analyst'],checked,Review.model_validate(state['revision']['reviewer']))
        updates['phase'] = 'reviewer'
    elif phase == 'reviewer':
        if checked.status == 'stop':
            raise AgentError('RESEARCH_REVIEW_STOPPED')
        if checked.status == 'revise':
            if state['repairs_used'] + 2 > 3 or state['revision'] or state.get('model_budget_limit', 7) - state['model_calls'] < 3:
                raise AgentError('RESEARCH_CORRECTION_EXHAUSTED')
            updates.update(phase='analyst', repairs_used=state['repairs_used'] + 2, correction_code='RESEARCH_REVIEW_REVISION',
                           revision={'analyst': docs['analyst'], 'reviewer': checked.model_dump(mode='json')},
                           attempts={**state['attempts'], 'analyst': state['attempts']['analyst'] + 1,
                                     'reviewer': state['attempts']['reviewer'] + 1})
        else:
            updates['phase'] = 'interpreter'
    else:
        updates['phase'] = 'propose'
    return updates


def build_graph(checkpointer):
    graph = StateGraph(ResearchState, context_schema=AttemptContext)
    graph.add_node('gate', gate)
    for name in sorted(NODES):
        graph.add_node(name, effect)
        graph.add_conditional_edges(name, lambda state: END if state['phase'] == 'done' else 'gate')
    graph.add_edge(START, 'gate')
    graph.add_conditional_edges('gate', node_for, {name: name for name in NODES})
    return graph.compile(checkpointer=checkpointer)


def initial_state(run_id):
    return {'run_id': run_id, 'workflow_version': WORKFLOW_VERSION, 'prompt_version': PROMPT_VERSION,
            'phase': 'fetch', 'documents': {}, 'node_refs': {}, 'tool_results': [], 'supplemental_refs': {},
            'model_refs': [], 'model_calls': 0, 'attempts': {role: 1 for role in ROLES},
            'repairs_used': 0, 'pending_model_step': None, 'correction_code': None, 'correction_feedback': None, 'revision': {}}


def summarize_checkpoint(saved, run_id):
    if not isinstance(run_id, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,79}', run_id):
        raise AgentError('CHECKPOINT_RUN_INVALID')
    state = saved.values
    exists = bool(state)
    identity = not exists or state.get('run_id') == run_id
    versions = not exists or (state.get('workflow_version') == WORKFLOW_VERSION and state.get('prompt_version') == PROMPT_VERSION)
    phase = state.get('phase') if state.get('phase') in PHASES else None
    invalid = exists and phase is None
    def ref(key):
        value = state.get(key)
        return value if isinstance(value, str) and HASH.fullmatch(value) else None
    refs = state.get('model_refs', [])
    supp = state.get('supplemental_refs', {})
    if not isinstance(refs, list) or len(refs) > 7 or any(not isinstance(v, str) or not HASH.fullmatch(v) for v in refs):
        refs, invalid = [], True
    if (not isinstance(supp, dict) or len(supp) > 32 or any(not re.fullmatch(r'r_tool_([1-9]|[12][0-9]|3[0-2])', k)
            or not isinstance(v, str) or not HASH.fullmatch(v) for k, v in supp.items())):
        supp, invalid = {}, True
    sid = state.get('snapshot_id') if state.get('snapshot_id') == run_id else None
    if exists and phase != 'fetch' and (sid is None or ref('snapshot_hash') is None):
        invalid = True
    if exists and phase not in ('fetch', 'metrics') and ref('metrics_ref') is None:
        invalid = True
    if phase == 'done' and (ref('report_ref') is None or ref('markdown_ref') is None):
        invalid = True
    next_nodes = list(saved.next)
    if len(next_nodes) > 1 or any(v not in NODES | {'gate'} for v in next_nodes):
        next_nodes, invalid = [], True
    interrupts = []
    for task in saved.tasks:
        for item in task.interrupts:
            value = item.value
            if (not isinstance(value, dict) or set(value) != {'step_id', 'input_hash'}
                    or not isinstance(value['step_id'], str) or not STEP.fullmatch(value['step_id'])
                    or not isinstance(value['input_hash'], str) or not HASH.fullmatch(value['input_hash'])):
                invalid = True
            else:
                interrupts.append(dict(value))
    if len(interrupts) > 1 or (interrupts and next_nodes != ['gate']) or (exists and not next_nodes and phase != 'done'):
        invalid = True
    if versions and exists and next_nodes and next_nodes != ['gate']:
        try:
            invalid |= next_nodes != [node_for(state)]
        except (KeyError, TypeError):
            invalid = True
    checkpoint_id = ((saved.config or {}).get('configurable') or {}).get('checkpoint_id')
    if not isinstance(checkpoint_id, str) or not re.fullmatch(r'[a-f0-9-]{16,64}', checkpoint_id):
        checkpoint_id = None
    kind = ('missing' if not exists else 'incompatible' if not identity or not versions else 'invalid' if invalid
            else 'interrupt' if interrupts else 'pending_gate' if next_nodes == ['gate'] else 'pending_effect' if next_nodes else 'done')
    return {'run_id': run_id, 'thread_id': run_id, 'exists': exists, 'compatible': identity and versions and not invalid,
            'identity_matches': identity, 'workflow_version': WORKFLOW_VERSION if state.get('workflow_version') == WORKFLOW_VERSION else None,
            'prompt_version': PROMPT_VERSION if state.get('prompt_version') == PROMPT_VERSION else None,
            'phase': phase, 'resume_kind': kind, 'checkpoint_id': checkpoint_id, 'snapshot_id': sid,
            'snapshot_hash': ref('snapshot_hash'), 'metrics_ref': ref('metrics_ref'), 'model_refs': list(refs),
            'supplemental_refs': dict(supp), 'report_ref': ref('report_ref'), 'markdown_ref': ref('markdown_ref'),
            'next': next_nodes, 'interrupts': interrupts}


async def run_workflow(graph, context, run_id):
    config = {'configurable': {'thread_id': run_id}, 'recursion_limit': 400}
    for _ in range(200):
        saved = await graph.aget_state(config)
        if not saved.values:
            next_input = initial_state(run_id)
        else:
            summary = summarize_checkpoint(saved, run_id)
            if not summary['compatible']:
                raise AgentError('CHECKPOINT_VERSION_MISMATCH')
            if not saved.next:
                return saved.values
            pending = [item for task in saved.tasks for item in task.interrupts]
            next_input = None
            if pending or saved.next != ('gate',):
                step, hashed, _ = plan(saved.values, phase_model(context, saved.values).model)
                if pending and (len(pending) != 1 or pending[0].value != {'step_id': step, 'input_hash': hashed}):
                    raise AgentError('CHECKPOINT_GATE_MISMATCH')
                try:
                    await context.acquire(step, hashed)
                except PauseRequested:
                    context._permit = None
                    confirmed = await graph.aget_state(config)
                    safe = summarize_checkpoint(confirmed, run_id)
                    if (not safe['compatible'] or safe['resume_kind'] not in ('interrupt', 'pending_effect')
                            or safe['checkpoint_id'] != summary['checkpoint_id']
                            or plan(confirmed.values, phase_model(context, confirmed.values).model)[:2] != (step, hashed)):
                        raise AgentError('PAUSE_BOUNDARY_NOT_CONFIRMED') from None
                    raise WorkflowPaused(safe) from None
                if pending:
                    next_input = Command(resume={'continue': True})
        await graph.ainvoke(next_input, config, context=context, durability='sync')
    raise AgentError('WORKFLOW_STEP_LIMIT')
