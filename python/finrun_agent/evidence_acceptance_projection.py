"""Short references and exact Unicode text spans for the frozen MDA experiment."""
from copy import deepcopy
import json
from .evidence_mda_alias_projection import project_catalog, encode_refs, expand_refs


def compact_text_rows(rows):
    originals, output = {}, []
    def size(value): return len(json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode())
    def ref_text(text, sources):
        for ref, source in sources.items():
            start = source.find(text)
            if start >= 0:
                value = {'text_from': ref, 'start': start, 'end': start + len(text)}
                if size(value) < size(text): return value
        return text
    for row in rows:
        current = deepcopy(row)
        original_text = row['source_text']
        current['source_text'] = ref_text(original_text, originals) if original_text else original_text
        originals[row['ref']] = original_text
        def walk(value):
            if isinstance(value, str) and len(value) >= 64:
                return ref_text(value, {row['ref']: original_text})
            if isinstance(value, list): return [walk(v) for v in value]
            if isinstance(value, dict): return {k: walk(v) for k, v in value.items()}
            return value
        for key in current:
            if key not in ('ref', 'source_text'): current[key] = walk(current[key])
        output.append(current)
    return output


def expand_text_rows(rows):
    texts, output = {}, []
    for row in rows:
        current = deepcopy(row)
        def text(value):
            if isinstance(value, dict) and set(value) == {'text_from', 'start', 'end'}:
                source = texts[value['text_from']]
                start, end = value['start'], value['end']
                if type(start) is not int or type(end) is not int or not 0 <= start <= end <= len(source):
                    raise ValueError('INVALID_TEXT_SPAN')
                return source[start:end]
            return value
        current['source_text'] = text(current['source_text'])
        texts[current['ref']] = current['source_text']
        def walk(value):
            value = text(value)
            if isinstance(value, list): return [walk(v) for v in value]
            if isinstance(value, dict): return {k: walk(v) for k, v in value.items()}
            return value
        output.append(walk(current))
    return output


def default_rows(rows):
    common = set.intersection(*(set(row) for row in rows)) - {'ref', 'source_text'} if rows else set()
    defaults = {}
    for key in sorted(common):
        values = [row[key] for row in rows]
        defaults[key] = deepcopy(max(values, key=values.count))
    packed = {'row_fields': ['ref', 'source_text', 'overrides'], 'defaults': defaults,
              'rows': [[row['ref'], row['source_text'], {k: v for k, v in row.items()
                        if k not in ('ref', 'source_text') and (k not in defaults or v != defaults[k])}] for row in rows]}
    if expand_default_rows(packed) != rows:
        raise ValueError('LOSSY_ROW_DEFAULTS')
    return packed


def expand_default_rows(packed):
    return [dict(deepcopy(packed['defaults']), **values, ref=ref, source_text=text)
            for ref, text, values in packed['rows']]


def project_request(original):
    request = deepcopy(original)
    payload = request['payload']
    for fact in payload.get('facts', {}).values():
        for field in ('inline_matches', 'source_row_sha256', 'provenance', 'alignment', 'document_sha256'):
            fact.pop(field, None)
    for calculation in payload.get('calculations', {}).values():
        calculation.pop('dependencies', None)
    comparability = payload.get('comparability')
    if comparability:
        for row in comparability.get('items', []):
            if row.get('state') not in ('changed_comparative', 'definition_or_unit_changed'):
                keep = {k: v for k, v in row.items() if k in ('field', 'period_start', 'period_end', 'state')}
                row.clear(); row.update(keep)
    aliases = {}
    if 'evidence' in payload:
        catalog = payload['evidence']
        rows, aliases = project_catalog(catalog)
        rows.sort(key=lambda row: (catalog[aliases[row['ref']]]['block'].get('source_start', 0), row['ref']))
        compact = compact_text_rows(rows)
        if expand_text_rows(compact) != rows:
            raise ValueError('LOSSY_TEXT_PROJECTION')
        payload['evidence'] = default_rows(compact)
        payload['evidence_encoding'] = 'Evidence rows=[ref,source_text,overrides]; apply evidence.defaults then row overrides. ref is the exact short citation key. text_from/start/end selects Unicode characters from that evidence source_text; decode before reading. semantic_cells=[row,column,text], table defaults plus exceptions define spans/headers/status. Audit maps each ref to the original document/block; unknown stays unknown.'
        for field in ('claims', 'previous_claims'):
            for claim in payload.get(field, []):
                claim['evidence_refs'] = encode_refs(claim['evidence_refs'], aliases)
    return request, aliases


def expand_reply(reply, aliases):
    result = deepcopy(reply)
    for claim in result.get('claims', []):
        claim['evidence_refs'] = expand_refs(claim['evidence_refs'], aliases)
    return result
