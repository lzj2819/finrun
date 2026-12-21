"""Protocol-15 串行 graph；每个副作用均在独立 Go permit 之后执行。"""
from __future__ import annotations

import re
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langgraph.types import Command, interrupt

from ..history_workflow import AttemptContext, WorkflowPaused, digest, gated_model
from ..model import AgentError, PauseRequested
from . import MAX_MODEL_SENDS, PROMPT_VERSION, WORKFLOW_VERSION
from .prompts import build_request

PHASES = {'fetch', 'planner', 'retrieval', 'analyst', 'reviewer', 'publisher', 'done'}
MODEL_NODES = {'planner', 'analyst', 'reviewer'}
NODES = {'fetch', 'retrieval', 'publisher', *MODEL_NODES,
         *('accept_' + node for node in MODEL_NODES)}
STEP = re.compile(r'^(i_fetch|i_retrieval_[12]|i_(planner_1|analyst_[12]|reviewer_[12])|i_accept_(planner_1|analyst_[12]|reviewer_[12])|publisher)$')
HASH = re.compile(r'^[a-f0-9]{64}$')


class InvestigationState(TypedDict, total=False):
    run_id: str
    workflow_version: str
    prompt_version: str
    phase: str
    snapshot_id: str
    snapshot_hash: str
    input_projection: dict
    documents: dict
    node_refs: dict
    retrieval: dict
    retrieval_refs: dict
    model_refs: list[str]
    model_calls: int
    planner_calls: int
    analyst_calls: int
    reviewer_calls: int
    pending_model_step: str | None
    correction_state: str | None
    searched_more: bool
    revision_used: bool
    revision_feedback: list[dict]
    revision_budget_exhausted: bool
    claims: list[dict]
    decisions: list[dict]
    report_ref: str
    markdown_ref: str


def node_for(state):
    phase = state['phase']
    if phase in MODEL_NODES and state.get('pending_model_step'):
        return 'accept_' + phase
    return phase


def plan(state, model):
    phase = state['phase']
    if phase == 'fetch':
        return 'i_fetch', digest({}), {}
    if phase == 'retrieval':
        number = 2 if state.get('searched_more') else 1
        payload = {'operation': 'retrieve', 'plan_ref': state['node_refs']['planner']}
        if number == 2:
            payload.update(analyst_ref=state['node_refs']['analyst'],
                           previous_ref=state['retrieval_refs']['i_retrieval_1'])
        step = 'i_retrieval_' + str(number)
    elif phase == 'publisher':
        payload = {'operation': 'publish', 'node_refs': state['node_refs'],
                   'retrieval_refs': state['retrieval_refs'], 'model_refs': state['model_refs'],
                   'revision_budget_exhausted': state.get('revision_budget_exhausted', False)}
        step = 'publisher'
    elif phase in MODEL_NODES:
        count = 1 if phase == 'planner' else state[phase + '_calls'] + 1
        if state.get('pending_model_step'):
            step = 'i_accept_' + phase + '_' + str(state[phase + '_calls'] if phase != 'planner' else 1)
            payload = {'operation': 'accept', 'node': phase,
                       'model_step': state['pending_model_step']}
            if phase == 'analyst':
                payload.update(plan_ref=state['node_refs']['planner'],
                               retrieval_ref=state['retrieval_refs']['i_retrieval_2' if state.get('searched_more') else 'i_retrieval_1'],
                               correction_state=state.get('correction_state') or 'initial')
            elif phase == 'reviewer':
                payload.update(analyst_ref=state['node_refs']['analyst'],
                               retrieval_ref=state['retrieval_refs']['i_retrieval_2' if state.get('searched_more') else 'i_retrieval_1'])
        else:
            step = 'i_' + phase + '_' + str(count)
            return step, digest({'snapshot_hash': state['snapshot_hash'],
                                 'request': build_request(state, model)}), build_request(state, model)
    else:
        raise AgentError('INVESTIGATION_PHASE_INVALID')
    return step, digest({'snapshot_hash': state['snapshot_hash'], **payload}), payload


async def gate(state, runtime: Runtime[AttemptContext]):
    step, hashed, _ = plan(state, runtime.context.model.model)
    if interrupt({'step_id': step, 'input_hash': hashed}) != {'continue': True}:
        raise AgentError('GATE_RESUME_CONTRACT')
    return {}


