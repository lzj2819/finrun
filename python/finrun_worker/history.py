"""Data-only driver: one authenticated Go fetch, no model or checkpoint keys."""
from __future__ import annotations

import json
import sys

from .driver import Bootstrap, WorkerError, _json, ID, HASH, MAX_BOOTSTRAP, post, validate_bootstrap


def read_bootstrap(stream) -> Bootstrap:
    raw = stream.readline(MAX_BOOTSTRAP + 1)
    if len(raw) > MAX_BOOTSTRAP or not raw.endswith(b'\n'):
        raise WorkerError('BOOTSTRAP_FRAME')
    obj = _json(raw)
    version=obj.get('protocol_version')
    if version not in (3,5) or type(version) is not int:
        raise WorkerError('INVALID_BOOTSTRAP')
    # Reuse the proven strict six-field validation; no model/DSN extensions are
    # accepted. The alternate number is restored on the resulting bootstrap.
    obj['protocol_version'] = 1
    value = validate_bootstrap(obj)
    return Bootstrap(value.run_id, value.attempt_id, value.epoch, value.attempt_token, value.go_url, version)


def run(bootstrap: Bootstrap, sender=post) -> dict:
    if bootstrap.protocol_version not in (3,5):
        raise WorkerError('INVALID_BOOTSTRAP')
    frozen = sender(bootstrap, 'fetch', {})
    if (set(frozen) != {'snapshot_id', 'snapshot_hash'} or not isinstance(frozen['snapshot_id'], str)
            or frozen['snapshot_id'] != bootstrap.run_id or not ID.fullmatch(frozen['snapshot_id'])
            or not isinstance(frozen['snapshot_hash'], str) or not HASH.fullmatch(frozen['snapshot_hash'])):
        raise WorkerError('FETCH_CONTRACT')
    if bootstrap.protocol_version==5:
        computed=sender(bootstrap,'metrics',{})
        if set(computed)!={'metrics_ref'} or not isinstance(computed['metrics_ref'],str) or not HASH.fullmatch(computed['metrics_ref']):raise WorkerError('METRICS_CONTRACT')
        return {'protocol_version':5,'run_id':bootstrap.run_id,'attempt_id':bootstrap.attempt_id,'status':'history_check_ready',**frozen,'metrics_ref':computed['metrics_ref']}
    return {'protocol_version': 3, 'run_id': bootstrap.run_id, 'attempt_id': bootstrap.attempt_id,
            'status': 'history_ready', **frozen, 'metrics_ref': ''}


def main() -> int:
    try:
        result = run(read_bootstrap(sys.stdin.buffer))
        sys.stdout.write(json.dumps(result, separators=(',', ':')) + '\n')
        sys.stdout.flush()
        return 0
    except WorkerError as exc:
        sys.stderr.write(json.dumps({'component': 'history-worker', 'error_code': exc.code}) + '\n')
        return 1
    except Exception:
        sys.stderr.write('{"component":"history-worker","error_code":"WORKER_INTERNAL"}\n')
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
