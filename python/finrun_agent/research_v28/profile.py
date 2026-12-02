"""Program-owned minimum research questions; no inferred fiscal periods."""
from .feedback import ContractError, issue

SLOTS = {
    'latest_scale': ('profitability_growth', 'value_state', ('revenue_ttm', 'parent_net_profit_ttm', 'net_profit_ttm', 'operating_cash_flow_ttm')),
    'latest_change': ('profitability_growth', 'sign_summary', ('revenue_ttm_yoy', 'parent_net_profit_ttm_yoy', 'net_profit_ttm_yoy', 'operating_cash_flow_ttm_yoy')),
    'liquidity': ('debt_liquidity', 'value_state', ('debt_ratio', 'current_ratio')),
    'availability': ('data_coverage', 'data_availability', ('total_liabilities', 'short_term_borrowings', 'long_term_borrowings', 'noncurrent_liabilities_due_one_year', 'monetary_funds', 'gross_margin', 'cashflow_profit_gap', 'cashflow_profit_coverage')),
    'cashflow_gap': ('cashflow_quality', 'sign_summary', ('cashflow_profit_gap',)),
    'growth_direction': ('profitability_growth', 'growth_direction_pair', ('revenue_ttm_yoy', 'parent_net_profit_ttm_yoy')),
    'cashflow_relation': ('cashflow_quality', 'cashflow_profit_relation', ('cashflow_profit_gap', 'cashflow_profit_coverage')),
}
REQUIRED = ('latest_scale', 'latest_change', 'liquidity', 'availability', 'cashflow_gap')
RELATION_GOALS = frozenset(('growth_direction_pair', 'cashflow_profit_relation'))

# Versioned profile registry. The five required slots are a product contract
# (2026-10-25); a new slot set must register a NEW profile version instead of
# mutating this one. Selection is per pipeline today (research reports); a
# monitor-specific profile registers under its own version when that chain
# needs one.
ACTIVE_PROFILE_VERSION = 'research-profile.1.0'


def _research_profile_1_0(session):
    dates = sorted(session._data.analysis_input['display_periods'])
    latest = dates[-1]
    slots = {slot: {'topic': topic, 'goal_code': goal,
                   'required_metric_refs': [latest + ':' + metric for metric in metrics],
                   'required': slot in REQUIRED}
             for slot, (topic, goal, metrics) in SLOTS.items()}
    windows = [[date + ':' + metric for date in dates[-n:]
                for metric in ('revenue_ttm', 'operating_cash_flow_ttm')]
               for n in (3, 4, 6) if len(dates) >= n]
    slots['history'] = {'topic': 'period_comparability', 'goal_code': 'cross_period_order',
                        'required': False, 'allowed_metric_ref_sets': windows}
    return {'latest_period_end': latest, 'required_slots': list(REQUIRED), 'slots': slots}


PROFILES = {ACTIVE_PROFILE_VERSION: _research_profile_1_0}


def profile_for(session):
    builder = PROFILES.get(ACTIVE_PROFILE_VERSION)
    if builder is None:
        raise ContractError('RESEARCH_PROFILE_INCOMPLETE', stage='plan')
    return {'profile_version': ACTIVE_PROFILE_VERSION, **builder(session)}


def validate_profile(questions, session):
    profile = profile_for(session)
    seen, errors = set(), []
    for index, question in enumerate(questions):
        spec = profile['slots'][question.slot_id]
        path = '/questions/' + str(index)
        allowed = spec.get('allowed_metric_ref_sets', [spec.get('required_metric_refs', [])])
        if (question.slot_id in seen or question.topic != spec['topic']
                or question.goal_code != spec['goal_code']
                or sorted(question.required_metric_refs) not in [sorted(refs) for refs in allowed]):
            errors.append(issue('RESEARCH_SLOT_MISMATCH', path, target=question.slot_id,
                                allowed=spec.get('required_metric_refs'),
                                related_path='/research_profile/slots/' + question.slot_id))
        seen.add(question.slot_id)
    missing = sorted(set(REQUIRED) - seen)
    if missing:
        errors.append(issue('RESEARCH_PROFILE_INCOMPLETE', '/questions', allowed=missing,
                            related_path='/research_profile/required_slots'))
    if errors:
        raise ContractError(errors[0]['code'], issues=errors, stage='plan')


def controlled_plan(session, *, optional=True):
    """Deterministic synthetic fixture, never substituted for a model choice."""
    profile = profile_for(session)
    questions = []
    order = [*REQUIRED, *(['history', 'growth_direction', 'cashflow_relation'] if optional else [])]
    for slot in order:
        spec = profile['slots'][slot]
        refs = spec.get('required_metric_refs')
        if refs is None:
            if not spec['allowed_metric_ref_sets']:
                continue
            refs = spec['allowed_metric_ref_sets'][-1]
        questions.append({'question_id': 'q_' + slot, 'slot_id': slot,
                          'topic': spec['topic'], 'goal_code': spec['goal_code'],
                          'required_metric_refs': refs})
    return {'schema_version': 'research-plan-selection.2.8',
            'binding': session.context.binding.model_dump(mode='json'), 'questions': questions,
            'tool_choices': [{'intent_id': 'context', 'question_ids': [q['question_id'] for q in questions],
                              'tool': 'financial_context'}],
            'stop_conditions': ['required_evidence_collected', 'remaining_budget_insufficient']}