def _accepted(reply):
    result = reply.get('result')
    if not isinstance(result, dict) or result.get('accepted') is not True:
        raise AgentError('INVESTIGATION_NODE_REJECTED')
    return result


async def effect(state, runtime: Runtime[AttemptContext]):
    ctx = runtime.context
    step, hashed, payload = plan(state, ctx.model.model)
    phase = state['phase']
    if ctx._permit is None or ctx._permit[:2] != (step, hashed):
        raise AgentError('STEP_PERMIT_MISSING')
    if phase == 'fetch':
        frozen = await ctx.action('fetch', {}, step, hashed)
        if frozen.get('snapshot_id') != state['run_id'] or frozen.get('snapshot_hash') != frozen.get('input_projection', {}).get('input_hash'):
            raise AgentError('INVESTIGATION_FETCH_BINDING')
        return {'phase': 'planner', 'snapshot_id': frozen['snapshot_id'],
                'snapshot_hash': frozen['snapshot_hash'], 'input_projection': frozen['input_projection']}
    if phase == 'retrieval':
        reply = await ctx.action('tool', payload, step, hashed)
        refs = {**state['retrieval_refs'], step: reply['tool_ref']}
        return {'phase': 'analyst', 'retrieval': reply['result'], 'retrieval_refs': refs,
                'correction_state': 'followup_exhausted' if step == 'i_retrieval_2' else 'initial'}
    if phase == 'publisher':
        reply = await ctx.action('propose', payload, step, hashed)
        if reply.get('accepted') is not True:
            raise AgentError('INVESTIGATION_PUBLISH_REJECTED')
        return {'phase': 'done', 'report_ref': reply['report_ref'], 'markdown_ref': reply['markdown_ref']}
    if not state.get('pending_model_step'):
        if state['model_calls'] >= MAX_MODEL_SENDS:
            raise AgentError('INVESTIGATION_MODEL_BUDGET')
        response, ref = await gated_model(state, ctx, step, hashed, payload)
        if response.get('model') != ctx.model.model:
            raise AgentError('INVESTIGATION_MODEL_IDENTITY')
        return {'model_refs': [*state['model_refs'], ref], 'model_calls': state['model_calls'] + 1,
                phase + '_calls': state[phase + '_calls'] + 1, 'pending_model_step': step}
    reply = await ctx.action('tool', payload, step, hashed)
    accepted = _accepted(reply)
    document = accepted['document']
    updates = {'documents': {**state['documents'], phase: document},
               'node_refs': {**state['node_refs'], phase: reply['tool_ref']},
               'pending_model_step': None}
    if phase == 'planner':
        updates['phase'] = 'retrieval'
    elif phase == 'analyst':
        response = document['response']
        if response['action'] == 'search_more':
            if state.get('searched_more') or state.get('revision_used'):
                raise AgentError('INVESTIGATION_FOLLOWUP_EXHAUSTED')
            updates.update(phase='retrieval', searched_more=True, correction_state='followup_exhausted')
        else:
            claims = document['claims']
            if state.get('revision_used') and claims == state.get('claims'):
                if not state['input_projection'].get('report_anchor'):
                    raise AgentError('REVISION_NO_CHANGE')
                # Publish the latest validated Analyst artifact with the
                # unchanged claim set and the original Reviewer decisions.
                updates.update(phase='publisher', revision_feedback=[], revision_budget_exhausted=True)
                return updates
            updates['claims'] = claims
            updates['phase'] = 'publisher' if not claims or all(c['claim_type'] == 'unresolved' for c in claims) else 'reviewer'
            updates['revision_feedback'] = []
    else:
        decisions = document['decisions']
        updates['decisions'] = decisions
        revise = [row for row in decisions if row['decision'] == 'revise']
        can_revise = (revise and not state.get('searched_more') and not state.get('revision_used')
                      and state['model_calls'] + 2 <= MAX_MODEL_SENDS)
        if can_revise:
            updates.update(phase='analyst', revision_used=True,
                           revision_feedback=[{'claim_id': row['claim_id'], 'reason_code': row['reason_code']} for row in revise],
                           correction_state='revision')
        else:
            updates.update(phase='publisher', revision_budget_exhausted=bool(revise))
    return updates


