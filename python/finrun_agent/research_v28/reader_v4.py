"""Reading 4.0: typed claims and hash-bound source metadata over reader3.

Narrative order and financial calculations remain unchanged. This layer only
adds verifiable claim/evidence structure; it never invents missing provenance.
"""
from copy import deepcopy

from ..model import AgentError
from ..research_validation import document_hash
from . import reader_v3

VERSION = 'research-reading.4.0'
POLICY = 'reading-policy.4.0'
CLAIM_TYPES = {'fact', 'relation', 'interpretation', 'context', 'limitation'}
FIELD_KEYS = ('field', 'source_field', 'source_label', 'source_ref', 'period_end', 'period_start',
              'basis', 'scope', 'currency', 'unit', 'standard', 'definition')


def _claim_type(claim, blocks):
    if claim['location'] == 'position_context':
        return 'context'
    if claim['location'] == 'interpretation':
        return 'interpretation'
    selected = [blocks[bid] for bid in claim['block_ids']]
    if any(b['predicate'] in ('missing_dependency', 'comparison_unavailable', 'relation_unavailable') for b in selected):
        return 'limitation'
    if any(b['predicate'].startswith(('period_', 'growth_', 'cashflow_')) or 'relation' in b for b in selected):
        return 'relation'
    return 'fact'


def _source_fields(item):
    rows = []
    for raw in item.get('source_contexts', {}).values():
        value = dict(raw)
        nested = value.pop('context', None)
        if isinstance(nested, dict):
            value = {**nested, **value}
        rows.append({key: value.get(key) for key in FIELD_KEYS if key in value})
    return sorted(rows, key=lambda row: tuple(str(row.get(key) or '') for key in ('source_ref', 'field', 'period_end')))


def _complete_source(fields, records, refs):
    if not fields or not refs or len(records) != len(refs):
        return False
    if any(not row.get('source_field') or not row.get('source_ref') for row in fields):
        return False
    for ref, record in zip(refs, records):
        request = record.get('request', {})
        if (record.get('sha256') != ref or not record.get('provider') or not record.get('kind')
                or request.get('method') not in ('GET', 'POST') or not str(request.get('url', '')).startswith('https://')
                or not record.get('started_at') or not record.get('finished_at')
                or type(record.get('http_status')) is not int or not 200 <= record['http_status'] < 300
                or type(record.get('bytes')) is not int or record['bytes'] < 0):
            return False
    return True


def _enrich_claims(result, report):
    blocks = {b['block_id']: b for b in result['blocks']}
    statements = {s['statement_id']: s for s in report['research']['analyst']['statements']}
    for claim in result['reader']['claims']:
        claim['claim_type'] = _claim_type(claim, blocks)
        claim['derivation'] = ('position_series' if claim['location'] == 'position_context'
                               else 'interpreter_relation' if claim['location'] == 'interpretation' else 'statement')
        ids = {fid for bid in claim['block_ids'] for fid in blocks[bid]['fact_ids']}
        ids |= {fid for sid in claim['source_statement_ids'] if sid in statements for fid in statements[sid]['fact_ids']}
        claim['fact_ids'] = sorted(ids)
        if claim['location'] == 'interpretation':
            matches = [item for item in report['research'].get('interpreter', {}).get('items', [])
                       if claim['text'] == item['observation'] or
                       item.get('hypothesis') and claim['text'] == item['observation'] + ' 假设（待核实）：' + item['hypothesis']]
            if len(matches) != 1:
                raise AgentError('RESEARCH_READING_MISMATCH')
            item = matches[0]
            claim['text'] = item['observation']
            if item.get('hypothesis'):
                claim['hypothesis'] = item['hypothesis']


def _enrich_evidence(result, report):
    registry = report.get('source_registry', {})
    claims_by_fact = {}
    for claim in result['reader']['claims']:
        for fid in claim['fact_ids']:
            claims_by_fact.setdefault(fid, []).append(claim['claim_id'])
    facts = {f['fact_id']: f for f in report['research']['analyst']['facts']}
    entries = []
    for evidence in result['reader']['evidence']:
        item = result['evidence_index'][evidence['fact_id']]
        fields = _source_fields(item)
        refs = sorted({row['source_ref'] for row in fields if row.get('source_ref')})
        records = [deepcopy(registry[ref]) for ref in refs if isinstance(registry.get(ref), dict)]
        status = ('not_applicable' if evidence['raw_value'] is None
                  else 'complete' if _complete_source(fields, records, refs) else 'incomplete')
        evidence['source_status'] = status
        evidence['source_fields'] = fields
        evidence['source_records'] = records
        source = '已保存在线财务字段' if report['source_mode'] == 'online' else '样例财务字段'
        providers = sorted({r.get('provider') for r in records if r.get('provider')})
        urls = sorted({r.get('request', {}).get('url') for r in records if r.get('request', {}).get('url')})
        if providers:
            source += '；' + '、'.join(providers)
        if urls:
            source += '；' + '、'.join(urls)
        if status == 'incomplete':
            source += '；来源身份不完整'
        evidence['source'] = source
        entries.append({'anchor': evidence['anchor'], 'fact_id': evidence['fact_id'],
                        'fact_hash': document_hash(facts[evidence['fact_id']]), 'source_refs': refs,
                        'source_status': status, 'claim_ids': sorted(set(claims_by_fact.get(evidence['fact_id'], [])))})
    manifest = {'schema_version': 'research-evidence-manifest.1',
                'source_registry_hash': document_hash(registry), 'entries': entries}
    manifest['manifest_hash'] = document_hash(manifest)
    result['evidence_manifest'] = manifest


def build_reader(report, *, semantics=None):
    result = reader_v3.build_reader(report, semantics=semantics)
    result.pop('content_hash')
    result['schema_version'] = VERSION
    result['policy_version'] = POLICY
    _enrich_claims(result, report)
    _enrich_evidence(result, report)
    reader_v3.assert_no_floats(result)
    result['content_hash'] = document_hash(result)
    return result


def validate_reader(report, reading, *, semantics=None):
    if reading != build_reader(report, semantics=semantics):
        raise AgentError('RESEARCH_READING_MISMATCH')
    return reading


def reader_markdown(report, reading):
    return reader_v3.markdown(reading['reader'])
