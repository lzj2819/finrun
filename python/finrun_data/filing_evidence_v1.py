"""受限中英文PDF语义块与检索配置；OCR低置信块默认隔离。"""
from __future__ import annotations

import hashlib
from pathlib import Path
import re

BILINGUAL_PARSER_VERSION = 'filing-pdf-evidence.2.bilingual'
BILINGUAL_INDEX_VERSION = 'filing-retrieval.2.bilingual'
BILINGUAL_COUNTER_QUERY = 'but however offset decline risk limitation 但是 然而 风险 限制 抵销 下降 原因'
SECTION_LOCATOR = 'management-discussion'
SECTION_HEADING = '管理层讨论与分析 / Management Discussion and Analysis'
TOKEN = re.compile(r'[a-z0-9]+|[一-鿿]+', re.I)
OCR_CONFIDENCE_THRESHOLD = 70.0


def bilingual_tokens(text):
    result = []
    for match in TOKEN.finditer(text.lower()):
        value = match.group(0)
        if value.isascii() or len(value) <= 2:
            result.append(value)
        else:
            result.extend(value[index:index + 2] for index in range(len(value) - 1))
    return result


def split_long(text, maximum=1600):
    if len(text) <= maximum:
        return [text]
    pieces = []
    while len(text) > maximum:
        boundary = max(text.rfind('\n', 0, maximum), text.rfind('。', 0, maximum),
                       text.rfind('. ', 0, maximum))
        if boundary < maximum // 2:
            boundary = maximum
        else:
            boundary += 1
        pieces.append(text[:boundary].strip())
        text = text[boundary:].strip()
    if text:
        pieces.append(text)
    return pieces


def semantic_segments(page):
    """合并短行/布局段，保留bbox和OCR置信度，避免独立碎片。"""
    raw = []
    for segment in page.get('segments', []):
        text = re.sub(r'\s+', ' ', segment.get('text', '')).strip()
        if text:
            raw.append({**segment, 'text': text})
    if not raw:
        for line in page.get('text', '').splitlines():
            text = re.sub(r'\s+', ' ', line).strip()
            if text:
                raw.append({'text': text})
    merged = []
    for segment in raw:
        if merged and len(merged[-1]['text']) + len(segment['text']) + 1 <= 900:
            previous = merged[-1]
            previous_length = len(previous['text'])
            previous['text'] += ' ' + segment['text']
            if previous.get('bbox') and segment.get('bbox'):
                a, b = previous['bbox'], segment['bbox']
                previous['bbox'] = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]
            if 'confidence' in previous and 'confidence' in segment:
                total = previous_length + len(segment['text'])
                previous['confidence'] = round((previous['confidence'] * previous_length
                                                + segment['confidence'] * len(segment['text'])) / max(total, 1), 2)
            previous.setdefault('low_confidence_words', []).extend(segment.get('low_confidence_words', []))
        else:
            merged.append(dict(segment))
    result = []
    for segment in merged:
        for piece in split_long(segment['text']):
            result.append({**segment, 'text': piece})
    return result


def document_from_pages(pages, document_sha256, company, report_period, source, coverage):
    if not 1 <= len(pages) <= 40 or not re.fullmatch(r'[a-f0-9]{64}', document_sha256):
        raise ValueError('FILING_INPUT_INVALID')
    blocks = []
    offset = 0
    excluded = 0
    for page in pages:
        previous = None
        for number, segment in enumerate(semantic_segments(page), 1):
            confidence = segment.get('confidence')
            if page.get('extraction') == 'ocr' and confidence is not None and confidence < OCR_CONFIDENCE_THRESHOLD:
                excluded += 1
                continue
            piece = segment['text']
            block_id = f"/page[{page['page']}]/block[{number}]"
            start = offset
            offset += len(piece)
            block = {
                'block_id': block_id, 'dom_locator': block_id,
                'document_sha256': document_sha256,
                'chunk_sha256': hashlib.sha256(piece.encode('utf-8')).hexdigest(),
                'source_text': piece, 'source_start': start, 'source_end': offset,
                'type': 'paragraph', 'section_path': [SECTION_LOCATOR],
                'parent_locator': SECTION_LOCATOR, 'parent_block_id': None,
                'child_block_ids': [], 'neighbor_ids': [], 'source_links': [],
                'table_context': None, 'parse_status': 'complete',
                'page_number': page['page'], 'layout_bbox': segment.get('bbox'),
                'extraction_method': page.get('extraction', 'native'),
                'quality_status': 'native' if page.get('extraction') != 'ocr' else 'ocr_accepted',
                'extraction_confidence': confidence,
                'low_confidence_words': segment.get('low_confidence_words', [])[:20],
            }
            if previous is not None:
                previous['neighbor_ids'].append(block_id)
                block['neighbor_ids'].append(previous['block_id'])
            blocks.append(block)
            previous = block
            offset += 1
    if not blocks or offset > 2_000_000 or len(blocks) > 5000:
        raise ValueError('FILING_TEXT_COVERAGE_INVALID')
    section = {'locator': SECTION_LOCATOR, 'heading': SECTION_HEADING, 'level': 1,
               'source_start': 0, 'source_end': offset}
    lengths = [len(block['source_text']) for block in blocks]
    coverage = {**coverage, 'candidate_blocks': len(blocks) + excluded,
                'excluded_low_confidence_blocks': excluded, 'accepted_blocks': len(blocks),
                'ocr_confidence_threshold': OCR_CONFIDENCE_THRESHOLD,
                'mean_block_characters': round(sum(lengths) / len(lengths), 2),
                'minimum_block_characters': min(lengths), 'maximum_block_characters': max(lengths)}
    document = {
        'document_sha256': document_sha256, 'parser_version': BILINGUAL_PARSER_VERSION,
        'alignment': 'unaligned', 'blocks': blocks, 'sections': [section],
        'containers': [section], 'source_characters': offset,
        'source_offset_unit': 'decoded_unicode_characters',
        'structural_limits': {'max_pages': 40, 'max_characters': 2_000_000,
                              'max_blocks': 5000, 'merge_target_characters': 900,
                              'max_block_characters': 1600},
        'coverage': coverage,
    }
    manifest = {
        'document_sha256': document_sha256, 'company': company,
        'report_period': report_period, 'parser_version': BILINGUAL_PARSER_VERSION,
        'retrieval_profile': 'bilingual', 'source': source,
        'sections': [{'locator': SECTION_LOCATOR, 'heading': SECTION_HEADING}],
        'coverage': coverage,
    }
    return document, manifest


