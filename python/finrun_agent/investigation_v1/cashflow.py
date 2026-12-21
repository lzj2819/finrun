"""The report-anchored cash-flow question and its evidence projection."""
from __future__ import annotations

from datetime import date
import re
from typing import Annotated, Literal
import unicodedata
from urllib.parse import urlsplit

from pydantic import Field

from ..investigation import AnalystResponse, ClaimDraft, InvestigationError
from ..research_validation import document_hash
from .cashflow_claims import SpanSelection, candidates, publish_claim, verified_comparison

QUESTION_ID = 'cashflow_r03'
QUESTION_TEXT = '公司在本期财报中如何解释经营活动净现金流的变化？这些披露能否解释它与同期合并净利润的背离？'
ASPECTS = ('cashflow_change', 'profit_divergence')
METRICS = ('net_profit', 'operating_cash_flow')
FACT_KEYS = ('evidence_id', 'period_start', 'period_end', 'value_decimal', 'currency', 'unit', 'state', 'reason')
ANCHOR_KEYS = {'parent_run_id', 'parent_report_hash', 'parent_snapshot_hash', 'question_id', 'report_period'}
HASH = re.compile(r'^[a-f0-9]{64}$')
RUN_ID = re.compile(r'^h_[a-f0-9]{32}$')
DECIMAL = re.compile(r'^-?[0-9]+([.][0-9]+)?$')
REPORT_VERSION = 'investigation-report.2'
READING_VERSION = 'investigation-reading.2.0'
PARENT_STATEMENT = re.compile(
    r'母公司(?:单体|單體|本期|口径|口徑)?(?:现金流量表|現金流量表|利润表|利潤表|经营(?:活动)?|經營(?:活動)?)'
    r'|(?:parentcompany|standalone|separate)(?:statements?(?:of)?)?(?:operatingcashflows?|cashflows?|incomestatement)'
)
CASHFLOW_MENTION = re.compile(
    r'(?:经营|經營)(?:活动|活動)?(?:产生的|產生的)?(?:净|淨)?(?:现金流|現金流)'
    r'|operatingcashflows?|cashflows?fromoperatingactivities|netcash(?:usedin|providedby)operatingactivities'
)
EXPLANATION = re.compile(
    r'主要(?:由于|由於|来自|來自|源于|源於|因为|因為|系|反映|受)|归因于|歸因於|由于|由於|因为|因為'
    r'|推动|推動|导致|導致|造成|[使令](?:本期|当期|當期|合并|合併|经营|經營|现金|現金|净利|淨利)'
    r'|(?:attributedto|attributedthe|attributableto|because|dueto|reflect(?:s|ed)|drivenby|result(?:ed|ing)from)'
    r'|(?:affect(?:ed|s)|reduc(?:ed|es)|increas(?:ed|es))(?:the)?(?:consolidated)?operatingcashflows?'
)
NO_EXPLANATION = re.compile(
    r'didnotattribute|doesnotattribute|notattributable|providednoreconciliation|doesnotincludea'
    r'|未说明原因|未說明原因|未提供.{0,20}(?:对账|對賬)|无法解释|無法解釋'
)


class CashflowClaimDraft(ClaimDraft):
    answered_aspect: Literal['cashflow_change', 'profit_divergence']
    source_selection: SpanSelection | None


class CashflowAnalystResponse(AnalystResponse):
    schema_version: Literal['investigation-analysis.3']
    claims: Annotated[list[CashflowClaimDraft], Field(max_length=2)]


def validate_anchor(value, snapshot_periods, document_periods):
    if 'report_anchor' not in value:
        return None
    anchor = value['report_anchor']
    if (not isinstance(anchor, dict) or set(anchor) != ANCHOR_KEYS or anchor['question_id'] != QUESTION_ID
            or not isinstance(anchor['parent_run_id'], str) or not RUN_ID.fullmatch(anchor['parent_run_id'])
            or any(not isinstance(anchor[key], str) or not HASH.fullmatch(anchor[key])
                   for key in ('parent_report_hash', 'parent_snapshot_hash'))):
        raise InvestigationError('INVESTIGATION_REPORT_ANCHOR_INVALID')
    period = anchor['report_period']
    try:
        if not isinstance(period, str) or date.fromisoformat(period).isoformat() != period:
            raise ValueError
    except ValueError as exc:
        raise InvestigationError('INVESTIGATION_REPORT_ANCHOR_INVALID') from exc
    if period not in snapshot_periods or period not in document_periods:
        raise InvestigationError('INVESTIGATION_REPORT_ANCHOR_PERIOD')
    return anchor


