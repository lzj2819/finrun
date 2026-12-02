"""Reversible evidence identity projection for offline B/C request candidates."""
from copy import deepcopy
from .evidence_semantic_projection import project_evidence

_FIELDS=('type','source_text','parse_status','source_links','table_structure','table_context','unit_context','footnote_context','period_context')

def project_catalog(catalog):
    """Return compact rows and alias-to-original refs, sorted deterministically."""
    rows=[]; aliases={}
    for i,ref in enumerate(sorted(catalog),1):
        entry=catalog[ref]; block=entry['block']
        if ref != block['document_sha256']+':'+block['block_id']:
            raise ValueError('CATALOG_ID_MISMATCH')
        block=project_evidence([block])[0]
        alias=f'E{i:04d}'; aliases[alias]=ref
        row={'ref':alias}
        for k in _FIELDS:
            if k in block: row[k]=deepcopy(block[k])
        for k in ('supported_periods','source_period_binding'):
            if k in entry: row[k]=deepcopy(entry[k])
        rows.append(row)
    return rows, aliases

def encode_refs(refs, aliases):
    reverse={ref:alias for alias,ref in aliases.items()}
    if len(reverse)!=len(aliases): raise ValueError('DUPLICATE_REF')
    try: return [reverse[r] for r in refs]
    except KeyError as exc: raise ValueError('UNKNOWN_EVIDENCE_REF') from exc

def expand_refs(refs, aliases):
    try: return [aliases[r] for r in refs]
    except KeyError as exc: raise ValueError('UNKNOWN_EVIDENCE_ALIAS') from exc
