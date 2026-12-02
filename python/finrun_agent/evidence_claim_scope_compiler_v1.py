"""Independent offline source-scope compiler; never mutates frozen inputs."""
import copy
import hashlib
import json
from decimal import Decimal
from pathlib import Path
from .evidence_research_experimental import ResearchError, digest, validate_claims
from .evidence_bc_candidate_workflow_v2 import validate_numeric_templates, numeric_claim_templates

VERSION = 'evidence-claim-scope-compiler.1'


def _derive(claim, facts, calculations, evidence, alignment_rows=None):
    refs = claim['fact_refs']
    crefs = claim['calculation_refs']
    if any(r not in facts for r in refs) or any(r not in calculations for r in crefs) or any(r not in evidence for r in claim['evidence_refs']):
        raise ResearchError('UNKNOWN_REFERENCE')
    inputs = [facts[r] for r in refs]
    for ref in crefs:
        calc = calculations[ref]
        periods = set(calc.get('periods', []))
        dependencies = calc.get('dependencies')
        if not alignment_rows or not isinstance(dependencies, list) or not periods:
            raise ResearchError('CALCULATION_INPUTS_UNAVAILABLE')
        matched_periods = []
        for dependency in dependencies:
            if not isinstance(dependency, str) or not dependency.startswith('alignment:'):
                raise ResearchError('CALCULATION_INPUTS_UNAVAILABLE')
            row_hash = dependency.removeprefix('alignment:')
            row = alignment_rows.get(row_hash)
            if not row or digest(row) != row_hash or row.get('status') != 'aligned' or row.get('field') != calc.get('field'):
                raise ResearchError('CALCULATION_DEPENDENCY_MISMATCH')
            matches = [f for f in facts.values() if f.get('field') == row['field'] and f.get('period_end') == row['period_end']]
            if len(matches) != 1:
                raise ResearchError('CALCULATION_DEPENDENCY_MISMATCH')
            fact = matches[0]
            keys = ('document_sha256', 'source_row_sha256', 'period_start', 'period_end', 'unit', 'inline_matches')
            if (fact.get('validated') is not True or fact.get('alignment') != 'aligned' or
                    fact.get('periods') != [row['period_end']] or
                    any(fact.get(key) != row.get(key) for key in keys) or
                    Decimal(str(fact.get('value', fact.get('value_decimal')))) != Decimal(str(row['value_decimal']))):
                raise ResearchError('CALCULATION_DEPENDENCY_MISMATCH')
            inputs.append(fact)
            matched_periods.append(row['period_end'])
        if len(matched_periods) != len(periods) or set(matched_periods) != periods:
            raise ResearchError('CALCULATION_INPUTS_UNAVAILABLE')
    if inputs:
        aligned = all(f.get('alignment') == 'aligned' for f in inputs)
        return ('filing', 'all_numeric_inputs_aligned') if aligned else ('independent_source', 'unaligned_numeric_input')
    supported = {p for r in claim['evidence_refs'] for p in evidence[r].get('supported_periods', [])}
    if claim['periods'] and set(claim['periods']).issubset(supported):
        return 'filing', 'evidence_supports_all_claim_periods'
    if claim['type'] == 'unverified':
        return 'unknown', 'source_period_unknown_or_absent'
    raise ResearchError('SOURCE_SCOPE_UNDETERMINED')


def _compile(claims, facts, calculations, evidence, version, alignment_rows, allow_numeric=False):
    if version != VERSION:
        raise ResearchError('COMPILER_VERSION_MISMATCH')
    result = []
    for claim in claims:
        if not allow_numeric and claim.get('type') == 'numeric_fact':
            raise ResearchError('MODEL_NUMERIC_CLAIM_FORBIDDEN')
        if 'scope' in claim:
            raise ResearchError('MODEL_SCOPE_FORBIDDEN')
        row = copy.deepcopy(claim)
        row['scope'], _ = _derive(row, facts, calculations, evidence, alignment_rows)
        result.append(row)
    return result


