"""Offline candidate workflow with explicit B corpus and numeric grammar."""
import copy, hashlib, os, time
from .evidence_acceptance import ACCEPTANCE_VERSION
from .evidence_workflow_v4 import EvidenceWorkflow, BOUNDARY, VERSION
from .evidence_research_experimental import canonical, digest, ResearchError
from .evidence_bc_candidate_adapter import PROMPTS, capture, decode, CANDIDATE_PROMPT_VERSION
CANDIDATE_VERSION = "evidence-bc-offline-candidate.1"

class AcceptanceWorkflow(EvidenceWorkflow):
    def __init__(self, store, factory, transport, scope, counter, projector, full_catalog=None):
        self.scope, self.counter_obj, self.projector, self.full_catalog = scope, counter, projector, full_catalog
        super().__init__(store, factory, transport)
        if self.manifest.get('candidate_version') != CANDIDATE_VERSION:
            raise ResearchError('CANDIDATE_VERSION_MISMATCH')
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
            if role == 'planner' and self.manifest['run_id'].endswith('B_current_MDA') and ready['reply'].get('operations') != []:
                raise ResearchError('COMPLETE_MDA_PLAN_MUST_BE_EMPTY')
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
        if self.manifest['run_id'].endswith('B_current_MDA') and role == 'planner':
            request['system'] += ' 完整当前管理层讨论分析语料已读取，初始计划 operations 必须为空数组；不得重复搜索或读取。'
            request['payload']['complete_current_mda_read'] = True
            request['payload']['operation_constraints']['allowed_operations'] = []
        request['candidate_version'] = CANDIDATE_VERSION
        request['candidate_prompt_version'] = CANDIDATE_PROMPT_VERSION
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
        if role == 'planner' and self.manifest['run_id'].endswith('B_current_MDA') and reply.get('operations') != []:
            raise ResearchError('COMPLETE_MDA_PLAN_MUST_BE_EMPTY')
        return copy.deepcopy(reply)
