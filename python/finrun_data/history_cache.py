"""24-hour immutable history cache. Failed refresh never falls back silently."""
from __future__ import annotations

import asyncio
import copy
import datetime as dt
import json
import os
from pathlib import Path
import re
import uuid
import weakref

from .errors import DataError
from .history_model import CN_INDUSTRY_POLICY_V2, CN_INDUSTRY_POLICY_V3, digest, json_bytes, symbol, validate_envelope
from .history_provider import HistoryProvider, replay
from .sources import utc_now
from .quota import DirectoryQuota, secure_directory

TTL_SECONDS = 24 * 60 * 60
HISTORY_CACHE_QUOTA_BYTES = 2 * 1024 * 1024 * 1024


class HistoryService:
    def __init__(self, directory: Path, provider: HistoryProvider | None = None, *, clock=None):
        self.directory = directory
        self.provider = provider or HistoryProvider()
        self.clock = clock or (lambda: dt.datetime.now(dt.timezone.utc))
        self.locks: dict[str, asyncio.Lock] = {}
        self.quota = DirectoryQuota(directory, HISTORY_CACHE_QUOTA_BYTES)

    @staticmethod
    def validate_input(payload: dict) -> dict:
        if not isinstance(payload, dict) or set(payload) - {'market', 'code', 'refresh', 'version'} or not {'market', 'code'} <= set(payload):
            raise DataError('INVALID_HISTORY_INPUT', '历史入口仅接受market/code/refresh/version')
        market = payload['market']
        code = symbol(market, payload['code'])
        if type(payload.get('refresh', False)) is not bool:
            raise DataError('INVALID_HISTORY_INPUT', 'refresh必须是布尔值')
        version = payload.get('version')
        if version is not None and (not isinstance(version, str) or not re.fullmatch('[a-f0-9]{64}', version) or payload.get('refresh')):
            raise DataError('INVALID_HISTORY_INPUT', 'version须为SHA256，不能同时强制刷新')
        return {'market': market, 'code': code, 'refresh': payload.get('refresh', False), 'version': version}

    def key(self, market: str, code: str, *, mapping: str | None = None) -> str:
        # Include the adapter mapping version so future semantics never reuse
        # cached data produced with an older financial mapping.
        from .history_model import mapping_version
        return digest({'market': market, 'code': symbol(market, code), 'mapping_version': mapping or mapping_version(market)})

    @staticmethod
    def matches(market: str, code: str, company: dict) -> bool:
        if company['market'] != market:
            return False
        if market == 'CN':
            from .selection import normalize_code
            normalized, hint = normalize_code(code)
            return company['code'] == normalized and (hint is None or company['exchange'] == hint)
        return symbol(market,company['code']) == symbol(market,code)

    def versions(self, market: str, code: str) -> list[dict]:
        from .history_model import MAPPING_VERSION
        keys = [self.key(market, code)]
        if market == 'HK':keys.append(self.key(market,code,mapping=MAPPING_VERSION))
        result=[]
        for key in keys:result.extend(self._versions_in(market,code,key))
        return sorted(result, key=lambda r: (r['observed_at'], r['path'].name), reverse=True)

    def _versions_in(self, market: str, code: str, key: str) -> list[dict]:
        directory = self.directory / key
        result = []
        if not directory.exists():
            return result
        if directory.is_symlink():
            raise DataError('CACHE_INTEGRITY_FAILED', '缓存目录不能是符号链接')
        for path in directory.glob('*.json'):
            if path.is_symlink() or path.stat().st_size > 24 * 1024 * 1024:
                raise DataError('CACHE_INTEGRITY_FAILED', '缓存对象类型或大小不合法')
            try:
                value = json.loads(path.read_bytes())
                validate_envelope(value)
            except (ValueError, OSError) as exc:
                raise DataError('CACHE_INTEGRITY_FAILED', '缓存对象不完整；未回退到其他旧版本') from exc
            if not self.matches(market,code,value['dataset']['company']):
                raise DataError('CACHE_INTEGRITY_FAILED', '缓存身份不匹配')
            if self.key(market,code,mapping=value['dataset']['mapping_version']) != key:
                raise DataError('CACHE_INTEGRITY_FAILED','缓存版本与映射命名空间不一致')
            result.append({'version': value['input_hash'], 'observed_at': value['dataset']['observed_at'], 'path': path})
        return sorted(result, key=lambda r: (r['observed_at'], r['path'].name), reverse=True)

    def _view(self, value: dict, key: str, state: str) -> dict:
        value = copy.deepcopy(value)
        age = max(0, (self.clock() - dt.datetime.fromisoformat(value['dataset']['observed_at'])).total_seconds())
        value['cache'] = {'state': state, 'age_seconds': int(age), 'ttl_seconds': TTL_SECONDS,
                          'key': key, 'version': value['input_hash'], 'stale': age >= TTL_SECONDS,
                          'requests_this_call': value['request_count'] if state == 'network' else 0}
        return value

    def _save(self, directory: Path, name: str, value: dict) -> None:
        secure_directory(directory)
        if directory.is_symlink():
            raise DataError('CACHE_INTEGRITY_FAILED', '缓存目录不能是符号链接')
        temporary = directory / ('.pending-' + uuid.uuid4().hex)
        final = directory / name
        raw = json_bytes(value)
        if len(raw) > 24 * 1024 * 1024:
            raise DataError('HISTORY_RESULT_TOO_LARGE', '历史封套超过24MiB')
        with self.quota.locked():
            self.quota.reserve(len(raw))
            try:
                with temporary.open('xb') as stream:
                    stream.write(raw)
                    stream.flush()
                    os.fsync(stream.fileno())
                # Exclusive link publication is atomic and cannot overwrite an
                # immutable version on Unix, where rename would replace it.
                os.link(temporary, final)
            finally:
                if temporary.exists():
                    temporary.unlink()

    async def run(self, payload: dict) -> dict:
        args = self.validate_input(payload)
        market, code = args['market'], args['code']
        key = self.key(market, code)
        async with self.locks.setdefault(key, asyncio.Lock()):
            versions = self.versions(market, code)
            current = [r for r in versions if r['path'].parent.name == key]
            chosen = next((r for r in versions if r['version'] == args['version']), None) if args['version'] else (current[0] if current else None)
            if args['version'] and chosen is None:
                raise DataError('CACHE_VERSION_NOT_FOUND', '没有找到指定历史版本')
            if chosen:
                age = (self.clock() - dt.datetime.fromisoformat(chosen['observed_at'])).total_seconds()
                if args['version'] or not args['refresh'] and 0 <= age < TTL_SECONDS:
                    value = json.loads(chosen['path'].read_bytes())
                    replay(value)
                    # Old policy snapshots remain explicitly addressable. A new
                    # query must obtain its own current source-backed decision.
                    old_policy = market == 'CN' and value['dataset']['company'].get('industry_policy') in (
                        CN_INDUSTRY_POLICY_V2, CN_INDUSTRY_POLICY_V3)
                    if args['version'] or not old_policy:
                        return self._view(value, chosen['path'].parent.name, 'explicit_version' if args['version'] else 'hit')
            try:
                value = await self.provider.fetch(market, code)
                replay(value)
                if not self.matches(market,code,value['dataset']['company']):
                    raise DataError('DATA_IDENTITY_MISMATCH','来源返回的证券与缓存请求身份不一致')
                from .history_model import mapping_version
                if value['dataset']['mapping_version'] != mapping_version(market):
                    raise DataError('HISTORY_INTEGRITY_FAILED','来源未使用当前市场映射版本；不能将旧映射当作当前缓存')
            except DataError as exc:
                try:
                    self._save(self.directory / key / 'failures', uuid.uuid4().hex + '.json',
                               {'at': utc_now(), 'code': exc.code, 'raw_responses': exc.details.get('raw_responses', [])})
                except DataError as storage:
                    storage.details.update(raw_responses=exc.details.get('raw_responses',[]),prior_source_error=exc.code)
                    raise
                raise
            stamp = self.clock().strftime('%Y%m%dT%H%M%S%fZ')
            try:self._save(self.directory / key, stamp + '-' + value['input_hash'] + '-' + uuid.uuid4().hex[:8] + '.json', value)
            except DataError as storage:
                storage.details.update(raw_responses=value.get('raw_responses',[]))
                raise
            return self._view(value, key, 'network')


_services = weakref.WeakKeyDictionary()


def default_service() -> HistoryService:
    loop = asyncio.get_running_loop()
    if loop not in _services:
        root = Path(__file__).resolve().parents[2]
        directory = Path(os.environ.get('FINRUN_HISTORY_CACHE_DIR', str(root / '.cache/history-data')))
        _services[loop] = HistoryService(directory)
    return _services[loop]
