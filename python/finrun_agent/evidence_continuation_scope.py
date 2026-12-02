"""Continuation-specific atomic quota enforcement."""
from decimal import Decimal
from .evidence_acceptance import Scope as BaseScope, fee
from .evidence_research_experimental import ResearchError

class Scope(BaseScope):
    def reserve(self, run_id, send_number, wire_bytes):
        if type(send_number) is not int or not 1 <= send_number <= 6 or type(wire_bytes) is not int or not 0 < wire_bytes <= 524288:
            raise ResearchError('INVALID_SEND_ADMISSION')
        nonce = run_id + ':' + str(send_number)
        with self.store.locked():
            state, manifest = self.store.load(), self.store.manifest()
            if state['pending'] or state.get('halted'):
                raise ResearchError('SCOPE_UNKNOWN_OR_HALTED')
            if run_id not in manifest['run_ids'] or nonce in state['reservations']:
                raise ResearchError('SCOPE_REPLAY_OR_RUN_MISMATCH')
            if state['ledger']['sends'] >= manifest['limits']['sends'] or send_number > 6:
                raise ResearchError('SCOPE_SEND_LIMIT')
            # Reserve uncached peak cost using a conservative byte-based bound,
            # separately from actual tokenizer-based INPUT admission.
            reserve_cost = fee(max(24000, wire_bytes + 4096), 4096)
            if Decimal(state['actual_cost_usd']) + reserve_cost > Decimal(manifest['allowance_usd']):
                raise ResearchError('SCOPE_MONEY_LIMIT')
            state['ledger']['sends'] += 1
            state['reservations'][nonce] = {'wire_bytes': wire_bytes, 'reserved_usd': str(reserve_cost), 'status': 'pending'}
            state['pending'] = nonce
            self.store.append(state, 'reserve_paid_send')
        return nonce

