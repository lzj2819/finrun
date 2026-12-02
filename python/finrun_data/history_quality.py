"""Reproducible, advisory checks on a frozen historical source view."""
from __future__ import annotations

import base64
from decimal import Decimal, localcontext

from .history_provider import replay
from .sources import parse_source_json

VERSION = 'history-quality-checks.1'
RULE = 'balance-sheet-equation.exact.1'
FIELDS = ('total_assets', 'total_liabilities', 'total_equity')


def check_balance_sheet(envelope: dict) -> dict:
    """Never infer consolidation or precision, and never alter financial facts."""
    replay(envelope)
    dataset = envelope['dataset']
    company = dataset['company']
    raw = {item['sha256']: item for item in envelope['raw_responses']}
    results = []
    for period in dataset['periods']:
        fields = {name: period['fields'][name] for name in FIELDS}
        result = {'period_end': period['period_end'], 'rule': RULE, 'state': 'not_evaluable',
                  'reason': None, 'delta': None, 'currency': None,
                  'inputs': {name: {'value_decimal': f['value_decimal'], 'source_ref': f['source_ref'],
                                    'source_field': f['source_field']} for name, f in fields.items()}}
        results.append(result)
        if any(f['value_decimal'] is None for f in fields.values()):
            result['reason'] = 'missing_input'
            continue
        currencies = {f['currency'] for f in fields.values()}
        refs = {f['source_ref'] for f in fields.values()}
        if len(currencies) != 1 or None in currencies or any(f['period_end'] != period['period_end'] or f['period_basis'] != 'instant' or f['amount_unit'] != 'native_currency_unit' for f in fields.values()):
            result['reason'] = 'incompatible_currency_or_period'
            continue
        result['currency'] = next(iter(currencies))
        if company['market'] != 'CN' or len(refs) != 1 or None in refs:
            result['reason'] = 'common_consolidated_scope_unproven'
            continue
        source = raw.get(next(iter(refs)))
        if source is None or source['kind'] != 'balance_sheet':
            result['reason'] = 'common_consolidated_scope_unproven'
            continue
        obj = parse_source_json(base64.b64decode(source['body_base64'], validate=True))
        rows = obj.get('data', [])
        rows = [row for row in rows if isinstance(row, dict) and row.get('SECURITY_CODE') == company['code']
                and row.get('SECUCODE') == company['code'] + '.' + company['exchange']
                and str(row.get('REPORT_DATE', ''))[:10] == period['period_end']]
        if len(rows) != 1 or rows[0].get('CONSOLIDATION') not in ('合并', 'consolidated'):
            result['reason'] = 'common_consolidated_scope_unproven'
            continue
        with localcontext() as context:
            context.prec = 256
            delta = Decimal(fields['total_assets']['value_decimal']) - Decimal(fields['total_liabilities']['value_decimal']) - Decimal(fields['total_equity']['value_decimal'])
        result['delta'] = format(delta, 'f')
        if delta == 0:
            result.update(state='pass', reason='exact_balance')
        else:
            # No source precision/rounding contract exists in the current data model.
            result['reason'] = 'difference_requires_precision_review'
    return {'schema_version': VERSION, 'history_input_hash': envelope['input_hash'],
            'policy_version': RULE, 'checks': results}
