"""Offline v2 draft compilation. Results are candidates, never review decisions."""
import copy
import hashlib
import json
from pathlib import Path
import jsonschema
from finrun_data.source_period_context_v2 import resolve
from .evidence_research_experimental import ResearchError, digest, PLACEHOLDER, validate_claims
from .evidence_bc_candidate_workflow_v2 import numeric_claim_templates, validate_numeric_templates
from .evidence_mda_alias_projection import project_catalog
from .evidence_bc_candidate_adapter_v2 import decode
from .evidence_claim_scope_compiler_v1 import _derive

VERSION = 'evidence-draft-compiler.2'
NOTE_POLICY = {'version': 'legacy-context-note-policy.1', 'reason': '一般风险/未定位历史影响期间，不纳入本期变化归因', 'author': 'primary_agent_source_check_not_human_gold'}
ROOT = Path(__file__).resolve().parents[2]
SCHEMA = ROOT / 'contracts/financial-evidence-model-draft.v2.schema.json'


def _hash(data):
    return hashlib.sha256(data).hexdigest()


def _context(request, aliases, index_bytes, alignment):
    frozen, p = request['frozen'], request['payload']
    facts, calcs, catalog = p['facts'], p['calculations'], p['evidence']
    if frozen['fact_snapshot_hash'] != digest(facts) or frozen['calculation_snapshot_hash'] != digest(calcs):
        raise ResearchError('COMPILER_INPUT_BINDING_MISMATCH')
    if digest(alignment) != p['comparability']['alignment_sha256']:
        raise ResearchError('ALIGNMENT_SNAPSHOT_MISMATCH')
    if project_catalog(catalog)[1] != aliases:
        raise ResearchError('ALIAS_MISMATCH')
    rows = {digest(row): row for filing in alignment['filings'] for row in filing['results']}
    by_document = {}
    for raw in index_bytes:
        h = _hash(raw)
        if h not in frozen['index_hashes']:
            raise ResearchError('UNTRUSTED_INDEX')
        index = json.loads(raw)
        for block in index['blocks']:
            by_document[block['document_sha256']] = raw
    if set(map(_hash, index_bytes)) != set(frozen['index_hashes']):
        raise ResearchError('INCOMPLETE_INDEX_SET')
    enriched, proofs = {}, {}
    for alias, ref in aliases.items():
        item = copy.deepcopy(catalog[ref]); block = item['block']; raw = by_document.get(block['document_sha256'])
        if raw is None:
            raise ResearchError('UNKNOWN_DOCUMENT_INDEX')
        proof = resolve(raw, frozen['index_hashes'], p['documents'], ref)
        target = proof['target']
        if target['chunk_sha256'] != block['chunk_sha256'] or target['source_text'] != block['source_text'] or target['dom_locator'] != block['dom_locator']:
            raise ResearchError('EVIDENCE_INDEX_MISMATCH')
        if proof['kind'] == 'disclosure-only':
            periods = []
        else:
            periods = sorted(set(item.get('supported_periods', [])) | set(proof['period_candidates']))
        proof['original_source_period_binding'] = copy.deepcopy(item.get('source_period_binding'))
        proof['original_supported_periods'] = copy.deepcopy(item.get('supported_periods', []))
        item['supported_periods'] = periods
        item['source_period_binding'] = {'version': proof['version'], 'kind': proof['kind'],
            'status': 'resolved_candidate' if periods else 'unknown_or_disclosure_only', 'periods': periods,
            'context_texts': [c['source_text'] for c in proof['context'] if c['evidence_id'] != ref]}
        item['period_proof_v2'] = proof
        enriched[alias], proofs[alias] = item, proof
    return rows, enriched, proofs


