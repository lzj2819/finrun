"""Prepare an A-share filing from the parent run's frozen CNInfo response pages."""
from __future__ import annotations

import asyncio
import base64
from dataclasses import asdict, dataclass
from datetime import date
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
from tempfile import NamedTemporaryFile
import unicodedata
from urllib.parse import urlsplit

import httpx

from .errors import DataError
from .filing_evidence_v1 import document_from_pages, native_segments
from .history_analysis import validate_analysis
from .sec_documents import MAX_DOCUMENT
from .selection import period_from_title
from .sources import ANNOUNCEMENT_URL, _Session, parse_source_json

MAX_ANALYSIS_BYTES = 24 << 20
MAX_FILING_PAGES = 800
MAX_PREPARED_PAGES = 40
INTRO_PAGES = 28
MAX_DISCOVERY_CHARACTERS = 3_000_000
ATTACHMENT_HOST = 'static.cninfo.com.cn'
HASH = re.compile(r'^[a-f0-9]{64}$')
ATTACHMENT = re.compile(r'/finalpage/([0-9]{4}-[0-9]{2}-[0-9]{2})/[A-Za-z0-9_][A-Za-z0-9_.-]{0,159}[.][Pp][Dd][Ff]')
REVISION = re.compile(r'(更正|修订|更新后|更新版|补充)')
TITLE = re.compile(r'(20[0-9]{2}年?(?:第一季度|一季度|第三季度|三季度|半年度|年度)报告)(?:全文)?(?:[(]([^()]{1,30})[)])?$')
COVER_LABEL = re.compile(r'(?:(?:证券|股票|公司)(简称|代码)[: ]*|公告编号 *:)')
BRIDGE_TEXT = re.compile(r'将净利润调[节整]为经营活动(?:产生的)?现金流量(?:净额)?')
FILING_HEADINGS = {
    '现金流量表补充资料': 1,
    '合并利润表': 2,
    '合并现金流量表': 2,
}
HEADING_NUMBER = re.compile(r'^(?:[0-9]{1,3}[、.]|[一二三四五六七八九十]+、|[(][0-9一二三四五六七八九十]+[)])+')


class FilingPreparationError(ValueError):
    """A stable state for a missing, incompatible or temporarily unavailable filing."""

    def __init__(self, reason, *, source_attempts=0):
        self.reason = reason
        self.source_attempts = source_attempts
        super().__init__(reason)


@dataclass(frozen=True)
class CNFiling:
    code: str
    company: str
    exchange: str
    org_id: str
    report_period: str
    announcement_id: str
    disclosed_at: str
    source_url: str
    official_url: str


class FrozenAnnouncementSession(_Session):
    """Use the normal strict disclosure selector against recorded HTTP pages."""

    def __init__(self, records, as_of):
        super().__init__(None, 32, 32, 0, as_of)
        self.pending = records

    async def request(self, provider, kind, url, *, params=None, form=None, json_response=True):
        if len(self.raw_responses) >= len(self.pending):
            raise FilingPreparationError('filing_metadata_unavailable')
        record = self.pending[len(self.raw_responses)]
        if (
            provider != 'cninfo' or kind != 'periodic_announcements'
            or url != ANNOUNCEMENT_URL or record.get('http_status') != 200
            or record.get('request') != {'method': 'POST', 'url': url, 'params': params or {}, 'form': form}
        ):
            raise FilingPreparationError('filing_metadata_incompatible')
        raw = base64.b64decode(record['body_base64'], validate=True)
        if sha256(raw).hexdigest() != record['sha256'] or len(raw) != record['bytes']:
            raise FilingPreparationError('filing_metadata_incompatible')
        self.raw_responses.append(record)
        return parse_source_json(raw), record


def validate_attachment_url(value):
    if not isinstance(value, str) or len(value) > 256:
        raise FilingPreparationError('filing_url_incompatible')
    try:
        url = urlsplit(value)
        path = ATTACHMENT.fullmatch(url.path)
        if (url.scheme != 'https' or url.netloc != ATTACHMENT_HOST or not path
                or url.query or url.fragment or value != 'https://' + ATTACHMENT_HOST + url.path
                or date.fromisoformat(path[1]).isoformat() != path[1]):
            raise ValueError()
    except ValueError as exc:
        raise FilingPreparationError('filing_url_incompatible') from exc
    return value


