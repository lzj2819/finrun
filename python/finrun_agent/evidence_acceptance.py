"""Isolated acceptance workflow with durable scope admission; production untouched."""
import copy
from decimal import Decimal
import hashlib
import json
import os
import time

from .evidence_run_store import RunStore
from .evidence_workflow_v4 import EvidenceWorkflow, PROMPTS, BOUNDARY, VERSION
from .evidence_research_experimental import canonical, digest, ResearchError
from .evidence_role_adapter import capture, decode
from .model import strict_object

ACCEPTANCE_VERSION = 'evidence-mda-acceptance.1'


def fee(input_tokens, output_tokens):
    return (Decimal(input_tokens) * Decimal('0.30') + Decimal(output_tokens) * Decimal('1.20')) / Decimal(1000000)


class Scope:
    def __init__(self, directory):
        self.store = RunStore(directory)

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
            if state['ledger']['sends'] >= 24 or send_number > 6:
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

    def settle(self, nonce, usage):
        with self.store.locked():
            state = self.store.load()
            if state['pending'] != nonce:
                raise ResearchError('SCOPE_PENDING_MISMATCH')
            inputs, outputs = usage.get('prompt_tokens'), usage.get('completion_tokens')
            if type(inputs) is not int or type(outputs) is not int or min(inputs, outputs) < 0:
                state['halted'] = True
                self.store.append(state, 'unknown_usage_not_refunded')
                raise ResearchError('PROVIDER_USAGE_UNKNOWN')
            cost = fee(inputs, outputs)
            reservation = state['reservations'][nonce]
            reservation.update(status='confirmed', usage=usage, estimated_actual_usd=str(cost))
            state['actual_cost_usd'] = str(Decimal(state['actual_cost_usd']) + cost)
            state['pending'] = None
            if inputs > 24000 or outputs > 4096 or cost > Decimal(reservation['reserved_usd']):
                state['halted'] = True
            self.store.append(state, 'provider_usage_confirmed')
            if state.get('halted'):
                raise ResearchError('PROVIDER_USAGE_EXCEEDED_APPROVED_ASSUMPTIONS')


class MdaRetrieval:
    """Restrict every model operation to the same frozen current-MDA corpus."""
    def __init__(self, inner, allowed):
        self.inner, self.allowed = inner, {tuple(x) for x in allowed}

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def _block(self, sha, block_id):
        if (sha, block_id) not in self.allowed:
            raise ResearchError('OUTSIDE_FROZEN_MDA')

    def read_context(self, sha, block_id, **kwargs):
        self._block(sha, block_id)
        return self.inner.read_context(sha, block_id, **kwargs)

    def get_table(self, sha, block_id, **kwargs):
        self._block(sha, block_id)
        return self.inner.get_table(sha, block_id, **kwargs)

    def read_section(self, sha, section, **kwargs):
        raise ResearchError('USE_FROZEN_MDA_BLOCKS_NOT_AMBIGUOUS_SECTION')

    def search_evidence(self, query, document_sha256=None, section=None, limit=5):
        if section != 'Item 7' or not any(sha == document_sha256 for sha, _ in self.allowed):
            raise ResearchError('OUTSIDE_FROZEN_MDA')
        found = self.inner.search_evidence(query, document_sha256=document_sha256, section='Item 7', limit=limit)
        if any((row['document_sha256'], row['block_id']) not in self.allowed for row in found):
            raise ResearchError('INDEX_SEARCH_SCOPE_MISMATCH')
        return found

    def catalog(self):
        # Neighbors may have crossed a range boundary in the physical read.
        # Such reads are logged but never enter either arm's model corpus.
        return {key: value for key, value in self.inner.catalog().items()
                if (value['document_sha256'], value['block']['block_id']) in self.allowed}

    def coverage(self):
        from finrun_data.sec_retrieval_v4 import item_number
        value = self.inner.coverage()
        value['sections'] = [row for row in value['sections'] if item_number(row['heading']) == '7' and
                             any(sha == row['document_sha256'] for sha, _ in self.allowed)]
        value['physical_range_fields'] = ['ordinal', 'read_blocks', 'total_blocks', 'status']
        value['sections'] = [[i, row['read_blocks'], row['total_blocks'], row['status']]
                             for i, row in enumerate(value['sections'])]
        value['read_blocks'] = len(self.allowed & self.inner.read_ids)
        value['unread_blocks'] = len(self.allowed - self.inner.read_ids)
        value['scope'] = 'Frozen current-MDA universe only; other chapters are out of scope, not reviewed. Full physical read log retained separately.'
        return value


