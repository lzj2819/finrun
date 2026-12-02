"""离线比较失败run的初次/补查证据与终稿草案；不调用模型。"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


def request_data(request):
    text = request['messages'][1]['content']
    return json.loads(text.split('INPUT_DATA\n', 1)[1].split('\nOUTPUT_SCHEMA\n', 1)[0])


def response_value(response):
    return json.loads(response['message']['content'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run_directory', type=Path)
    args = parser.parse_args()
    directory = args.run_directory
    requests = [json.loads((directory / 'model-responses' / f'{number:04d}-request.json').read_text(encoding='utf-8'))
                for number in (2, 3)]
    responses = [json.loads((directory / 'model-responses' / f'{number:04d}-response.json').read_text(encoding='utf-8'))
                 for number in (2, 3)]
    initial = {row['ref'] for row in request_data(requests[0])['evidence']}
    followup = {row['ref'] for row in request_data(requests[1])['evidence']}
    new_refs = sorted(followup - initial)
    search = response_value(responses[0])
    final = response_value(responses[1])
    if search.get('action') != 'search_more' or final.get('action') != 'final':
        raise ValueError('NOT_A_FOLLOWUP_ATTEMPT')
    claims = []
    used = set()
    for claim in final['claims']:
        refs = set(claim['evidence_refs'])
        new_used = sorted(refs & set(new_refs))
        used.update(new_used)
        claims.append({'question_id': claim['question_id'], 'claim_type': claim['claim_type'],
                       'evidence_refs': sorted(refs), 'new_followup_refs_used': new_used})
    failure = json.loads((directory / 'result.json').read_text(encoding='utf-8'))
    result = {
        'schema_version': 'investigation-followup-analysis.1',
        'run_directory': directory.name,
        'followup_query': search['search']['query'],
        'initial_evidence_count': len(initial), 'followup_evidence_count': len(followup),
        'new_followup_refs': new_refs, 'new_followup_refs_used_in_final_draft': sorted(used),
        'claims': claims,
        'structural_result': 'new_evidence_in_final_draft' if used else 'no_new_evidence_used',
        'publication_status': 'not_published',
        'failure_code': failure.get('error_code'),
        'external_model_calls': 0,
        'note': 'This is an offline analysis of actual requests/responses, not an accepted report or semantic quality proof.',
    }
    result['content_hash'] = hashlib.sha256(json.dumps(result, ensure_ascii=False, sort_keys=True,
                                                       separators=(',', ':')).encode('utf-8')).hexdigest()
    with (directory / 'followup-analysis.json').open('x', encoding='utf-8', newline='\n') as file:
        json.dump(result, file, ensure_ascii=False, indent=2, sort_keys=True)
        file.write('\n')
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