def compile_draft(claims, facts, calculations, evidence, version=VERSION, *,
                  alignment_rows=None, questions=None, allowed_periods=None, comparability=None, templates=None):
    """New model grammar: scope/numeric claims are owned by the program."""
    if version != VERSION:
        raise ResearchError('COMPILER_VERSION_MISMATCH')
    if any(value is None for value in (alignment_rows, questions, allowed_periods, comparability, templates)):
        raise ResearchError('COMPILER_CONTEXT_REQUIRED')
    import jsonschema
    schema = json.loads((Path(__file__).resolve().parents[2] / 'contracts/financial-evidence-model-draft.v1.schema.json').read_bytes())
    jsonschema.Draft202012Validator(schema).validate({'action': 'submit', 'claims': claims})
    checked = _compile(claims, facts, calculations, evidence, version, alignment_rows)
    combined = copy.deepcopy(templates) + checked
    return validate_compiled(combined, facts, calculations, evidence, questions, allowed_periods, templates, comparability)


def migrate_legacy_draft(raw_response_bytes, facts, calculations, evidence, parent_hashes, version=VERSION, *, alignment_rows=None):
    if version != VERSION:
        raise ResearchError('COMPILER_VERSION_MISMATCH')
    if parent_hashes.get('fact_snapshot_hash') != digest(facts) or parent_hashes.get('calculation_snapshot_hash') != digest(calculations):
        raise ResearchError('COMPILER_INPUT_BINDING_MISMATCH')
    raw = json.loads(raw_response_bytes)
    if (raw.get('model') not in {'deepseek-flash', 'DeepSeek-V4.1-Flash-1017'} or
            len(raw.get('choices', [])) != 1 or raw['choices'][0].get('finish_reason') != 'stop' or
            raw['choices'][0]['message'].get('tool_calls')):
        raise ResearchError('INVALID_PROVIDER_DRAFT')
    reply = json.loads(raw['choices'][0]['message']['content'])
    if set(reply) != {'action', 'claims'} or reply['action'] != 'submit':
        raise ResearchError('INVALID_ANALYST')
    changes = []
    draft = []
    for claim in reply['claims']:
        row = copy.deepcopy(claim)
        original = row.pop('scope')
        if original not in ('filing', 'independent_source', 'unknown'):
            raise ResearchError('INVALID_SCOPE')
        scope, reason = _derive(row, facts, calculations, evidence, alignment_rows)
        changes.append({'claim_id': row['claim_id'], 'original_scope': original, 'compiled_scope': scope, 'reason': reason})
        draft.append(row)
    compiled = _compile(draft, facts, calculations, evidence, version, alignment_rows, allow_numeric=True)
    return {'compiler_version': version, 'raw_response_sha256': hashlib.sha256(raw_response_bytes).hexdigest(),
            'parent_hashes': copy.deepcopy(parent_hashes), 'claims_sha256': digest(compiled), 'scope_derivations': changes, 'claims': compiled}


def validate_compiled(claims, facts, calculations, evidence, questions, allowed_periods, templates, comparability):
    expected_templates = numeric_claim_templates(facts, calculations, dict(enumerate(sorted(allowed_periods))))
    if templates != expected_templates:
        raise ResearchError('NUMERIC_TEMPLATE_SOURCE_MISMATCH')
    validate_numeric_templates({'action': 'submit', 'claims': claims}, templates)
    checked = validate_claims(claims, facts, calculations, evidence, questions, allowed_periods)
    changed = {r['field'] for r in comparability.get('items', []) if r['state'] in {'changed_comparative', 'definition_or_unit_changed'}}
    for c in checked:
        supported = {p for ref in c['evidence_refs'] for p in evidence[ref].get('supported_periods', [])}
        if c['type'] in {'company_explanation', 'cross_evidence_synthesis'} and (not c['periods'] or not set(c['periods']).issubset(supported)):
            raise ResearchError('UNSUPPORTED_EVIDENCE_PERIOD')
        affected = {facts[r].get('field') for r in c['fact_refs']} | {calculations[r].get('field') for r in c['calculation_refs']}
        if affected & changed and not c['conflicts']:
            raise ResearchError('COMPARATIVE_CONFLICT_MUST_BE_DISCLOSED')
    return checked
