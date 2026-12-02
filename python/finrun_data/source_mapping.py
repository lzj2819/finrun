"""Deterministic execution and verification of agent-proposed source mappings.

附J enhancement direction 3: an agent may PROPOSE how a new public source's
raw statement rows map onto the six semantic report fields. This module is
the program side of that handshake — it applies a proposal to raw sample rows
and verifies the result against human-provided golden expectations. The
proposal can only parameterize NAMES (fields, markers, currency); every
identity, period, uniqueness and scope check stays program-owned and
fail-closed, exactly as in normalization.normalize_financials. A proposal can
never weaken a check, because the closed model below has no switch for it.
No model credentials, no network, no writes.
"""
from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .errors import DataError
from .normalization import comparison_period, decimal_value

SEMANTIC_FIELDS = ("revenue", "parent_net_profit", "net_profit",
                   "operating_cash_flow", "total_assets", "total_liabilities")
STATEMENT_KINDS = ("balance_sheet", "income_statement", "cash_flow")
PERIOD_TYPES = ("Q1", "H1", "Q3", "FY")
Name = Annotated[str, StringConstraints(min_length=1, max_length=128, pattern=r'^[A-Za-z0-9_]+$')]
# Markers observed in source rows (report types, units, consolidation labels)
# carry non-ASCII text on CN sources ("三季报", "合并报表"); identifiers stay ASCII.
Marker = Annotated[str, StringConstraints(min_length=1, max_length=64, pattern=r'^\S+$')]


class FieldMapping(BaseModel):
    """One semantic field bound to one raw field of one statement kind."""
    model_config = ConfigDict(extra='forbid')
    statement: Literal[STATEMENT_KINDS]
    raw_field: Name


class SourceMappingProposal(BaseModel):
    """Closed contract for an agent's mapping proposal (附J 方向 3).

    Everything the model chooses is a NAME it observed in the sample rows.
    Everything it cannot choose: the checks, the decimal parsing, the six
    semantic fields, the fail-closed error codes.
    """
    model_config = ConfigDict(extra='forbid')
    schema_version: Literal['source-mapping-proposal.1.0']
    proposal_id: Name
    source_id: Name
    market: Literal['CN', 'HK', 'US']
    currency: Annotated[str, StringConstraints(pattern=r'^[A-Z]{3}$')]
    field_map: dict[Literal[SEMANTIC_FIELDS], FieldMapping]
    source_fields: dict[Literal['security_code', 'security_full_code', 'report_date',
                               'currency', 'report_type', 'amount_unit', 'consolidation'], Name]
    period_type_names: dict[Literal[PERIOD_TYPES], Annotated[list[Marker], Field(min_length=1, max_length=8)]]
    allowed_amount_units: Annotated[list[Marker], Field(max_length=8)]
    allowed_consolidations: Annotated[list[Marker], Field(max_length=8)]

    def mapping_version(self) -> str:
        return f"{self.source_id}-{self.market.lower()}-proposal.1"


class MappingSample(BaseModel):
    """One golden sample: raw statement rows plus the expected normalized
    fields for both sides. The expectation is human-provided evidence; the
    verifier is the program judge."""
    model_config = ConfigDict(extra='forbid')
    schema_version: Literal['source-mapping-samples.1']
    sample_id: Name
    source_id: Name
    company: dict[Literal['code', 'exchange', 'name'], str]
    period: dict[Literal['start', 'end', 'type'], str]
    statements: dict[Literal[STATEMENT_KINDS], list[dict]]
    expected: dict[Literal['current', 'previous'],
                   dict[Literal[SEMANTIC_FIELDS], dict[str, str | None]]]


def _row_identity(row: dict, proposal: SourceMappingProposal, company: dict, period_ends: tuple[str, str]) -> str | None:
    """Return the row's period end when identity matches, else raise."""
    fields = proposal.source_fields
    if row.get(fields['security_code']) != company['code'] or \
            row.get(fields['security_full_code']) != company['code'] + '.' + company['exchange']:
        raise DataError("DATA_IDENTITY_MISMATCH", "样本行证券身份与公司信息不一致")
    date = str(row.get(fields['report_date'], ""))[:10]
    if date not in period_ends:
        raise DataError("DATA_PERIOD_MISMATCH", "样本行报告期不在请求的两个期间内")
    return date


