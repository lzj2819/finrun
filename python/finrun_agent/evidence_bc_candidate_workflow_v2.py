"""Offline candidate workflow with explicit B corpus and numeric grammar."""
import copy, hashlib, os, time
from .evidence_acceptance import ACCEPTANCE_VERSION
from .evidence_terminology_checks_v1 import margin_label_flags
from .evidence_workflow_v4 import EvidenceWorkflow, BOUNDARY, VERSION
from .evidence_research_experimental import canonical, digest, ResearchError, NUMBER
from .evidence_bc_candidate_adapter_v2 import PROMPTS, capture, decode, CANDIDATE_PROMPT_VERSION
CANDIDATE_VERSION = "evidence-bc-offline-candidate.2"

FIELDS = (("revenue", "营业收入"), ("parent_net_profit", "归母净利润"),
          ("operating_cash_flow", "经营活动现金流"))

def numeric_claim_templates(facts, calculations, document_periods):
    periods = sorted(set(document_periods.values()))
    if len(periods) != 2:
        raise ResearchError('NUMERIC_TEMPLATE_INPUT_UNAVAILABLE')
    result = []
    for field, label in FIELDS:
        refs = []
        for period in periods:
            matches = [key for key, value in facts.items() if value.get('field') == field
                       and value.get('periods') == [period] and value.get('validated') is True
                       and value.get('value', value.get('value_decimal')) is not None]
            if len(matches) != 1:
                raise ResearchError('NUMERIC_TEMPLATE_INPUT_UNAVAILABLE')
            refs.append(matches[0])
        matching = [key for key, value in calculations.items() if value.get('field') == field
                    and set(value.get('periods', [])) == set(periods) and value.get('validated') is True
                    and value.get('value_decimal', value.get('value')) is not None]
        if len(matching) != 1:
            raise ResearchError('NUMERIC_TEMPLATE_INPUT_UNAVAILABLE')
        calc = matching[0]
        scope = 'filing' if all(facts[ref].get('alignment') == 'aligned' for ref in refs) else 'independent_source'
        result.append({'claim_id': 'numeric_' + field, 'text_zh': label + '由{{fact:' + refs[0] + '}}变为{{fact:' + refs[1] + '}}，同比{{calculation:' + calc + '}}。',
                       'type': 'numeric_fact', 'fact_refs': refs, 'calculation_refs': [calc], 'evidence_refs': [],
                       'question_refs': ['base_' + field], 'periods': periods, 'limitations': [], 'conflicts': [], 'scope': scope})
    return result

def validate_numeric_templates(reply, templates):
    if not isinstance(reply, dict) or reply.get('action') != 'submit':
        return
    claims = reply.get('claims')
    if not isinstance(claims, list):
        raise ResearchError('BASE_NUMERIC_TEMPLATE_MISMATCH')
    if any(not isinstance(claim, dict) for claim in claims):
        raise ResearchError('BASE_NUMERIC_TEMPLATE_MISMATCH')
    allowed_numeric_ids = {template['claim_id'] for template in templates}
    if any(claim.get('type') == 'numeric_fact' and claim.get('claim_id') not in allowed_numeric_ids for claim in claims):
        raise ResearchError('UNEXPECTED_NUMERIC_CLAIM')
    for template in templates:
        matched = [claim for claim in claims if isinstance(claim, dict) and claim.get('claim_id') == template['claim_id']]
        fields = ('text_zh', 'type', 'fact_refs', 'calculation_refs', 'evidence_refs', 'periods', 'scope')
        if len(matched) != 1 or any(matched[0].get(key) != template[key] for key in fields) or not set(template['question_refs']).issubset(matched[0].get('question_refs', [])):
            raise ResearchError('BASE_NUMERIC_TEMPLATE_MISMATCH')
    for claim in claims:
        for key in ('limitations', 'conflicts'):
            if any(NUMBER.search(text) for text in claim.get(key, [])):
                raise ResearchError('UNBOUND_ANNOTATION_NUMBER')

