"""规范化最终用户标注并绑定实际模型决定；不改变任何用户标签。"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'python'))
from finrun_agent.research_validation import document_hash


def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def write(path, value):
    with Path(path).open('x', encoding='utf-8', newline='\n') as file:
        json.dump(value, file, ensure_ascii=False, indent=2, sort_keys=True)
        file.write('\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--values', required=True, type=Path)
    parser.add_argument('--base', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    base = load(args.base)
    user = load(args.values)
    output = args.output
    output.mkdir(parents=True, exist_ok=False)
    claims = {claim['target_id']: claim for case in base['cases'] for claim in case['claims']}
    if {claim['target_id'] for case in user['cases'] for claim in case['claims']} != set(claims):
        raise ValueError('USER_CLAIM_TARGET_SET_MISMATCH')
    for case in user['cases']:
        for claim in case['claims']:
            actual = claims[claim['target_id']]
            claim['evidence'] = actual['evidence']
            claim['model_decision'] = actual['model_decision']
    user['content_hash'] = document_hash({key: value for key, value in user.items() if key != 'content_hash'})
    write(output / 'annotation-worksheet.json', user)
    shutil.copyfile(args.base.parent / 'automatic.json', output / 'automatic.json')
    normalization = {
        'schema_version': 'user-evaluation-normalization.1',
        'labels_modified': False, 'model_decisions_rebound_to_actual_result': True,
        'content_hash': user['content_hash'],
        'evidence_source': '最终三市场原始评审输入',
    }
    write(output / 'normalization.json', normalization)
    print(json.dumps({'content_hash': user['content_hash'], 'labels_modified': False,
                      'output': str(output)}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