def _compile(draft, request, aliases, index_bytes, alignment, prepared, numeric_question_refs=None):
    jsonschema.Draft202012Validator(json.loads(SCHEMA.read_bytes())).validate(draft)
    frozen, p = request['frozen'], request['payload']
    rows, evidence, proofs = prepared
    questions = {q['question_id']: q for q in p['questions']}
    allowed = set(frozen['document_periods'].values()) | {period for f in p['facts'].values() for period in f.get('periods', [])}
    templates = numeric_claim_templates(p['facts'], p['calculations'], frozen['document_periods'])
    compiled = copy.deepcopy(templates)
    if numeric_question_refs:
        for t in compiled:
            t['question_refs'] = copy.deepcopy(numeric_question_refs.get(t['claim_id'], t['question_refs']))
    excluded, metadata = [], []
    for row in draft['claims']:
        if PLACEHOLDER.search(row['text_zh']):
            raise ResearchError('MODEL_NUMERIC_PLACEHOLDER_FORBIDDEN')
        if any(r not in evidence for r in row['evidence_refs']):
            raise ResearchError('UNKNOWN_REFERENCE')
        if any(q not in questions for q in row['question_refs']):
            raise ResearchError('UNKNOWN_QUESTION_REFERENCE')
        kinds = [proofs[r]['kind'] for r in row['evidence_refs']]
        future = [k == 'disclosure-only' for k in kinds]
        if row['type'] != 'unverified' and any(future):
            if not all(future):
                raise ResearchError('MIXED_FORWARD_HISTORICAL_EVIDENCE')
            excluded.append({'claim': copy.deepcopy(row), 'reason': 'forward_looking_disclosure_not_historical_explanation'})
            continue
        periods_by_ref = {r: evidence[r]['supported_periods'] for r in row['evidence_refs']}
        if row['type'] == 'unverified':
            period_set = {period for q in row['question_refs'] for period in questions[q]['periods']}
            if not period_set.issubset(allowed):
                raise ResearchError('UNSUPPORTED_PLAN_PERIOD')
            scope = 'unknown'
        else:
            if not periods_by_ref or any(not v for v in periods_by_ref.values()):
                raise ResearchError('EVIDENCE_PERIOD_UNKNOWN:' + row['claim_id'] + ':' + ','.join(r for r,v in periods_by_ref.items() if not v))
            sets = [set(v) for v in periods_by_ref.values()]
            period_set = set.intersection(*sets) if row['type'] == 'company_explanation' else set.union(*sets)
            if not period_set:
                raise ResearchError('EMPTY_EVIDENCE_PERIOD_INTERSECTION')
            scope = 'filing'
        claim = {**copy.deepcopy(row), 'fact_refs': [], 'calculation_refs': [], 'periods': sorted(period_set), 'scope': scope}
        compiled.append(claim)
        metadata.append({'claim_id': row['claim_id'], 'source_periods_by_ref': periods_by_ref,
                         'period_rule': 'question_window' if scope == 'unknown' else ('intersection' if row['type'] == 'company_explanation' else 'union')})
    covered = {q for c in compiled for q in c['question_refs']}
    missing = set(questions) - covered
    excluded_questions = {q for note in excluded for q in note['claim']['question_refs']}
    if missing - excluded_questions:
        raise ResearchError('QUESTION_COVERAGE_INCOMPLETE')
    for i, q in enumerate(sorted(missing)):
        periods = set(questions[q]['periods'])
        if not periods.issubset(allowed): raise ResearchError('UNSUPPORTED_PLAN_PERIOD')
        compiled.append({'claim_id': 'program_gap_' + str(i), 'text_zh': '现有资料不足以验证该问题。', 'type': 'unverified',
                         'fact_refs': [], 'calculation_refs': [], 'evidence_refs': [], 'question_refs': [q],
                         'periods': sorted(periods), 'scope': 'unknown', 'limitations': ['资料不足，尚待核验。'], 'conflicts': []})
        metadata.append({'claim_id': 'program_gap_' + str(i), 'authorship': 'program', 'reason': 'question_coverage_gap'})
    validate_numeric_templates({'action': 'submit', 'claims': compiled}, templates)
    for t in compiled[:len(templates)]:
        _derive(t, p['facts'], p['calculations'], evidence, rows)
    validate_claims(compiled, p['facts'], p['calculations'], evidence, p['questions'], allowed)
    changed = {x['field'] for x in p['comparability'].get('items', []) if x['state'] in {'changed_comparative', 'definition_or_unit_changed'}}
    for c in compiled:
        affected = {p['facts'][r].get('field') for r in c['fact_refs']} | {p['calculations'][r].get('field') for r in c['calculation_refs']}
        if affected & changed and not c['conflicts']: raise ResearchError('COMPARATIVE_CONFLICT_MUST_BE_DISCLOSED')
    return {'version': VERSION, 'status': 'recompiled_candidate_not_reviewed_or_accepted', 'claims': compiled,
            'metadata': metadata, 'excluded_notes': excluded, 'enriched_evidence': evidence,
            'compiler_sha256': _hash(Path(__file__).read_bytes()), 'schema_sha256': _hash(SCHEMA.read_bytes()),
            'resolver_sha256': _hash((ROOT / 'python/finrun_data/source_period_context_v2.py').read_bytes()),
            'parent_hashes': copy.deepcopy(frozen), 'alignment_sha256': digest(alignment)}

