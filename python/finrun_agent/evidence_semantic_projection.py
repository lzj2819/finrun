"""Offline model projection; originals remain the independent reconstruction record."""
from copy import deepcopy


def project_evidence(evidence):
    """Return semantic blocks; retain all original block identities and text."""
    out = []
    for original in evidence:
        block = deepcopy(original)
        block['evidence_ref'] = block['document_sha256'] + ':' + block['block_id']
        for key in ('dom_locator', 'section_locators', 'source_start', 'source_end', 'parent_block_id'):
            block.pop(key, None)
        if isinstance(block.get('table_context'), dict):
            block['table_context'].pop('raw_html', None)
        table = block.get('table_structure')
        if table:
            table.pop('grid', None)
            cells = []
            exceptions = []
            for cell in table.pop('cells'):
                # Empty ordinary cells have no semantic content; non-default fields remain.
                extra = {k: v for k, v in cell.items() if k not in ('locator', 'row', 'column', 'rowspan', 'colspan', 'text', 'tag', 'is_explicit_header', 'header_refs', 'status')}
                if not cell.get('text') and not cell.get('is_explicit_header') and not cell.get('header_refs') and cell.get('status') == 'mapped' and cell.get('rowspan') == 1 and cell.get('colspan') == 1 and not extra:
                    continue
                cells.append([cell.get('row'), cell.get('column'), cell.get('text')])
                defaults = {'rowspan': 1, 'colspan': 1, 'tag': 'td', 'is_explicit_header': False, 'header_refs': [], 'status': 'mapped'}
                changes = {k: cell.get(k) for k, v in defaults.items() if cell.get(k) != v}
                if extra: changes['other'] = extra
                if changes: exceptions.append([cell.get('row'), cell.get('column'), changes])
            table['semantic_cell_fields'] = ['row', 'column', 'text']
            table['semantic_defaults'] = {'rowspan': 1, 'colspan': 1, 'tag': 'td', 'is_explicit_header': False, 'header_refs': [], 'status': 'mapped'}
            table['semantic_exceptions'] = exceptions
            table['semantic_cells'] = cells
            table['omitted_cells'] = 'empty mapped non-header cells; original geometry in audit record'
        out.append(block)
    return out
