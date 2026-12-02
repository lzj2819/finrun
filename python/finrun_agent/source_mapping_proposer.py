"""Agent side of the source-onboarding handshake (附J direction 3).

The agent's only job is PROPOSING names: which raw field of which statement
kind carries each semantic field, plus the identity/scope marker names. It
never touches the report chain, never writes anything, and its output is a
closed pydantic contract (finrun_data.source_mapping.SourceMappingProposal)
verified deterministically against golden samples by verify_proposal.

Context discipline follows the schema-matching literature (arXiv:2407.11852):
enough context to decide (field names plus a few complete instance rows for
the two periods), never the full corpus — prompts are hard-bounded and
rejected when the sample context does not fit.
"""
from __future__ import annotations

import json

from .model import AgentError, canonical, strict_object
from .model_gateway import build_model
from finrun_data.source_mapping import (SEMANTIC_FIELDS, MappingSample, SourceMappingProposal)

MAX_CONTEXT_BYTES = 32 * 1024
MAX_ROWS_PER_STATEMENT = 2
FIELD_DESCRIPTIONS = {
    'revenue': '营业总收入（合并口径，累计/YTD）',
    'parent_net_profit': '归属于母公司股东的净利润（合并口径，累计）',
    'net_profit': '净利润（含少数股东损益，合并口径，累计）',
    'operating_cash_flow': '经营活动产生的现金流量净额（累计）',
    'total_assets': '资产总计（时点/instant）',
    'total_liabilities': '负债合计（时点/instant）',
}

SYSTEM_PROMPT = (
    '你是数据接入工程师助手。任务：为一个新的公开财报数据来源提议字段映射。'
    '只依据样本行里真实出现的字段名做判断，不得发明不存在的字段。'
    '输出恰好一个JSON对象，符合给出的OUTPUT_SCHEMA；不要输出任何其他文字。'
    '这只是一个提议：确定性验证器和人工确认才是事实的裁判。')


def sample_context(samples: list[MappingSample]) -> dict:
    """Bounded context: two periods of real rows per statement kind, no more."""
    rows_seen: dict[str, list[dict]] = {}
    for sample in samples:
        for statement, rows in sample.statements.items():
            bucket = rows_seen.setdefault(statement, [])
            for row in rows:
                if row not in bucket and len(bucket) < MAX_ROWS_PER_STATEMENT:
                    bucket.append(row)
    context = {
        'target_fields': {field: FIELD_DESCRIPTIONS[field] for field in SEMANTIC_FIELDS},
        'statement_kinds': ['balance_sheet', 'income_statement', 'cash_flow'],
        'identity_rules': {
            'security_code_equals': 'company.code',
            'security_full_code_equals': 'company.code + "." + company.exchange',
            'report_date_prefix_must_be': 'one of the two period end dates'},
        'sample_statements': rows_seen,
        'note': '样本行是真实来源行；映射只允许引用这些行里存在的字段名。',
    }
    size = len(canonical(context))
    if size > MAX_CONTEXT_BYTES:
        raise AgentError('MAPPING_SAMPLE_CONTEXT_LIMIT')
    return context


def build_request(model_name: str, samples: list[MappingSample], repair: dict | None = None) -> dict:
    data = {'INPUT_DATA': sample_context(samples),
            'OUTPUT_SCHEMA': json.loads(json.dumps(SourceMappingProposal.model_json_schema(), ensure_ascii=False))}
    if repair is not None:
        data['REPAIR_DATA'] = repair
    content = 'INPUT_DATA\n' + canonical(data['INPUT_DATA']).decode('utf-8') + \
              '\nOUTPUT_SCHEMA\n' + canonical(data['OUTPUT_SCHEMA']).decode('utf-8')
    if repair is not None:
        content += '\nREPAIR_DATA\n' + canonical(repair).decode('utf-8')
    request = {'model': model_name,
               'messages': [{'role': 'system', 'content': SYSTEM_PROMPT},
                            {'role': 'user', 'content': content}],
               'response_format': {'type': 'json_object'}, 'temperature': 0,
               'max_tokens': 4096, 'stream': False,
               'extra_body': {'thinking': {'type': 'disabled'}}}
    if len(canonical(request)) > 256 * 1024:
        raise AgentError('MAPPING_PROPOSAL_REQUEST_LIMIT')
    return request


def _parse_proposal(raw: str) -> SourceMappingProposal:
    try:
        return SourceMappingProposal.model_validate(strict_object(raw))
    except Exception:
        # Repair feedback is generic on purpose: raw model output is never
        # echoed into a later request (same discipline as feedback.py).
        raise AgentError('MAPPING_PROPOSAL_SCHEMA_INVALID') from None


async def propose_mapping(config, samples: list[MappingSample], *, model=None) -> dict:
    """One proposal attempt with at most one repair retry (max 2 sends).

    Returns {'proposal': dict, 'provenance': {model, sends, usage,
    request_sha256}}. The caller (CLI) must run verify_proposal before any
    confirmation; this function never verifies or writes anything. Tests
    inject a mock model; production builds it from config via the gateway
    factory.
    """
    import hashlib
    model = model if model is not None else build_model(config)
    try:
        sends, usage = 0, None
        repair = None
        for _ in range(2):
            request = build_request(model.model, samples, repair=repair)
            reply = await model.complete(request)
            sends += 1
            usage = reply.get('usage')
            try:
                proposal = _parse_proposal(reply['message']['content'])
                return {'proposal': proposal.model_dump(mode='json'),
                        'provenance': {'model': reply.get('model'), 'sends': sends, 'usage': usage,
                                       'request_sha256': hashlib.sha256(canonical(request)).hexdigest()}}
            except AgentError as error:
                if error.code != 'MAPPING_PROPOSAL_SCHEMA_INVALID' or sends >= 2:
                    raise
                repair = {'error_code': 'MAPPING_PROPOSAL_SCHEMA_INVALID',
                          'instruction': '上次输出不符合schema。只输出一个符合OUTPUT_SCHEMA的JSON对象；'
                                         '字段名必须是样本行里真实出现过的名字。'}
        raise AgentError('MAPPING_PROPOSAL_SCHEMA_INVALID')
    finally:
        await model.close()
