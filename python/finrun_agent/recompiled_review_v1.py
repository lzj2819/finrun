"""Prepare source-bound reviewer packets from explicitly migrated live drafts."""
import copy
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
from .evidence_research_experimental import canonical, digest, ResearchError
from .evidence_run_store import RunStore
from .evidence_bc_candidate_projection_v2 import project_request
from .evidence_bc_candidate_adapter_v2 import capture, OfficialOfflineCounter
from .evidence_draft_compiler_v2 import migrate_legacy_draft
from .evidence_mda_alias_projection import encode_refs, expand_refs
from .evidence_workflow_v4 import VERSION as WORKFLOW_VERSION
from .evidence_terminology_checks_v1 import margin_label_flags

VERSION = 'recompiled-draft-review.1'
PARENT_SCOPE = 'evidence-current-mda-bc-corrected-20261103-r3'
PARENT_PACK = ROOT / 'artifacts/validation/financial-evidence-bc-corrected-approval-20261103-r3'
PARENT_HASH = '55b92f38c2e346f4981607c0d0cfe337261312ca5af41a3f148b9431fbd6a168'
SCOPE_ID = 'evidence-recompiled-draft-review-20261103-r1'


def load(path):
    return json.loads(path.read_bytes())


def sha(data):
    return hashlib.sha256(data).hexdigest()


BINDING_SUFFIX = (' Row override b means source_period_binding and indexes evidence.period_binding_dictionary; '
    'dictionary rows follow evidence.period_binding_fields, and the default object remains literal. '
    'For every row supported_periods equals the selected binding periods.')

def unpack_period_bindings(projected):
    check = copy.deepcopy(projected)
    evidence = check['payload']['evidence']
    if 'period_binding_dictionary' not in evidence: return check
    fields = evidence.pop('period_binding_fields')
    d = [dict(zip(fields, values)) for values in evidence.pop('period_binding_dictionary')]
    for row in evidence['rows']:
        if 'b' in row[2]: row[2]['source_period_binding'] = row[2].pop('b')
        if isinstance(row[2].get('source_period_binding'), int): row[2]['source_period_binding'] = d[row[2]['source_period_binding']]
        binding = row[2].get('source_period_binding', evidence['defaults']['source_period_binding'])
        if binding['periods'] != evidence['defaults']['supported_periods']: row[2]['supported_periods'] = binding['periods']
    if not check['payload']['evidence_encoding'].endswith(BINDING_SUFFIX): raise ResearchError('BINDING_ENCODING_MISMATCH')
    check['payload']['evidence_encoding'] = check['payload']['evidence_encoding'][:-len(BINDING_SUFFIX)]
    return check

def compact_period_bindings(projected):
    result = copy.deepcopy(projected)
    evidence = result['payload']['evidence']
    table = []
    for row in evidence['rows']:
        binding = row[2].get('source_period_binding')
        if binding is not None:
            if binding not in table: table.append(copy.deepcopy(binding))
            row[2]['source_period_binding'] = table.index(binding)
    if table:
        for row in evidence['rows']:
            binding = row[2].get('source_period_binding', evidence['defaults'].get('source_period_binding'))
            binding = table[binding] if isinstance(binding, int) else binding
            periods = row[2].get('supported_periods', evidence['defaults'].get('supported_periods'))
            if binding['periods'] != periods: raise ResearchError('PERIOD_BINDING_INCONSISTENT')
            row[2].pop('supported_periods', None)
        binding_fields = ['version', 'kind', 'status', 'periods', 'context_texts']
        if any(set(row) != set(binding_fields) for row in table): raise ResearchError('INVALID_PERIOD_BINDING')
        for row in evidence['rows']:
            if 'source_period_binding' in row[2]:
                if 'b' in row[2]: raise ResearchError('BINDING_KEY_COLLISION')
                row[2]['b'] = row[2].pop('source_period_binding')
        evidence['period_binding_fields'] = binding_fields
        evidence['period_binding_dictionary'] = [[row[k] for k in binding_fields] for row in table]
        result['payload']['evidence_encoding'] += BINDING_SUFFIX
        if unpack_period_bindings(result) != projected: raise ResearchError('LOSSY_PERIOD_BINDING_PACKING')
    return result


