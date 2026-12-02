"""Lossless candidate packing for repeated table metadata."""
from copy import deepcopy
from .evidence_acceptance_projection import project_request as original_project

SUFFIX = (' Table structures use evidence.table_defaults: merge defaults with each '
          'table_structure override before interpreting it; table cells and text are unchanged.')

def unpack_request(request):
    result = deepcopy(request)
    payload = result['payload']
    evidence = payload.get('evidence')
    if not isinstance(evidence, dict) or 'table_defaults' not in evidence:
        return result
    defaults = evidence.pop('table_defaults')
    for row in evidence['rows']:
        table = row[2].get('table_structure')
        if isinstance(table, dict):
            row[2]['table_structure'] = {**deepcopy(defaults), **table}
    if not payload['evidence_encoding'].endswith(SUFFIX):
        raise ValueError('TABLE_ENCODING_MISMATCH')
    payload['evidence_encoding'] = payload['evidence_encoding'][:-len(SUFFIX)]
    return result

def project_request(original):
    result, aliases = original_project(original)
    payload = result['payload']
    evidence = payload.get('evidence')
    if not isinstance(evidence, dict) or 'rows' not in evidence:
        return result, aliases
    tables = [row[2]['table_structure'] for row in evidence['rows'] if row[2].get('table_structure')]
    if not tables:
        return result, aliases
    common = set.intersection(*(set(t) for t in tables))
    defaults = {key: deepcopy(tables[0][key]) for key in sorted(common)
                if all(table[key] == tables[0][key] for table in tables)}
    if not defaults:
        return result, aliases
    before = deepcopy(result)
    evidence['table_defaults'] = defaults
    for table in tables:
        for key in defaults:
            del table[key]
    payload['evidence_encoding'] += SUFFIX
    if unpack_request(result) != before:
        raise ValueError('LOSSY_TABLE_PACKING')
    return result, aliases