def anchor_metrics(value):
    period = value['report_anchor']['report_period']
    rows = [row for row in value['snapshot']['periods'] if isinstance(row, dict) and row.get('period_end') == period]
    if len(rows) != 1 or not isinstance(rows[0].get('metrics'), dict):
        raise InvestigationError('INVESTIGATION_REPORT_METRICS_INVALID')
    metrics = rows[0]['metrics']
    for name in METRICS:
        row = metrics.get(name)
        if (not isinstance(row, dict) or row.get('period_end') != period
                or not isinstance(row.get('evidence_id'), str) or not row['evidence_id']
                or row.get('state') not in ('available', 'unknown')):
            raise InvestigationError('INVESTIGATION_REPORT_METRICS_INVALID')
        amount = row.get('value_decimal')
        if (row['state'] == 'available' and (not isinstance(amount, str) or not DECIMAL.fullmatch(amount))
                or row['state'] == 'unknown' and amount is not None):
            raise InvestigationError('INVESTIGATION_REPORT_METRICS_INVALID')
    return metrics


def financial_facts(value):
    metrics = anchor_metrics(value)
    return {name: {key: metrics[name].get(key) for key in FACT_KEYS} for name in METRICS}


def cashflow_comparison(value):
    return verified_comparison(value, anchor_metrics(value)['operating_cash_flow'])


def plan_context(value):
    period = value['report_anchor']['report_period']
    documents = [row for row in value['manifests'] if row['report_period'] == period]
    metric_refs = {period + ':' + name for name in METRICS}
    return documents, metric_refs


def validate_question(question, documents, metric_refs):
    if (question.question_id != QUESTION_ID or question.text != QUESTION_TEXT
            or sorted(question.metric_refs) != sorted(metric_refs)):
        raise InvestigationError('INVESTIGATION_REPORT_QUESTION_MISMATCH')
    if not valid_section(question.document_sha256, question.section, documents):
        raise InvestigationError('INVESTIGATION_REPORT_SECTION_MISMATCH')


def valid_section(document_sha256, section, documents):
    return any(row['document_sha256'] == document_sha256
               and section in {item.get('locator') for item in row.get('sections', []) if isinstance(item, dict)}
               for row in documents)


def validate_followup(question, search, documents):
    if (not valid_section(question.document_sha256, search.section, documents)
            or (search.section == question.section and search.query.casefold().split() == question.query.casefold().split())):
        raise InvestigationError('INVESTIGATION_REPORT_FOLLOWUP_SCOPE')


def question_reads(pack, request, document_sha256=None):
    offset = len(pack.session.log)
    pack.collect(request, document_sha256)
    return {row['document_sha256'] + ':' + block for row in pack.session.log[offset:]
            if row['operation'] == 'read_context' and row['status'] in ('read', 'cache_hit')
            for block in row['block_ids']}


def validate_claim_scope(claims, question, retrieval, report_period):
    evidence = {row['ref']: row for row in retrieval['evidence']}
    permitted = set(retrieval['question_read_refs'].get(question.question_id, []))
    for claim in claims:
        refs = set(claim['evidence_refs'])
        if (claim['question_id'] != question.question_id or not refs <= permitted
                or any(not ref.startswith(question.document_sha256 + ':') or ref not in evidence
                       or evidence[ref]['document_sha256'] != question.document_sha256
                       or evidence[ref]['report_period'] != report_period for ref in refs)):
            raise InvestigationError('INVESTIGATION_REPORT_CLAIM_SCOPE')


def normalized_source(text):
    return ''.join(unicodedata.normalize('NFKC', text).casefold().split())


def source_candidates(evidence, comparison=None):
    return candidates(evidence, comparison, normalize=normalized_source, cashflow=CASHFLOW_MENTION,
                      causes=EXPLANATION, negative=NO_EXPLANATION, parent=PARENT_STATEMENT)


def compile_cashflow_claims(checked, periods):
    compiled, seen = [], set()
    for draft in checked.claims:
        item = draft.model_dump(mode='json')
        item['evidence_refs'] = sorted(set(item['evidence_refs']))
        claim_id = 'claim_' + document_hash(item)[:16]
        if claim_id in seen:
            raise InvestigationError('DUPLICATE_CLAIM')
        seen.add(claim_id)
        item.update(claim_id=claim_id, evidence_periods=sorted({periods[ref.split(':', 1)[0]] for ref in item['evidence_refs']}))
        compiled.append(item)
    return compiled