async def frozen_filing(raw, envelope_hash, identity, report_period, history_input_hash):
    if not raw or len(raw) > MAX_ANALYSIS_BYTES or sha256(raw).hexdigest() != envelope_hash:
        raise FilingPreparationError('filing_metadata_incompatible')
    try:
        envelope = validate_analysis(parse_source_json(raw))
        history = envelope['history']
        dataset = history['dataset']
        company = dataset['company']
        context = history['normalization_context']
        frozen = context['announcement']
        as_of = date.fromisoformat(context['as_of'])
        if dataset['source_mode'] != 'online' or company['market'] != 'CN' or history['input_hash'] != history_input_hash:
            raise FilingPreparationError('filing_metadata_incompatible')
        expected_identity = {
            'company': company['name'],
            **{key: company[key] for key in ('market', 'code', 'exchange', 'source_company_id')},
        }
        if expected_identity != identity or context['company']['org_id'] != company['source_company_id']:
            raise FilingPreparationError('filing_metadata_incompatible')
        if frozen.get('is_revision') or frozen.get('revision_announcement_ids') or frozen.get('latest_status') == 'revision_data_unconfirmed':
            raise FilingPreparationError('filing_revision_unconfirmed')
        if not dataset['display_periods'] or dataset['display_periods'][0] != report_period:
            raise FilingPreparationError('filing_period_mismatch')
        records = [row for row in history['raw_responses'] if row.get('provider') == 'cninfo' and row.get('kind') == 'periodic_announcements']
        if not records or frozen.get('pagination_complete') is not True:
            raise FilingPreparationError('filing_metadata_unavailable')
        if [record['id'] for record in records] != frozen.get('source_response_ids'):
            raise FilingPreparationError('filing_metadata_incompatible')
        session = FrozenAnnouncementSession(records, as_of)
        selected = await session.discover({'code': company['code'], 'org_id': company['source_company_id']})
        if selected.get('is_revision') or selected.get('revision_announcement_ids'):
            raise FilingPreparationError('filing_revision_unconfirmed')
        if selected['period']['end'] != report_period or frozen.get('period') != selected['period']:
            raise FilingPreparationError('filing_period_mismatch')
        keys = ('provider', 'announcement_id', 'title', 'disclosed_at', 'disclosure_precision', 'source_url',
                'document_url', 'is_revision', 'is_full_report', 'latest_status', 'queried_categories',
                'query_start', 'query_end', 'pagination_complete', 'source_response_ids')
        if len(session.raw_responses) != len(records) or any(frozen.get(key) != selected.get(key) for key in keys):
            raise FilingPreparationError('filing_metadata_incompatible')
        if selected['provider'] != 'cninfo' or selected['is_full_report'] is not True or selected['latest_status'] != 'source_confirmed_latest':
            raise FilingPreparationError('filing_metadata_incompatible')
        official_url = validate_attachment_url(selected['document_url'])
        return CNFiling(company['code'], company['name'], company['exchange'], company['source_company_id'],
                        report_period, selected['announcement_id'], selected['disclosed_at'], selected['source_url'], official_url)
    except FilingPreparationError:
        raise
    except DataError as exc:
        reason = 'filing_revision_unconfirmed' if exc.code == 'REVISION_DATA_UNCONFIRMED' else 'filing_metadata_incompatible'
        raise FilingPreparationError(reason) from exc
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError) as exc:
        raise FilingPreparationError('filing_metadata_incompatible') from exc


def cover_values(text):
    lines = [unicodedata.normalize('NFKC', line).strip() for line in text.splitlines()]
    codes, names, titles = set(), set(), []
    for index, line in enumerate(lines):
        labels = list(COVER_LABEL.finditer(line))
        for offset, label in enumerate(labels):
            end = labels[offset + 1].start() if offset + 1 < len(labels) else len(line)
            value = line[label.end():end].strip()
            if not value and index + 1 < len(lines) and not COVER_LABEL.search(lines[index + 1]):
                value = lines[index + 1]
            value = ''.join(value.split())
            if label[1] == '代码' and re.fullmatch(r'[0-9]{6}', value):
                codes.add(value)
            elif label[1] == '简称' and value:
                names.add(value)
        title = TITLE.search(''.join(line.split()))
        if title:
            titles.append((period_from_title(title[1]), title[2]))
    return codes, names, titles


def verify_pdf(raw, filing):
    if not raw.startswith(b'%PDF-') or len(raw) > MAX_DOCUMENT:
        raise FilingPreparationError('filing_pdf_incompatible')
    try:
        import pymupdf
    except ImportError as exc:
        raise FilingPreparationError('filing_parser_unavailable') from exc
    try:
        with pymupdf.open(stream=raw, filetype='pdf') as document:
            pages = len(document)
            if not 1 <= pages <= MAX_FILING_PAGES or document.needs_pass:
                raise FilingPreparationError('filing_pdf_incompatible')
            text = '\n'.join(document[index].get_text() for index in range(min(pages, 3)))
    except FilingPreparationError:
        raise
    except (RuntimeError, ValueError) as exc:
        raise FilingPreparationError('filing_pdf_incompatible') from exc
    codes, names, titles = cover_values(text)
    expected_name = ''.join(unicodedata.normalize('NFKC', filing.company).split())
    if codes != {filing.code} or names != {expected_name}:
        raise FilingPreparationError('filing_issuer_mismatch')
    if any(addendum and REVISION.search(addendum) for _, addendum in titles):
        raise FilingPreparationError('filing_revision_unconfirmed')
    if {period['end'] for period, _ in titles if period} != {filing.report_period}:
        raise FilingPreparationError('filing_period_mismatch')
    return pages


