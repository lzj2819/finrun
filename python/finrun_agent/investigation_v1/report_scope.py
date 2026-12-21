"""Project audited reads and per-aspect coverage reasons into an investigation report."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from itertools import groupby
from typing import Any

from ..investigation import InvestigationError


COVERAGE_REASON_LABELS = {
    'supported': '已有公司披露支持',
    'no_read_evidence': '本次没有成功读到相关原文块',
    'insufficient_evidence': '已读原文不足以支持该问题的解释',
    'claim_rejected': '已有解释草案未通过证据校验或审查',
}


def _page_numbers(rows: Iterable[Mapping[str, Any]]) -> list[int]:
    return sorted({page for row in rows if type(page := row.get('page_number')) is int and page > 0})


def validate_prepared_pages(document, manifest):
    """Keep optional, noncontiguous PDF coverage bound to the prepared blocks."""
    document_coverage = document.get('coverage') or {}
    manifest_coverage = manifest.get('coverage') or {}
    pages = manifest_coverage.get('prepared_pages')
    if pages is None and document_coverage.get('prepared_pages') is None:
        return
    if (not isinstance(pages, list) or not 1 <= len(pages) <= 40
            or any(type(number) is not int or number <= 0 for number in pages) or pages != sorted(set(pages))
            or document_coverage.get('prepared_pages') != pages
            or any(coverage.get('page_start') != pages[0] or coverage.get('page_end') != pages[-1]
                   for coverage in (document_coverage, manifest_coverage))
            or any(block.get('page_number') not in pages for block in document.get('blocks', []))):
        raise InvestigationError('INVESTIGATION_PREPARED_PAGE_SCOPE')


def compact_pages(pages):
    groups = groupby(enumerate(pages), key=lambda item: item[1] - item[0])
    ranges = []
    for _, group in groups:
        numbers = [page for _, page in group]
        ranges.append(str(numbers[0]) if len(numbers) == 1 else f"{numbers[0]}–{numbers[-1]}")
    return '、'.join(ranges)


def read_scope_fields(
    document_sha256: str,
    tool_ledger: Mapping[str, Any],
    evidence: Iterable[Mapping[str, Any]],
    claims: Iterable[Mapping[str, Any]],
) -> dict[str, Any]:
    read_refs = {
        f'{document_sha256}:{block}'
        for event in tool_ledger['log']
        if event.get('document_sha256') == document_sha256 and event['operation'] == 'read_context'
        and event['status'] in ('read', 'cache_hit')
        for block in event['block_ids']
    }
    read_rows = {row['ref']: row for row in evidence
                 if row['document_sha256'] == document_sha256 and row['ref'] in read_refs}
    cited_refs = {ref for claim in claims for ref in claim['evidence_refs']}
    return {
        'read_block_count': len(read_rows),
        'read_pages': _page_numbers(read_rows.values()),
        'cited_pages': _page_numbers(read_rows[ref] for ref in cited_refs & read_rows.keys()),
    }


def coverage_reasons(
    coverage: Mapping[str, bool],
    read_block_count: int,
    claims: Iterable[Mapping[str, Any]],
    decisions: Iterable[Mapping[str, Any]],
    program_rejections: Iterable[Mapping[str, Any]],
) -> dict[str, str]:
    rejected_ids = {decision['claim_id'] for decision in decisions if decision['decision'] == 'reject'}
    rejected_ids.update(row['claim_id'] for row in program_rejections)
    rejected_aspects = {claim['answered_aspect'] for claim in claims
                        if claim['claim_type'] != 'unresolved' and claim['claim_id'] in rejected_ids}
    reasons = {}
    for aspect, covered in coverage.items():
        if covered:
            reasons[aspect] = 'supported'
        elif not read_block_count:
            reasons[aspect] = 'no_read_evidence'
        elif aspect in rejected_aspects:
            reasons[aspect] = 'claim_rejected'
        else:
            reasons[aspect] = 'insufficient_evidence'
    return reasons