class AcceptanceWorkflow(EvidenceWorkflow):
    def __init__(self, store, factory, transport, scope, counter, projector, full_catalog=None):
        self.scope, self.counter_obj, self.projector, self.full_catalog = scope, counter, projector, full_catalog
        super().__init__(store, factory, transport)
        if self.manifest.get('candidate_version') != CANDIDATE_VERSION:
            raise ResearchError('CANDIDATE_VERSION_MISMATCH')
        if self.manifest.get('acceptance_version') != ACCEPTANCE_VERSION:
            raise ResearchError('ACCEPTANCE_VERSION_MISMATCH')

    def call_model(self, role, payload):
        is_b = self.manifest['run_id'].endswith('B_current_MDA')
        if is_b:
            allowed = self.retrieval.allowed
            catalog = self.retrieval.catalog()
            present = {(v['document_sha256'], v['block']['block_id']) for v in catalog.values()}
            if not self.state.get('b_prepared') or not allowed or not allowed <= self.retrieval.inner.read_ids or present != allowed:
                raise ResearchError('COMPLETE_MDA_NOT_PREPARED')
            if self.full_catalog is not None and self.full_catalog != catalog:
                raise ResearchError('COMPLETE_MDA_CATALOG_MISMATCH')
            self.full_catalog = catalog
        if self.full_catalog is not None and role in ('analyst', 'reviewer'):
            payload = {**payload, 'evidence': copy.deepcopy(self.full_catalog),
                       'evidence_scope': 'complete current MDA only; earlier annual numbers are program-bound'}
        if role == 'reviewer':
            payload = {**payload, 'terminology_flags': margin_label_flags(self.state['claims'], self.retrieval.catalog())}
        templates = numeric_claim_templates(self.facts, self.calculations, self.frozen['document_periods']) if role == 'analyst' else None
        ready = self.state.get('reply_ready')
        if ready:
            if ready['role'] != role:
                raise ResearchError('RECOVERY_ROLE_MISMATCH')
            if role == 'planner' and self.manifest['run_id'].endswith('B_current_MDA') and ready['reply'].get('operations') != []:
                raise ResearchError('COMPLETE_MDA_PLAN_MUST_BE_EMPTY')
            if is_b and role == 'analyst' and ready['reply'].get('action') == 'request_evidence':
                raise ResearchError('COMPLETE_MDA_REDUNDANT_REQUEST')
            if templates is not None:
                validate_numeric_templates(ready['reply'], templates)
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
        if is_b:
            request['system'] += ' 完整当前管理层讨论分析语料已读取，不得重复搜索或读取；规划 operations 必须为空，分析不得请求证据。'
            request['payload']['complete_current_mda_read'] = True
            request['payload']['operation_constraints']['allowed_operations'] = []
        if role == 'analyst':
            request['payload']['numeric_claim_templates'] = templates
        request['candidate_version'] = CANDIDATE_VERSION
        request['candidate_prompt_version'] = CANDIDATE_PROMPT_VERSION
        projected, aliases = self.projector(request)
        self.current_aliases = aliases
        wire, measurement = capture(role, projected, self.counter_obj)
        if not measurement['capacity_passed_locally']:
            archive = self.store.directory / 'capacity-failures'
            archive.mkdir(exist_ok=True)
            import uuid
            name = uuid.uuid4().hex
            with (archive / (name + '-wire.bin')).open('xb') as stream:
                stream.write(wire); stream.flush(); os.fsync(stream.fileno())
            failure = {'transmitted': False, 'measurement': measurement, 'role': role, 'wire_sha256': hashlib.sha256(wire).hexdigest(), 'wire_file': name + '-wire.bin', 'request': request, 'projected': projected, 'aliases': aliases}
            with (archive / (name + '.json')).open('xb') as stream:
                stream.write(canonical(failure)); stream.flush(); os.fsync(stream.fileno())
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
        if is_b and role == 'analyst' and reply.get('action') == 'request_evidence':
            raise ResearchError('COMPLETE_MDA_REDUNDANT_REQUEST')
        if templates is not None:
            validate_numeric_templates(reply, templates)
        return copy.deepcopy(reply)

    def execute(self, values):
        if self.manifest['run_id'].endswith('B_current_MDA') and values:
            raise ResearchError('COMPLETE_MDA_REDUNDANT_REQUEST')
        return super().execute(values)

    def validate_review(self, reply):
        result = super().validate_review(reply)
        if reply['decision'] == 'pass' and margin_label_flags(self.state['claims'], self.retrieval.catalog()):
            raise ResearchError('REVIEW_MARGIN_LABEL_UNRESOLVED')
        return result
