"""合并任意CN/HK/US真实调查标注输入；不预填人工评价。"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'python'))
from finrun_agent.research_validation import document_hash


def load(path):
    value = json.loads(path.read_text(encoding='utf-8'))
    unsigned = {key: item for key, item in value.items() if key != 'content_hash'}
    if value.get('content_hash') != document_hash(unsigned):
        raise ValueError('EVALUATION_INPUT_HASH_MISMATCH')
    return value


def write(path, value):
    with path.open('x', encoding='utf-8', newline='\n') as file:
        json.dump(value, file, ensure_ascii=False, indent=2, sort_keys=True)
        file.write('\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cn-run', required=True, type=Path)
    parser.add_argument('--hk-run', required=True, type=Path)
    parser.add_argument('--us-evaluation', type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    output = args.output if args.output.is_absolute() else ROOT / args.output
    output.mkdir(parents=True, exist_ok=False)
    automatic = {'schema_version': 'investigation-automatic.1', 'cases': []}
    worksheet = {'schema_version': 'investigation-annotation.1', 'cases': []}
    input_hashes = {}
    sources = [('CN', args.cn_run), ('HK', args.hk_run)]
    if args.us_evaluation:
        sources.append(('US', args.us_evaluation))
    for market, directory in sources:
        directory = directory if directory.is_absolute() else ROOT / directory
        a = load(directory / 'automatic.json')
        w = load(directory / 'annotation-worksheet.json')
        automatic['cases'].extend(a['cases'])
        worksheet['cases'].extend(w['cases'])
        input_hashes[f'{market}/automatic.json'] = hashlib.sha256((directory / 'automatic.json').read_bytes()).hexdigest()
        input_hashes[f'{market}/annotation-worksheet.json'] = hashlib.sha256((directory / 'annotation-worksheet.json').read_bytes()).hexdigest()
    automatic['content_hash'] = document_hash(automatic)
    worksheet['content_hash'] = document_hash(worksheet)
    write(output / 'automatic.json', automatic)
    write(output / 'annotation-worksheet.json', worksheet)
    targets = sum(len(case['annotation_targets']) for case in automatic['cases'])
    manifest = {
        'schema_version': 'user-evaluation-input.1', 'result': 'pass',
        'external_model_calls': 0, 'labels_prefilled': False,
        'annotation_targets': targets, 'inputs': input_hashes,
        'outputs': {
            'automatic.json': hashlib.sha256((output / 'automatic.json').read_bytes()).hexdigest(),
            'annotation-worksheet.json': hashlib.sha256((output / 'annotation-worksheet.json').read_bytes()).hexdigest(),
        },
    }
    write(output / 'manifest.json', manifest)
    print(json.dumps({'output': str(output), 'annotation_targets': targets,
                      'labels_prefilled': False}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
