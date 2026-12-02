import sys, uuid
from pathlib import Path
sys.path.insert(0, 'python')
from finrun_agent.evidence_continuation_scope import Scope
from finrun_agent.evidence_run_store import RunStore
from finrun_agent.evidence_research_experimental import ResearchError
base = Path('artifacts/validation/continuation-offline-quota-tests') / uuid.uuid4().hex
def state(cost):
    return {'ledger': {'sends': 0, 'tools': 0, 'searches': 0, 'reads': 0, 'active_seconds': 0}, 'pending': None, 'reservations': {}, 'actual_cost_usd': cost, 'halted': False}
ids = ['a', 'b', 'c', 'd']
s = RunStore(base / 'count')
s.create({'run_ids': ids, 'allowance_usd': '0.2861154', 'limits': {'sends': 22}}, state('0'))
scope = Scope(base / 'count')
for i in range(22):
    n = scope.reserve(ids[i // 6], i % 6 + 1, 100)
    scope.settle(n, {'prompt_tokens': 1, 'completion_tokens': 1})
try:
    scope.reserve('d', 5, 100)
    raise AssertionError('23rd allowed')
except ResearchError as e:
    assert str(e) == 'SCOPE_SEND_LIMIT', str(e)
assert s.load()['ledger']['sends'] == 22
s = RunStore(base / 'money')
s.create({'run_ids': ['a'], 'allowance_usd': '0.2861154', 'limits': {'sends': 22}}, state('0.2861154'))
try:
    Scope(base / 'money').reserve('a', 1, 100)
    raise AssertionError('overspend allowed')
except ResearchError as e:
    assert str(e) == 'SCOPE_MONEY_LIMIT', str(e)
print('PASS 22 admitted, 23rd blocked, money limit enforced; journals:', base)