def heading_priority(text):
    lines = [''.join(unicodedata.normalize('NFKC', line).split()) for line in text.splitlines()]
    if BRIDGE_TEXT.search(''.join(lines)):
        return 0
    headings = {HEADING_NUMBER.sub('', line).rstrip(':') for line in lines}
    return min((FILING_HEADINGS[heading] for heading in headings & FILING_HEADINGS.keys()), default=None)


def select_filing_pages(document):
    """Use native text only to locate bounded evidence page candidates."""
    total = len(document)
    if not 1 <= total <= MAX_FILING_PAGES:
        raise FilingPreparationError('filing_pdf_incompatible')
    if total <= MAX_PREPARED_PAGES:
        return list(range(1, total + 1))
    candidates = []
    scanned_characters = 0
    for number in range(INTRO_PAGES + 1, total + 1):
        # This scan does not add any source text to the retrieval index.
        text = document[number - 1].get_text()[:30_000]
        scanned_characters += len(text)
        if scanned_characters > MAX_DISCOVERY_CHARACTERS:
            break
        priority = heading_priority(text)
        if priority is not None:
            candidates.append((priority, number))
    selected = set(range(1, INTRO_PAGES + 1))
    for _, anchor in sorted(candidates):
        if anchor in selected:
            continue
        window = set(range(max(1, anchor - 1), min(total, anchor + 1) + 1))
        if len(selected | window) > MAX_PREPARED_PAGES:
            break
        selected.update(window)
    for number in range(1, MAX_PREPARED_PAGES + 1):
        if len(selected) == MAX_PREPARED_PAGES:
            break
        selected.add(number)
    return sorted(selected)


def parse_long_pdf(path, document_hash, company, report_period, source):
    """Prepare only selected pages, preserving the source PDF's page numbers."""
    raw = read_file(path, MAX_DOCUMENT)
    if sha256(raw).hexdigest() != document_hash:
        raise FilingPreparationError('filing_pdf_hash_mismatch')
    import pymupdf
    with pymupdf.open(stream=raw, filetype='pdf') as document:
        numbers = select_filing_pages(document)
        pages = []
        for number in numbers:
            segments = native_segments(document[number - 1])
            text = '\n'.join(segment['text'] for segment in segments)
            if text and text.count('�') / len(text) > 0.01:
                raise FilingPreparationError('filing_evidence_incompatible')
            pages.append({'page': number, 'text': text, 'segments': segments, 'extraction': 'native'})
    coverage = {'page_start': numbers[0], 'page_end': numbers[-1], 'prepared_pages': numbers,
                'scope': 'selected pages only; not complete filing coverage',
                'extraction_method': 'native_text', 'ocr_semantics_require_additional_review': False}
    return document_from_pages(pages, document_hash, company, report_period, source, coverage)


async def fetch_pdf(url, client):
    validate_attachment_url(url)
    try:
        async with asyncio.timeout(30):
            async with client.stream('GET', url, follow_redirects=False, timeout=15, headers={
                'User-Agent': 'FinRunFiling/1.0', 'Accept': 'application/pdf',
                'Accept-Encoding': 'identity', 'Referer': 'https://www.cninfo.com.cn/',
            }) as response:
                if response.status_code != 200:
                    raise FilingPreparationError('filing_download_unavailable')
                length = response.headers.get('content-length')
                content_type = response.headers.get('content-type', '').split(';', 1)[0].strip().lower()
                if (content_type not in ('application/pdf', 'application/octet-stream')
                        or response.headers.get('content-encoding', 'identity').lower() != 'identity'
                        or length is not None and (not length.isdecimal() or len(length) > 10 or not 0 < int(length) <= MAX_DOCUMENT)):
                    raise FilingPreparationError('filing_pdf_incompatible')
                raw = bytearray()
                async for chunk in response.aiter_bytes(65536):
                    if len(raw) + len(chunk) > MAX_DOCUMENT:
                        raise FilingPreparationError('filing_pdf_incompatible')
                    raw.extend(chunk)
                if length is not None and len(raw) != int(length):
                    raise FilingPreparationError('filing_pdf_incompatible')
                return bytes(raw)
    except (httpx.HTTPError, TimeoutError) as exc:
        raise FilingPreparationError('filing_download_unavailable') from exc


