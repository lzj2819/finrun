"""Fixed, standard-library research tools over one frozen analysis input.

No acquisition, model client, arbitrary code, new formula or risk threshold.
Go dispatches these tasks through fixed research_effects wrappers; this CLI
also supports isolated protocol checks and never acquires data or permissions.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import localcontext
import json
import re
import sys
from types import MappingProxyType

from .history import validate_input, strict_json
from .history_metrics import Engine, calculate, canonical, digest, decimal_text

VERSION = 'research-tools.2.0'
PROTOCOL = 'research-tool.2.0'
MAX_INPUT_BYTES = 2 << 20
MAX_OUTPUT_BYTES = 64 << 10
DEBT_FIELDS = ('total_liabilities', 'short_term_borrowings', 'long_term_borrowings',
               'noncurrent_liabilities_due_one_year', 'monetary_funds')
CASHFLOW_METRICS = frozenset(('cashflow_profit_gap', 'cashflow_profit_coverage', 'operating_cash_flow_yoy',
                              'operating_cash_flow_ttm', 'operating_cash_flow_ttm_yoy', 'net_profit_ttm', 'net_profit_ttm_yoy'))
DEBT_METRICS = frozenset((*DEBT_FIELDS, 'debt_ratio', 'current_ratio'))
_HASH = re.compile(r'^[a-f0-9]{64}$')
_ID = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$')


class ResearchToolError(ValueError):
    pass


def fail(code):
    raise ResearchToolError(code)


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    metric_names: frozenset[str] | None = None

    @property
    def definition_id(self):
        return VERSION + ':' + self.name


REGISTRY = MappingProxyType({item.name: item for item in (
    ToolSpec('financial_context', '投影所选已有指标及其原币、实际财年、定义、缺失依赖与字段上下文；不重新取数。'),
    ToolSpec('compare_period_metrics', '返回选定期间的已有指标/同比/TTM及可比状态；不新增跨期差额或公式。'),
    ToolSpec('analyze_cashflow_quality', '核对选定期间已有现金流利润覆盖、同比、TTM或经营现金流减合并净利润的差额；不推断经营原因。', CASHFLOW_METRICS),
    ToolSpec('analyze_debt_liquidity', '核对选定期间既有负债率、流动比率及五类负债/资金金额；类别分开展示，不加总或替代现金字段。', DEBT_METRICS),
)})


def validate_binding(binding):
    if (not isinstance(binding, dict) or set(binding) != {'snapshot_id', 'input_hash'}
            or not isinstance(binding['snapshot_id'], str) or not _ID.fullmatch(binding['snapshot_id'])
            or not isinstance(binding['input_hash'], str) or not _HASH.fullmatch(binding['input_hash'])):
        fail('RESEARCH_TOOL_BINDING')


def supplemental_metrics(engine, end):
    """The existing gap and five amount projections, now for any visible period."""
    with localcontext() as context:
        context.prec = 220
        ops = [engine.operand(end, field) for field in ('operating_cash_flow', 'net_profit')]
        reason = engine.compatible(ops)
        result = {'cashflow_profit_gap': engine.result('cashflow_profit_gap', end, ops, reason,
                  None if reason else decimal_text(ops[0]['value'] - ops[1]['value']), unit='native_currency_unit')}
        for field in DEBT_FIELDS:
            op = engine.operand(end, field)
            reason = None if op['state'] == 'available' else op['reason']
            result[field] = engine.result(field, end, [op], reason,
                None if reason else decimal_text(op['value']), unit='native_currency_unit')
        return result


def metric_cell(metric):
    cell = {key: metric[key] for key in ('metric_id', 'formula_id', 'period_end', 'state', 'value_decimal', 'unit', 'currency', 'reason')}
    cell['evidence_refs'] = [metric['evidence_id']]
    cell['dependency_refs'] = metric['dependencies']
    for key in ('method', 'absolute_change', 'profit_transition', 'note'):
        if key in metric:
            cell[key] = metric[key]
    return cell


@dataclass(frozen=True, repr=False)
class FrozenResearchData:
    _input: bytes
    _binding: bytes
    _metrics: bytes

    @classmethod
    def create(cls, data, *, snapshot_id, input_hash):
        binding = {'snapshot_id': snapshot_id, 'input_hash': input_hash}
        validate_binding(binding)
        try:
            raw = canonical(data)
            if len(raw) > MAX_INPUT_BYTES:
                fail('RESEARCH_TOOL_INPUT_LIMIT')
            frozen = strict_json(raw)
            validate_input(frozen)
            if digest(frozen) != input_hash:
                fail('RESEARCH_TOOL_INPUT_HASH')
            if frozen.get('eligibility', {}).get('state') != 'nonfinancial':
                fail('RESEARCH_TOOL_DISPLAY_ONLY')
            if (frozen.get('mapping_version') not in ('sdk-native-seventeen.1', 'hk-total-revenue.2')
                    or frozen.get('company', {}).get('market') not in ('CN', 'HK', 'US')):
                fail('RESEARCH_TOOL_ANALYSIS_CONTEXT')
            if (frozen['mapping_version'] == 'hk-total-revenue.2' and frozen['company']['market'] != 'HK'):
                fail('RESEARCH_TOOL_ANALYSIS_CONTEXT')
            evidence_ids = []
            for period in frozen['periods']:
                for field, fact in period['fields'].items():
                    if fact['period_end'] != period['period_end']:
                        fail('RESEARCH_TOOL_ANALYSIS_CONTEXT')
                    evidence_ids.append(period['plans'][field]['evidence_id'])
            if len(set(evidence_ids)) != len(evidence_ids):
                fail('RESEARCH_TOOL_ANALYSIS_CONTEXT')
            # Legacy HK cannot enter a new analysis with a falsely verified
            # total-revenue definition. Correct Go plans already mark it unknown.
            if frozen['company']['market'] == 'HK' and frozen['mapping_version'] == 'sdk-native-seventeen.1':
                if any(p['plans']['revenue']['state'] != 'unknown' for p in frozen['periods']):
                    fail('RESEARCH_TOOL_LEGACY_REVENUE_CONTEXT')
            engine = Engine(frozen)
            basics = calculate(frozen)
            metrics = {}
            for row in basics['periods']:
                values = {**row['metrics'], **supplemental_metrics(engine, row['period_end'])}
                metrics.update({row['period_end'] + ':' + name: value for name, value in values.items()})
            return cls(raw, canonical(binding), canonical(metrics))
        except ResearchToolError:
            raise
        except (KeyError, TypeError, ValueError, ArithmeticError, RecursionError):
            fail('RESEARCH_TOOL_ANALYSIS_INVALID')

    @property
    def binding(self):
        return json.loads(self._binding)

    @property
    def analysis_input(self):
        return json.loads(self._input)

    def evidence(self):
        subjects = {}
        for key, metric in json.loads(self._metrics).items():
            subjects[key] = {'subject_id': key, **{name: metric[name] for name in
                ('period_end', 'value_decimal', 'unit', 'currency', 'state', 'reason')},
                'evidence_ids': [metric['evidence_id']]}
        return {**self.binding, 'subjects': subjects}

    def registry_description(self):
        periods = self.analysis_input['display_periods']
        descriptions = []
        for spec in REGISTRY.values():
            descriptions.append({'name': spec.name, 'definition_id': spec.definition_id,
                'description': spec.description,
                'metric_names': None if spec.metric_names is None else sorted(spec.metric_names),
                'reference_scope': 'current_snapshot_catalogue',
                'argument_schema': {'type': 'object', 'additionalProperties': False,
                    'required': ['period_ids', 'metric_refs'], 'properties': {
                        'period_ids': {'type': 'array', 'minItems': 1, 'maxItems': 12, 'uniqueItems': True,
                                       'items': {'type': 'string', 'enum': periods}},
                        'metric_refs': {'type': 'array', 'minItems': 1, 'maxItems': 12, 'uniqueItems': True,
                                        'items': {'type': 'string', 'minLength': 1, 'maxLength': 180}}}}})
        return descriptions

    def validate_arguments(self, name, arguments):
        if not isinstance(name, str) or name not in REGISTRY:
            fail('RESEARCH_TOOL_UNKNOWN')
        if not isinstance(arguments, dict) or set(arguments) != {'period_ids', 'metric_refs'}:
            fail('RESEARCH_TOOL_ARGUMENTS')
        for key in ('period_ids', 'metric_refs'):
            values = arguments[key]
            if (not isinstance(values, list) or not 1 <= len(values) <= 12
                    or any(not isinstance(value, str) or not 1 <= len(value) <= 180 for value in values)
                    or len(set(values)) != len(values)):
                fail('RESEARCH_TOOL_ARGUMENTS')
        metrics = json.loads(self._metrics)
        if not set(arguments['metric_refs']) <= metrics.keys():
            fail('RESEARCH_TOOL_METRIC_UNKNOWN')
        selected = {ref: metrics[ref] for ref in sorted(arguments['metric_refs'])}
        if set(arguments['period_ids']) != {metric['period_end'] for metric in selected.values()}:
            fail('RESEARCH_TOOL_PERIOD_MISMATCH')
        allowed = REGISTRY[name].metric_names
        if allowed is not None and any(metric['metric_id'] not in allowed for metric in selected.values()):
            fail('RESEARCH_TOOL_METRIC_SCOPE')
        return selected

    def execute(self, name, arguments):
        selected = self.validate_arguments(name, arguments)
        data = self.analysis_input
        engine = Engine(data)
        fields = {}
        if name != 'compare_period_metrics':
            dependencies = {ref for metric in selected.values() for ref in metric['dependencies']}
            for period in data['periods']:
                for field, plan in period['plans'].items():
                    if plan['evidence_id'] not in dependencies:
                        continue
                    operand = engine.operand(period['period_end'], field)
                    fact = operand['fact']
                    fields[plan['evidence_id']] = {
                        'field': field, 'period_end': period['period_end'], 'state': operand['state'],
                        'value_decimal': None if operand['state'] == 'unknown' else decimal_text(operand['value']),
                        'currency': fact['currency'], 'unit': fact['amount_unit'],
                        'reason': operand['reason'] if operand['state'] == 'unknown' else None,
                        'period_start': fact.get('period_start'),
                        'context': {key: plan[key] for key in ('basis', 'fiscal_year', 'stage', 'fiscal_start', 'fiscal_end', 'calendar', 'definition', 'scope', 'standard')},
                        'evidence_refs': [plan['evidence_id']]}
        states = [metric['state'] for metric in selected.values()] + [field['state'] for field in fields.values()]
        state = 'available' if all(s == 'available' for s in states) else 'unknown' if all(s == 'unknown' for s in states) else 'partial'
        snapshot_context = {key: data[key] for key in ('company', 'mapping_version', 'plan_version', 'source_quality', 'observed_at')}
        result = {'definition_id': REGISTRY[name].definition_id, 'data_state': state, 'snapshot_context': snapshot_context,
                  'metrics': {ref: metric_cell(metric) for ref, metric in selected.items()},
                  'fields': fields, 'comparison_groups': comparison_groups(engine, selected),
                  'evidence_refs': sorted({metric['evidence_id'] for metric in selected.values()} | set(fields)),
                  'limitations': ['Only existing frozen financial facts and formulas are used.',
                                  'Comparability is not a trend, causal or risk conclusion.',
                                  'Debt categories are never summed and unavailable values are never zero.']}
        if len(canonical(result)) > MAX_OUTPUT_BYTES:
            fail('RESEARCH_TOOL_OUTPUT_LIMIT')
        return result


def comparison_groups(engine, selected):
    groups = {}
    for ref, metric in selected.items():
        groups.setdefault(metric['metric_id'], []).append((ref, metric))
    result = []
    for name, rows in sorted(groups.items()):
        reason = None
        if len(rows) == 1:
            state, reason = 'single_period', 'multiple_periods_not_selected'
        elif any(metric['state'] != 'available' for _, metric in rows):
            state, reason = 'unknown', 'metric_dependency_unknown'
        else:
            # Compare each source-field definition to itself across periods,
            # never compare e.g. the revenue definition to net-profit definition.
            fields = sorted({interval['field'] for _, metric in rows for interval in metric['intervals']})
            for field in fields:
                ops = [engine.operand(metric['period_end'], field) for _, metric in rows]
                reason = engine.compatible(ops, interval=False, years=True)
                if reason:
                    break
                if '_ttm' not in name and any(op['plan']['basis'] == 'year_to_date' for op in ops) and len({op['plan']['stage'] for op in ops}) != 1:
                    reason = 'different_fiscal_stage'
                    break
            state = 'incomparable' if reason else 'comparable'
        result.append({'metric_id': name, 'metric_refs': [ref for ref, _ in rows], 'state': state, 'reason': reason})
    return result


def execute_request(name, request):
    if len(canonical(request)) >= MAX_INPUT_BYTES:
        fail('RESEARCH_TOOL_INPUT_LIMIT')
    required = {'schema_version', 'tool_name', 'call_id', 'binding', 'arguments', 'analysis_input'}
    if (not isinstance(request, dict) or set(request) != required or request['schema_version'] != PROTOCOL
            or request['tool_name'] != name or not isinstance(name, str) or name not in REGISTRY
            or not isinstance(request['call_id'], str) or not _ID.fullmatch(request['call_id'])):
        fail('RESEARCH_TOOL_REQUEST')
    validate_binding(request['binding'])
    data = FrozenResearchData.create(request['analysis_input'], **request['binding'])
    result = data.execute(name, request['arguments'])
    response = {'schema_version': PROTOCOL, 'tool_name': name, 'call_id': request['call_id'],
                'binding': data.binding, 'arguments_hash': digest(request['arguments']), 'status': 'ok', 'result': result}
    response['tool_result_ref'] = digest(response)
    if len(canonical(response)) > MAX_OUTPUT_BYTES:
        fail('RESEARCH_TOOL_OUTPUT_LIMIT')
    return response


def main():
    name = sys.argv[1] if len(sys.argv) == 2 else None
    try:
        if name not in REGISTRY:
            fail('RESEARCH_TOOL_UNKNOWN')
        raw = sys.stdin.buffer.read(MAX_INPUT_BYTES + 1)
        if len(raw) > MAX_INPUT_BYTES or not raw.endswith(b'\n') or raw.count(b'\n') != 1:
            fail('RESEARCH_TOOL_FRAME')
        response = execute_request(name, strict_json(raw))
        code = 0
    except Exception as exc:
        error = str(exc) if isinstance(exc, ValueError) and re.fullmatch(r'[A-Z][A-Z0-9_]{1,63}', str(exc)) else 'RESEARCH_TOOL_INVALID'
        response = {'schema_version': PROTOCOL, 'status': 'error', 'error': {'code': error, 'message': 'Research tool validation or calculation failed'}}
        code = 2
    sys.stdout.buffer.write(canonical(response) + b'\n')
    sys.stdout.buffer.flush()
    return code


if __name__ == '__main__':
    raise SystemExit(main())