def filter_cashflow_explanations(claims, evidence, comparison=None):
    read = {row['ref']: row for row in evidence}
    options = source_candidates(evidence, comparison)
    kept, rejected = [], []
    for claim in claims:
        sources = [read[ref] for ref in claim['evidence_refs']]
        published = publish_claim(claim, options)
        if published is not None:
            kept.append(published)
            continue
        if any(PARENT_STATEMENT.search(normalized_source(row['source_text'])) for row in sources):
            reason = 'parent_only_cashflow_scope'
        elif not any(item['ref'] in claim['evidence_refs'] and item['aspect'] == claim['answered_aspect'] for item in options.values()):
            reason = 'cashflow_explanation_requires_narrative'
        else:
            reason = 'cashflow_source_binding_invalid'
        rejected.append({'claim_id': claim['claim_id'], 'reason': reason})
    return kept, rejected


def coverage(claims):
    answered = {claim['answered_aspect'] for claim in claims if claim['claim_type'] == 'company_explanation'}
    return {aspect: aspect in answered for aspect in ASPECTS}


def public_url(source):
    value = source.get('official_url')
    if not isinstance(value, str) or len(value) > 2048 or re.search(r'[\s<>\\]', value):
        return None
    try:
        url = urlsplit(value)
        if url.scheme == 'https' and url.hostname and not url.username and not url.password:
            return value
    except ValueError:
        return None
    return None


def source_title(manifest):
    source = manifest.get('source') or {}
    title = source.get('title') or manifest.get('title')
    return title.strip() if isinstance(title, str) and title.strip() else f"{manifest['company']} {manifest['report_period']} 财报"


def section_labels(manifest):
    return {section['locator']: section['heading'] for section in manifest.get('sections', [])
            if isinstance(section, dict) and section.get('locator') and section.get('heading')}


def source_scope(question, manifests, tool_ledger, evidence, claims):
    from .report_scope import read_scope_fields

    document = next(row for row in manifests if row['document_sha256'] == question.document_sha256)
    labels = section_labels(document)
    sections = sorted({row['section'] for row in tool_ledger['log']
                       if row.get('document_sha256') == question.document_sha256 and row.get('section')
                       and row['operation'] in ('search_evidence', 'search_cache_hit')})
    coverage_info = document.get('coverage') or {}
    return [{
        'document_sha256': question.document_sha256, 'document_title': source_title(document),
        'report_period': document['report_period'], 'official_url': public_url(document.get('source') or {}),
        'sections': [{'locator': section, 'label': labels.get(section, section)} for section in sections],
        'page_start': coverage_info.get('page_start'), 'page_end': coverage_info.get('page_end'),
        **({'prepared_pages': coverage_info['prepared_pages']} if 'prepared_pages' in coverage_info else {}),
        'extraction_method': coverage_info.get('extraction_method'),
        'excluded_low_confidence_blocks': coverage_info.get('excluded_low_confidence_blocks', 0),
        'scope': '仅检索所列章节，结论以实读原文为限。',
        **read_scope_fields(question.document_sha256, tool_ledger, evidence, claims),
    }]


def evidence_index(manifests, evidence, claims):
    manifest_by_hash = {row['document_sha256']: row for row in manifests}
    read = {row['ref']: row for row in evidence}
    result = {}
    for ref in sorted({ref for claim in claims for ref in claim['evidence_refs']}):
        row = read[ref]
        manifest = manifest_by_hash[row['document_sha256']]
        sections = row['section_path']
        labels = section_labels(manifest)
        page = row.get('page_number')
        section = labels.get(sections[-1], sections[-1]) if sections else '财报原文'
        result[ref] = {
            'label': f'第 {page} 页 · {section}' if page is not None else section,
            'document_title': source_title(manifest), 'locator': ref.split(':', 1)[1],
            'report_period': row['report_period'], 'section_path': sections, 'page_number': page,
            'source_text': row['source_text'], 'official_url': public_url(manifest.get('source') or {}),
            'extraction_method': row.get('extraction_method'), 'quality_status': row.get('quality_status'),
        }
    return result
