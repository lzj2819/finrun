"""离线应用OCR质量过滤并重建报告；不修改原件、不调用模型。"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

import jsonschema

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'python'))
from finrun_agent.investigation import attach_replay_requests, replay_investigation


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('replay', type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    saved = json.loads(args.replay.read_text(encoding='utf-8'))
    if (args.replay.parent / 'model-responses').is_dir():
        saved = attach_replay_requests(saved, args.replay.parent)
    result = replay_investigation(saved)
    for row, original in zip(result['replay']['responses'], saved['responses']):
        if 'request' in original:
            row['request'] = original['request']
    args.output.mkdir(parents=True, exist_ok=False)
    schema = json.loads((ROOT / 'contracts/schemas/investigation-live-evaluation-report.schema.json').read_text(encoding='utf-8'))
    jsonschema.validate(result['report'], schema)
    for name, value in (('report.json', result['report']), ('replay.json', result['replay'])):
        with (args.output / name).open('x', encoding='utf-8', newline='\n') as file:
            json.dump(value, file, ensure_ascii=False, indent=2, sort_keys=True)
            file.write('\n')
    recovery = {
        'schema_version': 'investigation-quality-recovery.1',
        'new_model_calls': 0, 'original_replay': args.replay.name,
        'program_rejections': result['report']['live_evaluation'].get('program_rejections', []),
        'accepted_claims': len(result['report']['claims']),
        'status': result['report']['status'], 'production_dispatch': False,
    }
    with (args.output / 'recovery.json').open('x', encoding='utf-8') as file:
        json.dump(recovery, file, ensure_ascii=False, indent=2)
    print(json.dumps(recovery, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
