"""Independent history-data CLI. Existing runtime reports are unaffected."""
from __future__ import annotations

import argparse
import asyncio
import csv
import datetime as dt
import json
from pathlib import Path
import sys
import uuid

from .errors import DataError
from .history_cache import default_service
from .history_model import json_bytes
from .history_quality import check_balance_sheet


async def run(args) -> int:
    service = default_service()
    try:
        if args.list_versions:
            values = [{k: v for k, v in row.items() if k != 'path'} for row in service.versions(args.market, args.code)]
            print(json.dumps({'versions': values}, ensure_ascii=False))
            return 0
        value = await service.run({'market': args.market, 'code': args.code, 'refresh': args.refresh, 'version': args.cached_version})
        data = value['dataset']
        out = args.output / (args.market + '-' + data['company']['code']) / (dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex[:6])
        out.mkdir(parents=True, exist_ok=False)
        (out / 'envelope.json').write_bytes(json_bytes(value))
        checks = check_balance_sheet(value)
        (out / 'quality-checks.json').write_bytes(json_bytes(checks))
        with (out / 'fields.csv').open('w', encoding='utf-8-sig', newline='') as stream:
            writer = csv.writer(stream)
            writer.writerow(['market','code','period_end','report_type','field','value_decimal','currency','unit','period_start','period_basis','source_field','source_label','missing_reason','raw_sha256'])
            for period in data['periods']:
                if period['period_end'] not in data['display_periods']:
                    continue
                for name, item in period['fields'].items():
                    writer.writerow([args.market,data['company']['code'],period['period_end'],period['report_type'],name,item['value_decimal'],item['currency'],item['amount_unit'],item['period_start'],item['period_basis'],item['source_field'],item['source_label'],item['missing_reason'],item['source_ref']])
        summary = {'result': 'pass', 'market': args.market, 'code': data['company']['code'], 'name': data['company']['name'],
                   'display_periods': len(data['display_periods']), 'fetched_periods': len(data['periods']),
                   'quality': value['quality'], 'request_count': value['request_count'], 'cache': value['cache'],
                   'balance_check': {state: sum(c['state'] == state for c in checks['checks']) for state in ('pass', 'not_evaluable')},
                   'output': str(out), 'input_hash': value['input_hash'], 'effective_hash': value['effective_hash']}
        (out / 'summary.json').write_bytes(json_bytes(summary))
        print(json.dumps(summary, ensure_ascii=False), flush=True)
        return 0
    except DataError as exc:
        print(json.dumps({'result': 'fail', 'error_code': exc.code, 'message': exc.message}, ensure_ascii=False), flush=True)
        return 2


def main() -> int:
    sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description='跨市场原币历史三表；与现有六字段研究流程独立')
    parser.add_argument('--market', choices=('CN','HK','US'), required=True)
    parser.add_argument('--code', required=True)
    parser.add_argument('--refresh', action='store_true')
    parser.add_argument('--cached-version')
    parser.add_argument('--list-versions', action='store_true')
    parser.add_argument('--output', type=Path, default=Path('artifacts/history'))
    return asyncio.run(run(parser.parse_args()))


if __name__ == '__main__':
    raise SystemExit(main())