def packet(run_id, counter=None):
    import evidence_bc_fixed_runner_v3 as parent
    pack = parent.verify_pack(PARENT_PACK)
    if digest(pack) != PARENT_HASH:
        raise ResearchError('PARENT_PACK_CHANGED')
    home = ROOT / 'artifacts/acceptance' / PARENT_SCOPE
    if RunStore(home).manifest()['mode'] != 'live':
        raise ResearchError('PARENT_MUST_BE_LIVE')
    source = home / run_id
    store = RunStore(source)
    manifest, state = store.manifest(), store.load()
    if state['phase'] != 'stopped_invalid' or state['stop_reason'] != 'INVALID_UNKNOWN_SCOPE' or state['ledger']['sends'] != 2:
        raise ResearchError('PARENT_DRAFT_NOT_EXPECTED')
    if [t['role'] for t in state['trace']] != ['planner', 'analyst']:
        raise ResearchError('PARENT_TRACE_CHANGED')
    for number, trace in enumerate(state['trace'], 1):
        raw = load(source / 'provider' / f'{number}-raw-response.json')
        if (load(source / 'provider' / f'{number}-http-metadata.json')['status'] != 200 or
                raw['usage'] != trace['usage'] or
                sha((source / 'frozen-requests' / f'{number}-wire.json').read_bytes()) != trace['wire_sha256']):
            raise ResearchError('PARENT_PROVIDER_PROOF_CHANGED')
    original = load(source / 'frozen-requests/2-original.json')
    aliases = load(source / 'frozen-requests/2-aliases.json')
    if original != state['trace'][1]['request'] or aliases != state['trace'][1]['aliases']:
        raise ResearchError('PARENT_REQUEST_CHANGED')
    raw = (source / 'provider/2-raw-response.json').read_bytes()
    saved_path = ROOT / 'artifacts/validation/evidence-draft-v2-offline-20261103-r3' / (run_id + '.json')
    saved = load(saved_path)
    decisions = [note['decision'] for note in saved.get('context_notes', [])]
    indices = [(ROOT / row['path']).read_bytes() for row in manifest['indices']]
    alignment_path = ROOT / f"artifacts/validation/financial-evidence-parser-20261028-r5/{manifest['company']['ticker'].lower()}-alignment-v3.json"
    compiled = migrate_legacy_draft(raw, expected_raw_sha256=sha(raw), request=original,
        expected_request_sha256=digest(original), aliases=aliases, index_bytes=indices,
        alignment=load(alignment_path), context_note_decisions=decisions)
    if compiled != saved:
        raise ResearchError('MIGRATION_ARTIFACT_CHANGED')
    evidence = {aliases[a]: copy.deepcopy(e) for a, e in compiled['enriched_evidence'].items()}
    claims = copy.deepcopy(compiled['claims'])
    for claim in claims:
        claim['evidence_refs'] = expand_refs(claim['evidence_refs'], aliases)
    notes = []
    for entry in compiled.get('context_notes', []):
        claim = entry['original_claim']
        notes.append({'claim_id': claim['claim_id'], 'text_zh': claim['text_zh'],
                      'evidence_refs': expand_refs(claim['evidence_refs'], aliases),
                      'limitations': claim['limitations'], 'classification': entry['classification']})
    excluded = []
    for entry in compiled['excluded_notes']:
        claim = entry['claim']
        excluded.append({'claim_id': claim['claim_id'], 'text_zh': claim['text_zh'],
                         'evidence_refs': expand_refs(claim['evidence_refs'], aliases),
                         'limitations': claim['limitations'], 'classification': entry['reason']})
    request = {'version': WORKFLOW_VERSION, 'role': 'reviewer', 'operation_version': VERSION,
        'frozen': manifest['frozen'], 'payload': {
            'facts': manifest['facts'], 'calculations': manifest['calculations'],
            'documents': manifest['documents'], 'comparability': manifest['comparability'],
            'claims': claims, 'questions': original['payload']['questions'], 'evidence': evidence,
            'context_notes': notes, 'excluded_notes': excluded,
            'terminology_flags': margin_label_flags(claims, evidence),
            'review_policy': 'Scope and periods are program-derived source metadata, not confidence. '
                'Unverified reasons may reference known numerical context. Check all important changes, '
                'company attribution versus synthesis, opposing factors, uncertainty and omissions. '
                'Notes retain background/forward disclosures and must be checked for erroneous exclusion. '
                'Annual narrative context is not proof of table column/units/footnote alignment. '
                'Return pass only if all retained claims are supported or correctly unverified and terminology_flags is empty; otherwise revise.'}}
    projected, mapping = project_request(request)
    for key in ('context_notes', 'excluded_notes'):
        for note in projected['payload'][key]:
            note['evidence_refs'] = encode_refs(note['evidence_refs'], mapping)
    projected = compact_period_bindings(projected)
    wire, measurement = capture('reviewer', projected, counter or OfficialOfflineCounter())
    source_paths = [PARENT_PACK / 'pack.json', PARENT_PACK / 'seal.json', saved_path, alignment_path,
                    source / 'manifest.json', source / 'anchor.json', source / 'supervisor-end.json',
                    home / 'manifest.json', home / 'anchor.json']
    source_paths += list((source / 'events').glob('*.json'))
    source_paths += list((source / 'provider').glob('*.json'))
    source_paths += list((source / 'frozen-requests').glob('*.json'))
    return {'run_id': run_id, 'company': manifest['company'], 'manifest': manifest,
            'parent_scope_id': PARENT_SCOPE, 'parent_journal_head': store.records()[-1]['sha256'],
            'parent_raw_sha256': sha(raw), 'parent_request_sha256': digest(original),
            'inherited_ledger': state['ledger'], 'source_workflow': VERSION,
            'compilation_sha256': digest(compiled), 'compilation': compiled,
            'claims': claims, 'evidence': evidence, 'questions': original['payload']['questions'],
            'request': request, 'projected': projected, 'aliases': mapping,
            'wire_hex': wire.hex(), 'wire_sha256': sha(wire), 'measurement': measurement,
            'source_files': [{'path': p.relative_to(ROOT).as_posix(), 'sha256': sha(p.read_bytes())}
                             for p in sorted(set(source_paths))]}
