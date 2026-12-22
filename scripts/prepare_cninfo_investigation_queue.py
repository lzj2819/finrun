"""Run the optional trusted host worker for A-share investigation evidence."""
from __future__ import annotations

import argparse
import sys
import asyncio
from datetime import datetime
from filing_worker_control import FilingWorker, exclusive as exclusive_job
from hashlib import sha256
import json
from pathlib import Path
import re

from prepare_report_investigation_evidence import MAX_PACK_BYTES, prepare_cninfo
from finrun_data.cninfo_filing import (HASH, MAX_ANALYSIS_BYTES, FilingPreparationError,
                                     filing_json, publish_once, read_file)
from finrun_tools.history import strict_json
from finrun_data.disclosure_notes import prepare_notes

REQUEST_SCHEMA = 'finrun-cninfo-preparation.1'
STATUS_SCHEMA = 'finrun-cninfo-preparation-status.1'
FINGERPRINT = ('parent_snapshot_sha256', 'parent_report_sha256', 'analysis_sha256')
REQUEST_NAME = re.compile(r'^([a-f0-9]{64}-[a-f0-9]{64})[.]request[.]json$')
PUBLICATION_TIME = re.compile(r'^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:[.][0-9]{1,9})?(?:Z|[+-][0-9]{2}:[0-9]{2})$')
MAX_BATCH = 4


def load_job(path, key):
    request = strict_json(read_file(path, 4096))
    if (not isinstance(request, dict) or set(request) != {'schema_version', 'published_at', *FINGERPRINT}
            or request.get('schema_version') != REQUEST_SCHEMA
            or any(not isinstance(request.get(field), str) or not HASH.fullmatch(request[field])
                   for field in FINGERPRINT)
            or key != request['parent_snapshot_sha256'] + '-' + request['parent_report_sha256']):
        raise FilingPreparationError('filing_request_incompatible')
    return request


def published_job_report(report_raw, job):
    """Rebuild the publication view from the exact stored artifact and Go receipt."""
    if sha256(report_raw).hexdigest() != job['parent_report_sha256']:
        raise FilingPreparationError('filing_request_incompatible')
    published_at = job['published_at']
    try:
        if not isinstance(published_at, str) or not PUBLICATION_TIME.fullmatch(published_at):
            raise ValueError()
        datetime.fromisoformat(published_at)
    except ValueError as exc:
        raise FilingPreparationError('filing_parent_incompatible') from exc
    report = strict_json(report_raw)
    if not isinstance(report, dict) or report.get('input_hash') != job['parent_snapshot_sha256']:
        raise FilingPreparationError('filing_parent_incompatible')
    if report.get('status') == 'validated_candidate' and report.get('formal_report') is False and report.get('published_at') is None:
        # The only authority for this projection is the typed private request
        # written after Go checked the owner-scoped database publication.
        return dict(report, formal_report=True, status='published', published_at=published_at)
    if report.get('status') == 'published' and report.get('formal_report') is True and report.get('published_at') == published_at:
        return report
    raise FilingPreparationError('filing_parent_incompatible')


def raw_job_input(directory, key, kind, digest, limit):
    try:
        raw = read_file(directory / (key + '.' + kind + '.json'), limit)
    except FileNotFoundError as exc:
        raise FilingPreparationError('filing_request_incompatible') from exc
    if sha256(raw).hexdigest() != digest:
        raise FilingPreparationError('filing_request_incompatible')
    return raw


async def process_job(request_path, cache_dir, output_dir, *, client=None):
    match = REQUEST_NAME.fullmatch(request_path.name)
    if not match:
        raise FilingPreparationError('filing_request_incompatible')
    key = match[1]
    queue = request_path.parent
    status_path = queue / (key + '.status.json')
    if status_path.exists():
        return None
    with exclusive_job(queue / (key + '.lock')) as locked:
        if not locked or status_path.exists():
            return None
        job = load_job(request_path, key)
        result = {'schema_version': STATUS_SCHEMA, **{name: job[name] for name in FINGERPRINT}}
        try:
            report_raw = raw_job_input(queue, key, 'report', job['parent_report_sha256'], MAX_PACK_BYTES)
            analysis_raw = raw_job_input(queue, key, 'analysis', job['analysis_sha256'], MAX_ANALYSIS_BYTES)
            report = published_job_report(report_raw, job)
            prepared = await prepare_cninfo(report, analysis_raw, job['analysis_sha256'], output_dir,
                                            cache_dir, client=client)
            # Optional excerpts are independent of the reviewed investigation pack.
            try:
                digest = prepared['document_sha256']
                await prepare_notes(analysis_raw, queue, cache_dir,
                                    local_pdf=cache_dir / (digest + '.pdf'), expected_pdf_hash=digest)
            except (OSError, ValueError, KeyError, TypeError, RuntimeError, ImportError):
                print("Optional disclosure excerpts unavailable", file=sys.stderr)
            result.update(status='ready', reason='',
                          **{name: prepared[name] for name in ('announcement_id', 'document_sha256', 'network_requests')})
        except FilingPreparationError as exc:
            result.update(status='unavailable', reason=exc.reason, network_requests=exc.source_attempts)
        except (OSError, ValueError, TypeError):
            result.update(status='unavailable', reason='filing_request_incompatible', network_requests=None)
        publish_once(status_path, filing_json(result))
        return result