def read_file(path, maximum):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= maximum:
        raise FilingPreparationError('filing_artifact_incompatible')
    with path.open('rb') as file:
        if not os.path.samestat(info, os.fstat(file.fileno())):
            raise FilingPreparationError('filing_artifact_incompatible')
        raw = file.read(maximum + 1)
    if not 0 < len(raw) <= maximum:
        raise FilingPreparationError('filing_artifact_incompatible')
    return raw


def publish_once(path, raw):
    """Publish a complete immutable file without replacing concurrent output."""
    with NamedTemporaryFile(dir=path.parent, prefix='.finrun-', delete=False) as temporary:
        scratch = Path(temporary.name)
        try:
            temporary.write(raw)
            temporary.flush()
            os.fsync(temporary.fileno())
        except BaseException:
            temporary.close()
            scratch.unlink(missing_ok=True)
            raise
    try:
        try:
            os.link(scratch, path)
        except FileExistsError:
            if read_file(path, len(raw)) != raw:
                raise FilingPreparationError('filing_cache_conflict')
    finally:
        scratch.unlink(missing_ok=True)


def filing_json(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')) + '\n').encode()


async def prepare_pdf(filing, cache_dir, *, client=None, local_pdf=None, expected_pdf_hash=None):
    """Return a verified source object, its local immutable PDF and request count."""
    if local_pdf is not None and (not isinstance(expected_pdf_hash, str) or not HASH.fullmatch(expected_pdf_hash)):
        raise FilingPreparationError('filing_pdf_pin_required')
    if local_pdf is None and expected_pdf_hash is not None:
        raise FilingPreparationError('filing_pdf_pin_required')
    identity = asdict(filing)
    cache_key = sha256(filing_json(identity)).hexdigest()
    receipt_path = cache_dir / (cache_key + '.filing.json')
    try:
        receipt = parse_source_json(read_file(receipt_path, 4096))
    except FileNotFoundError:
        receipt = None
    except DataError as exc:
        raise FilingPreparationError('filing_cache_conflict') from exc
    if receipt is not None:
        digest = receipt.get('document_sha256')
        if (receipt.get('schema_version') != 'finrun-cninfo-filing-cache.1'
                or receipt.get('announcement') != identity or not isinstance(digest, str) or not HASH.fullmatch(digest)
                or receipt.get('acquisition') not in ('official_fetch', 'operator_pinned_copy')):
            raise FilingPreparationError('filing_cache_conflict')
        path = cache_dir / (digest + '.pdf')
        try:
            raw = read_file(path, MAX_DOCUMENT)
        except FileNotFoundError as exc:
            raise FilingPreparationError('filing_cache_conflict') from exc
        if sha256(raw).hexdigest() != digest or (expected_pdf_hash is not None and digest != expected_pdf_hash):
            raise FilingPreparationError('filing_cache_conflict')
        if local_pdf is not None and sha256(read_file(local_pdf, MAX_DOCUMENT)).hexdigest() != expected_pdf_hash:
            raise FilingPreparationError('filing_cache_conflict')
        return path, digest, verify_pdf(raw, filing), receipt['acquisition'], 0
    if local_pdf is not None:
        raw = read_file(local_pdf, MAX_DOCUMENT)
        if sha256(raw).hexdigest() != expected_pdf_hash:
            raise FilingPreparationError('filing_pdf_hash_mismatch')
        acquisition, requests = 'operator_pinned_copy', 0
    else:
        acquisition, requests = 'official_fetch', 1
        try:
            if client is None:
                async with httpx.AsyncClient(follow_redirects=False, trust_env=False) as http:
                    raw = await fetch_pdf(filing.official_url, http)
            else:
                raw = await fetch_pdf(filing.official_url, client)
        except FilingPreparationError as exc:
            raise FilingPreparationError(exc.reason, source_attempts=requests) from exc
    try:
        pages = verify_pdf(raw, filing)
        digest = sha256(raw).hexdigest()
        path = cache_dir / (digest + '.pdf')
        publish_once(path, raw)
        publish_once(receipt_path, filing_json({'schema_version': 'finrun-cninfo-filing-cache.1',
                                              'announcement': identity, 'document_sha256': digest,
                                              'acquisition': acquisition}))
    except FilingPreparationError as exc:
        raise FilingPreparationError(exc.reason, source_attempts=requests) from exc
    except OSError as exc:
        raise FilingPreparationError('filing_storage_unavailable', source_attempts=requests) from exc
    return path, digest, pages, acquisition, requests
