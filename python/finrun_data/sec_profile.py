"""Lossless SEC submissions capture. Only a single bounded gzip member is valid."""
from __future__ import annotations

import base64
import hashlib
import zlib

from .errors import DataError

MAX_PROFILE_BYTES = 8 * 1024 * 1024


def inflate_profile(wire: bytes) -> bytes:
    decoder = zlib.decompressobj(wbits=31)
    try:
        plain = decoder.decompress(wire, MAX_PROFILE_BYTES + 1)
    except zlib.error as exc:
        raise DataError('SOURCE_FORMAT_CHANGED', 'SEC 公司资料压缩格式或校验码无效') from exc
    if len(plain) > MAX_PROFILE_BYTES:
        raise DataError('SOURCE_RESPONSE_TOO_LARGE', 'SEC 公司资料解压后超过 8 MiB')
    if not decoder.eof or decoder.unused_data or decoder.unconsumed_tail:
        raise DataError('SOURCE_FORMAT_CHANGED', 'SEC 公司资料压缩流不完整或包含额外内容')
    return plain


def profile_body(record: dict) -> bytes:
    raw = base64.b64decode(record['body_base64'], validate=True)
    if 'body_encoding' not in record and 'decoded_sha256' not in record:
        return raw
    if record.get('kind') != 'sec_profile' or record.get('body_encoding') != 'gzip':
        raise DataError('HISTORY_ANALYSIS_INTEGRITY_FAILED', '公司资料编码不受支持')
    body = inflate_profile(raw)
    if record.get('decoded_sha256') != hashlib.sha256(body).hexdigest():
        raise DataError('HISTORY_ANALYSIS_INTEGRITY_FAILED', 'SEC 公司资料解压后摘要不一致')
    return body