async def process_notes(request, cache_dir):
    key = request.name.split('.')[0]
    legacy = request.name == key + '.notes.request'
    if not HASH.fullmatch(key) or not (legacy or request.name == key + '.notes-v2.request'):
        return None
    directory = request.parent
    # Leave completed legacy jobs immutable. Only an explicit new request
    # may refresh them. Pending old requests can finish with the new checker.
    if legacy and any((directory / (key + suffix)).exists() for suffix in
                      ('.disclosures-v1.json', '.notes.failed', '.notes-v2.request')):
        return None
    failed = directory / (key + '.notes-v2.failed')
    ready = directory / (key + '.disclosures-v2.json')
    with exclusive_job(directory / (key + '.notes.lock')) as locked:
        if not locked or ready.exists() or failed.exists():
            return None
        try:
            raw = read_file(request, MAX_ANALYSIS_BYTES)
            if sha256(raw).hexdigest() != key:
                raise FilingPreparationError('filing_metadata_incompatible')
            notes = await prepare_notes(raw, directory, cache_dir)
            return {'status': 'ready', 'items': len(notes['items'])}
        except (ValueError, TypeError, KeyError, OSError, RuntimeError, ImportError) as exc:
            result = {'status': 'unavailable', 'reason': getattr(exc, 'reason', 'filing_unavailable')}
            publish_once(failed, filing_json(result))
            return result


async def process_batch(queue_dir, cache_dir, output_dir):
    count = 0
    for request in queue_dir.iterdir():
        if count >= MAX_BATCH:
            break
        if request.name.endswith(('.notes.request', '.notes-v2.request')):
            try:
                result = await process_notes(request, cache_dir)
                if result is not None:
                    count += 1
                    print(json.dumps(result), flush=True)
            except (ValueError, OSError):
                print("Disclosure request unavailable", file=sys.stderr)
            continue
        if not REQUEST_NAME.fullmatch(request.name):
            continue
        try:
            result = await process_job(request, cache_dir, output_dir)
        except (OSError, ValueError):
            # An invalid descriptor cannot supply a trusted fingerprint for
            # a status sidecar. Report the filename for operator diagnosis.
            print(json.dumps({'request': request.name, 'status': 'unavailable',
                              'reason': 'filing_request_incompatible'}), flush=True)
            continue
        if result is not None:
            count += 1
            print(json.dumps({'request': request.name, **result}, ensure_ascii=False), flush=True)


async def run(args):
    if not args.watch:
        await process_batch(args.queue_dir, args.cache_dir, args.output_dir)
        return
    import pymupdf  # Fail before signaling readiness if the parser is unavailable.
    worker = FilingWorker(args.queue_dir, args.output_dir, args.cache_dir)
    with worker.watch() as instance:
        while not worker.stopping(instance):
            await process_batch(args.queue_dir, args.cache_dir, args.output_dir)
            worker.pulse(instance)
            for _ in range(10):
                if worker.stopping(instance):
                    return
                await asyncio.sleep(.5)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--queue-dir', required=True, type=Path)
    parser.add_argument('--cache-dir', required=True, type=Path)
    parser.add_argument('--output-dir', required=True, type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--once', action='store_true', help='process one bounded batch (default)')
    mode.add_argument('--watch', action='store_true', help='keep polling the trusted operator queue')
    args = parser.parse_args()
    if not all(path.is_dir() for path in (args.queue_dir, args.cache_dir, args.output_dir)):
        parser.error('队列目录、正文缓存目录和证据登记目录须提前建立。')
    try:
        asyncio.run(run(args))
    except KeyboardInterrupt:
        return


if __name__ == '__main__':
    main()