def native_segments(page):
    segments = []
    for block in page.get_text('blocks'):
        if len(block) < 7 or block[6] != 0:
            continue
        segments.append({'text': block[4], 'bbox': list(block[:4])})
    return segments


def ocr_segments(page):
    import fitz
    import io
    import pytesseract
    from PIL import Image
    image = Image.open(io.BytesIO(page.get_pixmap(matrix=fitz.Matrix(2, 2)).tobytes('png')))
    data = pytesseract.image_to_data(image, lang='chi_sim+eng', config='--psm 6',
                                     output_type=pytesseract.Output.DICT)
    grouped = {}
    for index, text in enumerate(data['text']):
        text = text.strip()
        if not text:
            continue
        key = (data['block_num'][index], data['par_num'][index], data['line_num'][index])
        grouped.setdefault(key, []).append(index)
    segments = []
    for indexes in grouped.values():
        words, confidences, low = [], [], []
        boxes = []
        for index in indexes:
            words.append(data['text'][index].strip())
            confidence = float(data['conf'][index])
            confidences.append(confidence)
            if confidence < OCR_CONFIDENCE_THRESHOLD:
                low.append(data['text'][index].strip())
            boxes.append((data['left'][index], data['top'][index], data['width'][index], data['height'][index]))
        if not words:
            continue
        bbox = [min(box[0] for box in boxes), min(box[1] for box in boxes),
                max(box[0] + box[2] for box in boxes), max(box[1] + box[3] for box in boxes)]
        segments.append({'text': ' '.join(words), 'bbox': bbox,
                         'confidence': round(sum(confidences) / len(confidences), 2),
                         'low_confidence_words': low})
    return segments


def parse_pdf(path, document_sha256, company, report_period, source, page_start, page_end, ocr=False):
    """只读指定页；原生乱码必须失败，OCR低置信块默认排除。"""
    path = Path(path)
    if hashlib.sha256(path.read_bytes()).hexdigest() != document_sha256:
        raise ValueError('FILING_DOCUMENT_HASH_MISMATCH')
    if not 1 <= page_start <= page_end or page_end - page_start >= 40:
        raise ValueError('FILING_PAGE_RANGE_INVALID')
    import fitz
    pdf = fitz.open(path)
    if page_end > len(pdf):
        raise ValueError('FILING_PAGE_RANGE_INVALID')
    pages = []
    for number in range(page_start, page_end + 1):
        page = pdf[number - 1]
        if ocr:
            pages.append({'page': number, 'text': '', 'segments': ocr_segments(page), 'extraction': 'ocr'})
        else:
            segments = native_segments(page)
            text = '\n'.join(segment['text'] for segment in segments)
            if text and text.count('�') / len(text) > 0.01:
                raise ValueError('TEXT_EXTRACTION_UNREADABLE')
            pages.append({'page': number, 'text': text, 'segments': segments, 'extraction': 'native'})
    coverage = {'page_start': page_start, 'page_end': page_end,
                'scope': 'selected pages only; not complete filing coverage',
                'extraction_method': 'ocr' if ocr else 'native_text',
                'ocr_semantics_require_additional_review': bool(ocr)}
    return document_from_pages(pages, document_sha256, company, report_period, source, coverage)