def apply_mapping(proposal: SourceMappingProposal, sample: MappingSample) -> dict:
    """Execute the proposal against one sample, mirroring normalize_financials.

    Returns {side: {field: {value_decimal, missing_reason, source_ref}}}.
    Raises DataError on identity/period/scope violations — the proposal
    parameterizes names only, never the fail-closed semantics.
    """
    checked = MappingSample.model_validate(sample) if isinstance(sample, dict) else sample
    proposal = SourceMappingProposal.model_validate(proposal) if isinstance(proposal, dict) else proposal
    if checked.source_id != proposal.source_id:
        raise DataError("MAPPING_SOURCE_MISMATCH", "样本与提议属于不同来源")
    if checked.period['type'] not in PERIOD_TYPES:
        raise DataError("SOURCE_FORMAT_CHANGED", "样本期间类型不在受控集合内")
    previous = comparison_period({'start': checked.period['start'], 'end': checked.period['end'],
                                  'type': checked.period['type']})
    period_ends = (checked.period['end'], previous['end'])
    result = {}
    for side, period in (('current', checked.period), ('previous', previous)):
        fields = {}
        for field, mapping in proposal.field_map.items():
            rows = checked.statements.get(mapping.statement, [])
            matching = []
            for row in rows:
                if not isinstance(row, dict):
                    raise DataError("SOURCE_FORMAT_CHANGED", "样本报表包含非对象记录")
                if _row_identity(row, proposal, checked.company, period_ends) == period['end']:
                    matching.append(row)
            if len(matching) > 1:
                raise DataError("DATA_VERSION_AMBIGUOUS", "同一样本期间存在多条无法唯一确认的记录")
            row = matching[0] if matching else None
            ref = f"source.{mapping.statement}.{side}.{field}"
            if row is None:
                fields[field] = {"value_decimal": None, "missing_reason": "source_period_or_statement_missing", "source_ref": None}
                continue
            names = proposal.source_fields
            if row.get(names['currency']) != proposal.currency or \
                    row.get(names['report_type']) not in proposal.period_type_names[period['type']]:
                raise DataError("DATA_SCOPE_UNCONFIRMED", "样本币种或报告类型与提议映射不一致")
            unit, consolidation = row.get(names['amount_unit']), row.get(names['consolidation'])
            if (unit is not None and unit not in proposal.allowed_amount_units) or \
                    (consolidation is not None and consolidation not in proposal.allowed_consolidations):
                raise DataError("DATA_SCOPE_UNCONFIRMED", "样本单位或合并范围与提议映射冲突")
            if mapping.raw_field not in row:
                value, missing = None, "source_field_absent"
            else:
                value, missing = decimal_value(row[mapping.raw_field])
            fields[field] = {"value_decimal": value, "missing_reason": missing, "source_ref": ref}
        result[side] = fields
    return result


def verify_proposal(proposal: SourceMappingProposal, samples: list[MappingSample]) -> dict:
    """Program judge: run every sample, diff against golden expectations.

    Returns {'passed', 'checked', 'failures': [{sample_id, side, field,
    expected, actual}]}. A proposal passes only when every field of every
    sample of both sides matches — partial credit does not exist.
    """
    proposal = SourceMappingProposal.model_validate(proposal) if isinstance(proposal, dict) else proposal
    failures, checked = [], 0
    for sample in samples:
        actual = apply_mapping(proposal, sample)
        for side, expectations in sample.expected.items():
            for field, expected in expectations.items():
                checked += 1
                got = actual[side][field]
                want = (expected.get('value_decimal'), expected.get('missing_reason'))
                have = (got['value_decimal'], got['missing_reason'])
                if want != have:
                    failures.append({'sample_id': sample.sample_id, 'side': side, 'field': field,
                                     'expected': {'value_decimal': want[0], 'missing_reason': want[1]},
                                     'actual': {'value_decimal': have[0], 'missing_reason': have[1]}})
    return {'passed': not failures, 'checked': checked, 'failures': failures}