def compile_draft(draft, request, aliases, index_bytes, alignment):
    return _compile(draft, request, aliases, index_bytes, alignment, _context(request, aliases, index_bytes, alignment))


def migrate_legacy_draft(raw_response_bytes, *, expected_raw_sha256, request, expected_request_sha256,
                         aliases, index_bytes, alignment, context_note_decisions=None):
    if _hash(raw_response_bytes) != expected_raw_sha256 or digest(request) != expected_request_sha256:
        raise ResearchError('PARENT_HASH_MISMATCH')
    raw = json.loads(raw_response_bytes)
    if (raw.get('model') not in {'deepseek-flash', 'DeepSeek-V4.1-Flash-1017'} or len(raw.get('choices', [])) != 1 or
        raw['choices'][0].get('finish_reason') != 'stop' or raw['choices'][0]['message'].get('tool_calls')):
        raise ResearchError('INVALID_PROVIDER_DRAFT')
    reply = decode('analyst', raw['choices'][0]['message']['content'], raw['choices'][0]['finish_reason'], raw['choices'][0]['message'].get('tool_calls'))
    if set(reply) != {'action', 'claims'} or reply['action'] != 'submit': raise ResearchError('INVALID_ANALYST')
    p, frozen = request['payload'], request['frozen']
    prepared = _context(request, aliases, index_bytes, alignment)
    rows, evidence, _ = prepared
    templates = numeric_claim_templates(p['facts'], p['calculations'], frozen['document_periods'])
    validate_numeric_templates(reply, templates)
    fields = ('claim_id','text_zh','type','evidence_refs','question_refs','limitations','conflicts')
    nonnumeric, context, nums, notes = [], [], {}, []
    decisions = context_note_decisions or []
    if not isinstance(decisions, list): raise ResearchError('INVALID_CONTEXT_NOTE_POLICY')
    by_id = {}
    for decision in decisions:
        if (not isinstance(decision, dict) or set(decision) != {'claim_id', 'expected_original_claim_sha256', 'reason', 'source_witness_hashes', 'author'} or
            decision['reason'] != NOTE_POLICY['reason'] or decision['author'] != NOTE_POLICY['author'] or
            not isinstance(decision['source_witness_hashes'], dict) or decision['claim_id'] in by_id):
            raise ResearchError('INVALID_CONTEXT_NOTE_POLICY')
        by_id[decision['claim_id']] = decision
    changed = {x['field'] for x in p['comparability'].get('items', []) if x['state'] in {'changed_comparative', 'definition_or_unit_changed'}}
    for claim in reply['claims']:
        if claim['scope'] not in ('filing','independent_source','unknown'): raise ResearchError('INVALID_SCOPE')
        if claim['fact_refs'] or claim['calculation_refs']:
            _derive(claim, p['facts'], p['calculations'], evidence, rows)
        elif any(r not in evidence for r in claim['evidence_refs']):
            raise ResearchError('UNKNOWN_REFERENCE')
        if claim['type'] == 'numeric_fact':
            if claim['claim_id'] in by_id: raise ResearchError('NUMERIC_CONTEXT_NOTE_FORBIDDEN')
            nums[claim['claim_id']] = claim['question_refs']
            continue
        if PLACEHOLDER.search(claim['text_zh']): raise ResearchError('LEGACY_NONNUMERIC_PLACEHOLDER')
        affected = {p['facts'][r].get('field') for r in claim['fact_refs']} | {p['calculations'][r].get('field') for r in claim['calculation_refs']}
        if affected & changed and not claim['conflicts']: raise ResearchError('COMPARATIVE_CONFLICT_MUST_BE_DISCLOSED')
        context.append({'claim_id': claim['claim_id'], 'fact_refs': copy.deepcopy(claim['fact_refs']),
                        'calculation_refs': copy.deepcopy(claim['calculation_refs']),
                        'original_scope': claim['scope'], 'original_periods': copy.deepcopy(claim['periods'])})
        if claim['claim_id'] in by_id:
            decision = by_id.pop(claim['claim_id'])
            witness = {ref: evidence[ref]['period_proof_v2']['target']['source_text_sha256'] for ref in claim['evidence_refs']}
            if not witness or decision['expected_original_claim_sha256'] != digest(claim) or decision['source_witness_hashes'] != witness:
                raise ResearchError('CONTEXT_NOTE_BINDING_MISMATCH')
            notes.append({'original_claim': copy.deepcopy(claim), 'decision': copy.deepcopy(decision),
                          'classification': NOTE_POLICY['reason'], 'reviewer_must_receive': True})
            continue
        nonnumeric.append({k:copy.deepcopy(claim[k]) for k in fields})
    if by_id: raise ResearchError('UNKNOWN_CONTEXT_NOTE_CLAIM')
    result = _compile({'action':'submit', 'claims':nonnumeric}, request, aliases, index_bytes, alignment, prepared, numeric_question_refs=nums)
    retained_questions = {q for c in result['claims'] if not c['claim_id'].startswith('program_gap_') for q in c['question_refs']}
    if any(not set(note['original_claim']['question_refs']).issubset(retained_questions) for note in notes):
        raise ResearchError('CONTEXT_NOTE_QUESTION_COVERAGE_LOST')
    result['context_notes'] = notes
    result['context_note_policy'] = copy.deepcopy(NOTE_POLICY)
    result['context_note_policy_sha256'] = digest(NOTE_POLICY)
    result['context_note_decisions_sha256'] = digest(decisions)
    original = {c['claim_id']: c for c in reply['claims']}
    for c in result['claims']:
        if c['claim_id'] in original and c['text_zh'] != original[c['claim_id']]['text_zh']:
            raise ResearchError('BODY_CHANGED')
    for excluded in result['excluded_notes']:
        excluded['original_claim'] = copy.deepcopy(original[excluded['claim']['claim_id']])
    result['metadata_changes'] = [{'claim_id': c['claim_id'], 'original_scope': original[c['claim_id']]['scope'], 'original_periods': original[c['claim_id']]['periods'], 'compiled_scope': c['scope'], 'compiled_periods': c['periods']} for c in result['claims'] if c['claim_id'] in original]
    result.update(raw_response_sha256=expected_raw_sha256, request_sha256=expected_request_sha256,
                  alias_sha256=digest(aliases), context_refs=context, body_unchanged=True,
                  source_document_hashes=[d['raw_sha256'] for d in p['documents']],
                  index_hashes=frozen['index_hashes'], parser_version=frozen['parser_version'])
    return result
