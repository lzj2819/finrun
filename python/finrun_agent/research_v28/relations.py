"""Two approved finite accounting relations over existing, verified results."""
from decimal import Decimal
from ..research_validation import document_hash

RULES = {'growth_direction_pair': 'growth-direction.1.0',
         'cashflow_profit_relation': 'cashflow-profit-relation.1.0'}


def period_signature(semantic):
    return sorted({(i['period_end'], i['period_start'] or '', i['basis'], i['fiscal_year'], i['stage'])
                   for i in semantic['intervals']})


def scope_signature(semantic):
    return sorted({(v['scope'], v['standard'], v['calendar'])
                   for v in semantic['source_contexts'].values()})


def relation_scope(goal, refs, facts, semantics, binding):
    """Never recompute a financial formula, guess a fiscal year, or replace a fact."""
    role_metrics = (('revenue_ttm_yoy', 'parent_net_profit_ttm_yoy') if goal == 'growth_direction_pair'
                    else ('cashflow_profit_gap', 'cashflow_profit_coverage'))
    by_metric = {r.split(':', 1)[1]: r for r in refs}
    if set(by_metric) != set(role_metrics) or len(refs) != 2:
        raise ValueError('Invalid program relation roles')
    ordered = [by_metric[m] for m in role_metrics]
    fs = [facts[r] for r in ordered]
    sem = [semantics[r] for r in ordered]
    reason = None
    if any(f['state'] != 'available' for f in fs):
        reason = 'relation_dependency_unknown'
    elif (fs[0]['period_end'] != fs[1]['period_end']
          or period_signature(sem[0]) != period_signature(sem[1])):
        reason = 'relation_period_mismatch'
    elif (not fs[0]['currency'] or fs[0]['currency'] != fs[1]['currency']
          or scope_signature(sem[0]) != scope_signature(sem[1])
          or any(v['scope'] != 'consolidated' for s in sem for v in s['source_contexts'].values())):
        reason = 'relation_scope_mismatch'
    elif goal == 'cashflow_profit_relation' and (
            set(sem[0]['dependencies']) != set(sem[1]['dependencies'])
            or {i['field'] for i in sem[0]['intervals']} != {'operating_cash_flow', 'net_profit'}
            or any(i['basis'] != 'year_to_date' or not i['period_start'] or not i['stage']
                   for item in sem for i in item['intervals'])):
        reason = 'relation_period_mismatch'
    if reason:
        predicate = 'relation_unavailable'
    elif goal == 'growth_direction_pair':
        def sign(f):
            v = Decimal(f['value_decimal'])
            return 'positive' if v > 0 else 'negative' if v < 0 else 'zero'
        predicate = 'growth_' + '_'.join(sign(f) for f in fs)
    else:
        gap = Decimal(fs[0]['value_decimal'])
        predicate = 'cashflow_' + ('above' if gap > 0 else 'below' if gap < 0 else 'equal') + '_profit'
    rule = RULES[goal]
    proof = {'rule': rule, 'roles': dict(zip(role_metrics, (f['fact_id'] for f in fs))),
             'semantic_hashes': [s['semantic_hash'] for s in sem],
             'periods': [list(period) for period in period_signature(sem[0])]}
    scope = {'scope_type': 'cross_metric_relation', 'relation': proof,
             'fact_ids': [f['fact_id'] for f in fs], 'allowed_predicates': [predicate],
             'comparison_state': 'incomparable' if reason else 'comparable', 'reason': reason}
    scope['scope_id'] = 'scope_' + document_hash({'binding': binding, 'refs': ordered, 'relation': proof})[:20]
    return scope
