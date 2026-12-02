"""规范化用户提交的标注并验证任务证据ref；不修改用户判断。"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'python'))
from finrun_agent.research_validation import document_hash

OUT = ROOT / 'artifacts/validation/user-evaluation-20261115'
SUBMITTED = OUT / 'user-submitted'
RUNS = {
    'CN': ROOT / 'artifacts/validation/bilingual-live-semantic-v2-20261115/cn/cn-moutai-live-001/replay.json',
    'HK': ROOT / 'artifacts/validation/bilingual-live-semantic-v2-20261115/hk/hk-tencent-live-002/replay.json',
}


def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def write(path, value):
    with Path(path).open('x', encoding='utf-8', newline='\n') as file:
        json.dump(value, file, ensure_ascii=False, indent=2, sort_keys=True)
        file.write('\n')


def main():
    base = load(OUT / 'annotation-worksheet.json')
    user = load(SUBMITTED / 'annotation-worksheet-original.json')
    evidence = {claim['target_id']: claim['evidence']
                for case in base['cases'] for claim in case['claims']}
    if user.get('content_hash') is not None:
        raise ValueError('EXPECTED_NULL_HASH_FOR_NORMALIZATION')
    for case in user['cases']:
        for claim in case['claims']:
            if claim['target_id'] not in evidence:
                raise ValueError('UNKNOWN_USER_CLAIM_TARGET')
            claim['evidence'] = evidence[claim['target_id']]
    user['content_hash'] = document_hash({key: value for key, value in user.items() if key != 'content_hash'})
    write(SUBMITTED / 'annotation-worksheet.json', user)
    shutil.copyfile(OUT / 'automatic.json', SUBMITTED / 'automatic.json')

    tasks = load(SUBMITTED / 'user-tasks.json')
    summaries = []
    for row in tasks['rows']:
        replay = load(RUNS[row['market']])
        blocks = {doc['document_sha256'] + ':' + block['block_id']
                  for doc in replay['documents'] for block in doc['blocks']}
        refs = row['evidence'].split()
        valid = bool(refs) and set(refs) <= blocks
        summaries.append({'market': row['market'], 'completed': bool(row['started_at'] and row['elapsed_seconds'] > 0
                          and row['changes'].strip() and row['evidence'].strip() and row['unknown'].strip()),
                          'elapsed_seconds': row['elapsed_seconds'], 'errors': row['errors'],
                          'evidence_refs': refs, 'evidence_refs_valid': valid})
    result = {
        'schema_version': 'user-task-evaluation.1',
        'status': 'completed' if all(row['completed'] and row['evidence_refs_valid'] for row in summaries) else 'incomplete',
        'completed_tasks': sum(row['completed'] for row in summaries),
        'total_elapsed_seconds': sum(row['elapsed_seconds'] for row in summaries),
        'total_errors': sum(row['errors'] for row in summaries),
        'rows': summaries,
        'note': '时间与错误次数为用户提交；证据ref由程序核验，未完成独立语义复核。',
    }
    write(SUBMITTED / 'user-task-evaluation.json', result)
    normalization = {
        'schema_version': 'user-evaluation-normalization.1',
        'original_content_hash_null': True, 'labels_modified': False,
        'normalized_content_hash': user['content_hash'],
        'user_task_status': result['status'], 'total_errors': result['total_errors'],
        'original_file': 'annotation-worksheet-original.json',
        'evidence_source': '原始评审输入；只恢复原文数组，不改变用户标签',
    }
    write(SUBMITTED / 'normalization.json', normalization)
    print(json.dumps({'content_hash': user['content_hash'], 'labels_modified': False,
                      'user_task_status': result['status'], 'total_errors': result['total_errors']},
                     ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