def build_graph(checkpointer):
    graph = StateGraph(InvestigationState, context_schema=AttemptContext)
    graph.add_node('gate', gate)
    for name in sorted(NODES):
        graph.add_node(name, effect)
        graph.add_conditional_edges(name, lambda state: END if state['phase'] == 'done' else 'gate')
    graph.add_edge(START, 'gate')
    graph.add_conditional_edges('gate', node_for, {name: name for name in NODES})
    return graph.compile(checkpointer=checkpointer)


def initial_state(run_id):
    return {'run_id': run_id, 'workflow_version': WORKFLOW_VERSION, 'prompt_version': PROMPT_VERSION,
            'phase': 'fetch', 'documents': {}, 'node_refs': {}, 'retrieval_refs': {},
            'model_refs': [], 'model_calls': 0, 'planner_calls': 0, 'analyst_calls': 0,
            'reviewer_calls': 0, 'pending_model_step': None, 'correction_state': None,
            'searched_more': False, 'revision_used': False, 'revision_feedback': [],
            'revision_budget_exhausted': False, 'claims': [], 'decisions': []}


def summarize_checkpoint(saved, run_id):
    if not isinstance(run_id, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,79}', run_id):
        raise AgentError('CHECKPOINT_RUN_INVALID')
    state = saved.values
    exists = bool(state)
    identity = not exists or state.get('run_id') == run_id
    versions = not exists or (state.get('workflow_version') == WORKFLOW_VERSION and state.get('prompt_version') == PROMPT_VERSION)
    phase = state.get('phase') if state.get('phase') in PHASES else None
    invalid = exists and phase is None
    def ref(value):
        return value if isinstance(value, str) and HASH.fullmatch(value) else None
    refs = state.get('model_refs', [])
    if not isinstance(refs, list) or len(refs) > MAX_MODEL_SENDS or any(ref(value) is None for value in refs):
        refs, invalid = [], True
    supp = state.get('retrieval_refs', {})
    if (not isinstance(supp, dict) or len(supp) > 2
            or any(key not in ('i_retrieval_1', 'i_retrieval_2') or ref(value) is None for key, value in supp.items())):
        supp, invalid = {}, True
    sid = state.get('snapshot_id') if state.get('snapshot_id') == run_id else None
    snapshot_hash = ref(state.get('snapshot_hash'))
    if exists and phase != 'fetch' and (sid is None or snapshot_hash is None):
        invalid = True
    report_ref, markdown_ref = ref(state.get('report_ref')), ref(state.get('markdown_ref'))
    if phase == 'done' and (report_ref is None or markdown_ref is None):
        invalid = True
    next_nodes = list(saved.next)
    if len(next_nodes) > 1 or any(value not in NODES | {'gate'} for value in next_nodes):
        next_nodes, invalid = [], True
    interrupts = []
    for task in saved.tasks:
        for item in task.interrupts:
            value = item.value
            if (not isinstance(value, dict) or set(value) != {'step_id', 'input_hash'}
                    or not isinstance(value['step_id'], str) or not STEP.fullmatch(value['step_id'])
                    or ref(value['input_hash']) is None):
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
            'snapshot_hash': snapshot_hash, 'metrics_ref': None, 'model_refs': list(refs),
            'supplemental_refs': dict(supp), 'report_ref': report_ref, 'markdown_ref': markdown_ref,
            'next': next_nodes, 'interrupts': interrupts}


async def run_workflow(graph, context, run_id):
    config = {'configurable': {'thread_id': run_id}, 'recursion_limit': 100}
    for _ in range(50):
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
                step, hashed, _ = plan(saved.values, context.model.model)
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
                            or plan(confirmed.values, context.model.model)[:2] != (step, hashed)):
                        raise AgentError('PAUSE_BOUNDARY_NOT_CONFIRMED') from None
                    raise WorkflowPaused(safe) from None
                if pending:
                    next_input = Command(resume={'continue': True})
        await graph.ainvoke(next_input, config, context=context, durability='sync')
    raise AgentError('WORKFLOW_STEP_LIMIT')