class AcceptanceWorkflow(EvidenceWorkflow):
    def __init__(self, store, factory, transport, scope, counter, projector, full_catalog=None):
        self.scope, self.counter_obj, self.projector, self.full_catalog = scope, counter, projector, full_catalog
        super().__init__(store, factory, transport)
        if self.manifest.get('acceptance_version') != ACCEPTANCE_VERSION:
            raise ResearchError('ACCEPTANCE_VERSION_MISMATCH')

    def call_model(self, role, payload):
        if self.full_catalog is not None and role in ('analyst', 'reviewer'):
            payload = {**payload, 'evidence': copy.deepcopy(self.full_catalog),
                       'evidence_scope': 'complete current MDA only; earlier annual numbers are program-bound'}
        ready = self.state.get('reply_ready')
        if ready:
            if ready['role'] != role:
                raise ResearchError('RECOVERY_ROLE_MISMATCH')
            return copy.deepcopy(ready['reply'])
        ledger = self.state['ledger']
        if ledger['sends'] >= 6 or ledger['active_seconds'] >= 600:
            raise ResearchError('MODEL_BUDGET_EXHAUSTED')
        request = {'version': VERSION, 'role': role, 'system': PROMPTS[role], 'instruction_boundary': BOUNDARY,
                   'frozen': self.frozen, 'payload': {**payload, 'documents': self.manifest['documents'],
                   'comparability': self.manifest['comparability']}}
        request['payload']['operation_constraints'] = {
            'document_sha256': max(self.manifest['documents'], key=lambda d: d['report_period'])['raw_sha256'],
            'search_section': 'Item 7', 'allowed_operations': ['search', 'read_context', 'get_table'],
            'scope': 'Only current MDA explanations; two-period program numbers remain frozen. Other chapters and read_section are outside this acceptance tool scope.'}
        projected, aliases = self.projector(request)
        self.current_aliases = aliases
        wire, measurement = capture(role, projected, self.counter_obj)
        if not measurement['capacity_passed_locally']:
            raise ResearchError('EXACT_WIRE_OR_TOKEN_CAPACITY_EXCEEDED')
        number = ledger['sends'] + 1
        nonce = self.scope.reserve(self.manifest['run_id'], number, len(wire))
        ledger['sends'] = number
        archive = self.store.directory / 'frozen-requests'
        archive.mkdir(exist_ok=True)
        objects = {'original.json': canonical(request), 'projected.json': canonical(projected),
                   'aliases.json': canonical(aliases), 'wire.json': wire}
        for name, data in objects.items():
            with (archive / (str(number) + '-' + name)).open('xb') as stream:
                stream.write(data); stream.flush(); os.fsync(stream.fileno())
        self.state['pending'] = {'kind': 'model', 'role': role, 'scope_nonce': nonce,
                                'wire_sha256': hashlib.sha256(wire).hexdigest(), 'request_sha256': digest(request),
                                'projected_sha256': digest(projected), 'aliases_sha256': digest(aliases)}
        self.persist('reserve_acceptance_model')
        started = time.monotonic()
        try:
            # One invocation, no retries. Transport saves the raw reply before
            # parsing, including protocol failures, and never logs credentials.
            provider = self.transport(nonce, wire)
            self.scope.settle(nonce, provider.get('usage', {}))
            if provider.get('model') not in ('deepseek-flash', 'DeepSeek-V4.1-Flash-1017'):
                raise ResearchError('PROVIDER_MODEL_CHANGED')
            choices = provider.get('choices')
            if not isinstance(choices, list) or len(choices) != 1:
                raise ResearchError('PROVIDER_CHOICE_COUNT')
            choice = choices[0]
            reply = decode(role, choice['message']['content'], choice['finish_reason'], choice['message'].get('tool_calls'))
            from .evidence_acceptance_projection import expand_reply
            reply = expand_reply(reply, aliases)
        except Exception as exc:
            self.stop('ACCEPTANCE_SEND_OR_REPLY_FAILED:' + type(exc).__name__, 'stopped_unknown')
            raise ResearchError('ACCEPTANCE_SEND_OR_REPLY_FAILED') from None
        finally:
            ledger['active_seconds'] += time.monotonic() - started
        self.state['pending'] = None
        self.state['trace'].append({'role': role, 'request': copy.deepcopy(request), 'projected_request': projected,
                                   'wire_sha256': hashlib.sha256(wire).hexdigest(), 'measurement': measurement,
                                   'aliases': aliases,
                                   'reply': copy.deepcopy(reply), 'reply_sha256': digest(reply), 'scope_nonce': nonce,
                                   'provider_model_observed': provider['model'], 'usage': provider.get('usage')})
        self.state['reply_ready'] = {'role': role, 'reply': copy.deepcopy(reply)}
        self.persist('acceptance_reply_ready')
        return copy.deepcopy(reply)
