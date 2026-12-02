"""Probe the unchanged structured SEC SDK boundary for the first development case."""
from __future__ import annotations

import asyncio
import argparse
import datetime as dt
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'python'))
from finrun_data.errors import DataError
from finrun_data.history_provider import sec_user_agent
from finrun_data.sdk_acquire import acquire


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--ticker', choices=('AAPL', 'MSFT'), default='AAPL')
    args = parser.parse_args()
    output = ROOT / 'artifacts/validation' / ('financial-evidence-existing-sdk-' + dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
    output.mkdir(exist_ok=False)
    payload = {'market': 'US', 'code': args.ticker, 'max_requests': 8, 'max_seconds': 60, 'max_raw_bytes': 12 * 1024 * 1024}
    try:
        data = await acquire(payload, sec_user_agent())
        result = {'kind': 'real_source_unchanged_sdk_probe', 'status': 'ok', 'payload': payload, 'data': data, 'model_calls': 0, 'production_touched': False}
    except DataError as exc:
        result = {'kind': 'real_source_unchanged_sdk_probe', 'status': 'failed', 'error_code': exc.code, 'payload': payload, 'details': exc.details, 'model_calls': 0, 'production_touched': False}
    (output / 'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'output': str(output), 'status': result['status'], 'error_code': result.get('error_code')}))
    return 0 if result['status'] == 'ok' else 2


if __name__ == '__main__':
    raise SystemExit(asyncio.run(main()))
