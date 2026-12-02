"""One-shot, isolated replay of the approved frozen request. No automatic retries."""
import hashlib
import json
import os
from pathlib import Path
import re
import time
from datetime import datetime, timezone

import evidence_acceptance_runner as acceptance

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / 'artifacts/validation/financial-evidence-executable-approval-20261102-r8'
WIRE = ROOT / 'artifacts/acceptance/evidence-current-mda-bc-20261102-financial-evidence-executable-approval-20261102-r8/AAPL-B_current_MDA/frozen-requests/1-wire.json'
SCOPE = ROOT / 'artifacts/validation/financial-evidence-provider-retry-20261103-r1'
PACK_HASH = 'ced9a9c3deb787b8fe9b34b534929f36cf223b8ab332072c9bd7c7b7ad418b37'
WIRE_HASH = '40c9838d1251f2e8cf5662eff4d79ad1e67cd9ee0dd5c9db60c57889915259cb'
URL = 'https://api.deepseek.com/chat/completions'
LIMIT = 2 * 1024 * 1024


def write_new(path, data):
    with path.open('xb') as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def json_bytes(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')


def main():
    manifest = acceptance.verify_pack(PACK)
    if acceptance.digest(manifest) != PACK_HASH:
        raise ValueError('PACK_HASH_MISMATCH')
    wire = WIRE.read_bytes()
    if len(wire) != 12406 or hashlib.sha256(wire).hexdigest() != WIRE_HASH:
        raise ValueError('WIRE_HASH_MISMATCH')
    if json.loads(wire).get('model') != 'deepseek-flash':
        raise ValueError('WIRE_MODEL_MISMATCH')
    prior = acceptance.RunStore(acceptance.runtime_home(manifest)).load()
    if prior['pending'] != 'AAPL-B_current_MDA:1' or prior['ledger']['sends'] != 1:
        raise ValueError('PREVIOUS_SCOPE_STATE_CHANGED')
    if prior['reservations'][prior['pending']]['reserved_usd'] != '0.0121152':
        raise ValueError('PREVIOUS_RESERVATION_CHANGED')
    plan = {'pack_sha256': PACK_HASH, 'wire_sha256': WIRE_HASH, 'wire_bytes': len(wire),
            'url': URL, 'model': 'deepseek-flash', 'max_posts': 1, 'timeout_seconds': 180,
            'body_limit_bytes': LIMIT, 'request_reserve_usd': '0.0121152',
            'previous_pending_reserve_usd': '0.0121152', 'combined_reserve_usd': '0.0242304',
            'previous_approved_allowance_usd': '0.30',
            'script_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            'recorded_at': datetime.now(timezone.utc).isoformat(),
            'scope_id': SCOPE.name, 'automatic_retry': False}
    receipt = {'user_message': '再试一次，检查一下是哪出了问题',
               'scope': 'one diagnostic replay of exact frozen request',
               'plan_sha256': hashlib.sha256(json_bytes(plan)).hexdigest()}
    SCOPE.mkdir(parents=False, exist_ok=False)
    write_new(SCOPE / 'plan.json', json_bytes(plan))
    write_new(SCOPE / 'receipt.json', json_bytes(receipt))
    write_new(SCOPE / 'wire.json', wire)
    if json.loads((SCOPE / 'plan.json').read_bytes()) != plan or json.loads((SCOPE / 'receipt.json').read_bytes()) != receipt or hashlib.sha256((SCOPE / 'wire.json').read_bytes()).hexdigest() != WIRE_HASH:
        raise ValueError('FROZEN_DIAGNOSTIC_MISMATCH')
    # Configuration is read only after both the original pack and the new plan are verified.
    import model_settings
    settings = model_settings.load()
    if settings.model != 'deepseek-flash':
        raise ValueError('CONFIG_MODEL_MISMATCH')
    import httpx
    # This exclusive, synced reservation is written before the only possible POST.
    write_new(SCOPE / 'reservation.json', json_bytes({'status': 'pending', 'reserved_usd': '0.0121152', 'max_posts': 1}))
    started = time.monotonic()
    result = {'status': 'unknown', 'cost_usd': None, 'reserve_status': 'pending'}
    body = bytearray()
    try:
        with httpx.Client(timeout=180.0, follow_redirects=False, trust_env=False) as client:
            with client.stream('POST', URL, content=wire, headers={'Authorization': 'Bearer ' + settings.key, 'Content-Type': 'application/json'}) as response:
                result['http_status'] = response.status_code
                result['headers'] = {}
                for key in ('content-type', 'retry-after', 'request-id'):
                    value = response.headers.get(key)
                    if value and re.fullmatch(r'[A-Za-z0-9 .,:;_+/=-]{1,200}', value):
                        result['headers'][key] = value
                write_new(SCOPE / 'response-metadata.json', json_bytes({
                    'http_status': response.status_code, 'headers': result['headers']}))
                for chunk in response.iter_bytes():
                    if len(body) + len(chunk) > LIMIT:
                        result['response_size_exceeded'] = True
                        raise ValueError('PROVIDER_REPLY_SIZE_EXCEEDED')
                    body.extend(chunk)
        write_new(SCOPE / 'response-body.bin', bytes(body))
        try:
            payload = json.loads(body)
            if isinstance(payload, dict):
                if isinstance(payload.get('model'), str) and re.fullmatch(r'[A-Za-z0-9_.-]{1,100}', payload['model']):
                    result['provider_model'] = payload['model']
                usage = payload.get('usage')
                if isinstance(usage, dict):
                    result['usage'] = {k: v for k, v in usage.items() if re.fullmatch(r'[A-Za-z0-9_]{1,80}', k) and type(v) in (int, float) and 0 <= v < 10**12}
                error = payload.get('error')
                if isinstance(error, dict):
                    result['provider_error'] = {k: v for k, v in error.items() if k in ('type', 'code') and isinstance(v, str) and re.fullmatch(r'[A-Za-z0-9_.-]{1,100}', v)}
        except (ValueError, UnicodeError):
            result['parse'] = 'invalid_json'
        result['status'] = 'response_received'
    except Exception as exc:
        result['status'] = 'transport_or_archive_failure'
        result['exception_type'] = type(exc).__name__
        if body and not (SCOPE / 'response-body.bin').exists():
            write_new(SCOPE / 'response-partial.bin', bytes(body))
    result['elapsed_seconds'] = round(time.monotonic() - started, 3)
    write_new(SCOPE / 'result.json', json_bytes(result))
    print(json.dumps({'status': result['status'], 'http_status': result.get('http_status')}))


if __name__ == '__main__':
    try:
        main()
    except Exception:
        print('{"status":"stopped_before_or_after_send"}')
        raise SystemExit(1)
