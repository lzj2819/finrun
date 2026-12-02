"""M5 离线调查工件核验、人工标注与默认拒绝发布门。"""
from __future__ import annotations

from collections import Counter

from .investigation import replay_investigation
from .research_validation import document_hash

SUPPORT_VALUES = {'supported', 'partial', 'unsupported', 'not_applicable'}
FOLLOWUP_VALUES = {'decisive', 'new_evidence', 'redundant', 'none'}


class EvaluationError(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def fail(code):
    raise EvaluationError(code)


def response_json(row):
    try:
        return __import__('json').loads(row['response']['message']['content'])
    except (KeyError, TypeError, ValueError) as exc:
        raise EvaluationError('REPLAY_RESPONSE_INVALID') from exc


def claim_id(draft):
    return 'claim_' + document_hash({
        'question_id': draft['question_id'], 'type': draft['claim_type'],
        'statement': draft['statement'], 'refs': sorted(set(draft['evidence_refs'])),
    })[:16]


def read_refs_through(log, stop=None):
    rows = log if stop is None else log[:stop]
    return {row['document_sha256'] + ':' + block
            for row in rows if row.get('status') == 'read'
            for block in row.get('block_ids', [])}


def annotation_targets(automatic):
    targets = []
    for case in automatic['cases']:
        targets.extend(case['annotation_targets'])
    return targets


def evaluate_artifact(report, replay, case_id, source_provenance='synthetic', market='unknown'):
    """返回自动核验与待人工填写行；不把模型accept当作语义支持。"""
    replayed = replay_investigation(replay)
    unsigned = {key: value for key, value in report.items() if key != 'content_hash'}
    blocks = {doc['document_sha256'] + ':' + block['block_id']: block
              for doc in replay['documents'] for block in doc['blocks']}
    ledger = report['tool_ledger']
    log = ledger['log']
    read_refs = {sha + ':' + block for sha, block in ledger['read_ids']}
    accepted_refs = {ref for claim in report['claims'] for ref in claim['evidence_refs']}
    counts = ledger['counts']
    budget_valid = (report['model_calls'] == len(report['model_steps']) and report['model_calls'] <= 5
                    and counts['tools'] == len(log) and counts['tools'] <= 32
                    and counts['searches'] == sum(row.get('budget_kind') == 'search' for row in log)
                    and counts['searches'] <= 8
                    and counts['reads'] == sum(row.get('budget_kind') == 'read' for row in log)
                    and counts['reads'] <= 12)
    checks = {
        'content_hash_valid': report.get('content_hash') == document_hash(unsigned),
        'report_replay_equal': replayed['report'] == report,
        'evidence_refs_valid': accepted_refs <= read_refs and accepted_refs <= set(blocks),
        'budget_valid': budget_valid,
    }

    responses = replay['responses']
    planner = next(response_json(row) for row in responses if row['step'] == 'planner_1')
    search_indexes = [index for index, row in enumerate(log) if row.get('operation') == 'search_evidence']
    followup_indexes = search_indexes[2 * len(planner['questions']):]
    followups = []
    followup_rows = []
    for number, log_index in enumerate(followup_indexes, 1):
        before = read_refs_through(log, log_index)
        after = read_refs_through(log)
        new_refs = sorted(after - before)
        used = sorted(set(new_refs) & accepted_refs)
        structural = ('new_evidence_used' if used else 'new_evidence_unused'
                      if new_refs else 'no_new_read_evidence')
        target_id = f'{case_id}:followup:{number}'
        followups.append({
            'target_id': target_id, 'query': log[log_index].get('query'),
            'new_read_refs': new_refs, 'used_in_accepted_claims': used,
            'structural_result': structural,
        })
        followup_rows.append({
            'target_id': target_id, 'case_id': case_id, 'query': log[log_index].get('query'),
            'new_read_refs': new_refs, 'used_in_accepted_claims': used,
            'structural_result': structural, 'contribution': None, 'notes': '',
        })

    claims = []
    for index, row in enumerate(responses):
        if not row['step'].startswith('analyst_'):
            continue
        value = response_json(row)
        if value.get('action') != 'final':
            continue
        review = next((response_json(later) for later in responses[index + 1:]
                       if later['step'].startswith('reviewer_')), None)
        decisions = {decision['claim_id']: decision['decision']
                     for decision in (review or {}).get('decisions', [])}
        for draft in value.get('claims', []):
            cid = claim_id(draft)
            target_id = f"{case_id}:{row['step']}:{cid}"
            refs = list(draft['evidence_refs'])
            claims.append({
                'target_id': target_id, 'case_id': case_id, 'attempt_step': row['step'],
                'claim_id': cid, 'question_id': draft['question_id'],
                'claim_type': draft['claim_type'], 'statement': draft['statement'],
                'evidence_refs': refs,
                'evidence': [{'ref': ref, 'source_text': blocks.get(ref, {}).get('source_text')}
                             for ref in refs],
                'model_decision': ('program_reject' if cid in {
                    row['claim_id'] for row in (report.get('live_evaluation', {}).get('program_rejections', []))
                } else decisions.get(cid, 'not_reviewed')),
                'should_flag': None, 'evidence_support': None,
                'effective_new_finding': None, 'notes': '',
            })

    questions = [{'target_id': f"{case_id}:question:{question['question_id']}",
                  'case_id': case_id, 'question_id': question['question_id'],
                  'text': question['text'], 'observed_status': question['status'],
                  'effective_new_question': None, 'notes': ''}
                 for question in report['questions']]
    abstentions = []
    if report['status'] == 'unresolved':
        abstentions.append({'target_id': f'{case_id}:abstention', 'case_id': case_id,
                            'observed_unresolved': True, 'should_be_unresolved': None, 'notes': ''})
    targets = [row['target_id'] for row in claims + questions + followup_rows + abstentions]
    automatic = {
        'case_id': case_id, 'market': market, 'model_mode': report['model_mode'],
        'source_provenance': source_provenance, 'status': report['status'],
        'content_hash': report['content_hash'], 'checks': checks,
        'valid': all(checks.values()), 'model_calls': report['model_calls'],
        'tool_counts': counts, 'accepted_claims': len(report['claims']),
        'accepted_substantive_claims': sum(c['claim_type'] != 'unresolved' for c in report['claims']),
        'read_blocks': len(read_refs), 'followups': followups,
        'annotation_targets': targets,
    }
    worksheet = {'case_id': case_id, 'claims': claims, 'questions': questions,
                 'followups': followup_rows, 'abstentions': abstentions}
    return automatic, worksheet


def score_worksheet(worksheet, automatic, user_task_status='not_run', comparison_status='not_run'):
    """计算人工标签；允许部分标注，但发布门会拒绝不完整结果。"""
    automatic_cases = {case['case_id']: case for case in automatic['cases']}
    worksheet_cases = {case['case_id']: case for case in worksheet['cases']}
    if set(automatic_cases) != set(worksheet_cases):
        fail('EVALUATION_CASE_SET_MISMATCH')
    expected_targets = set(annotation_targets(automatic))
    actual_targets = [row['target_id'] for case in worksheet['cases']
                      for kind in ('claims', 'questions', 'followups', 'abstentions')
                      for row in case[kind]]
    if len(actual_targets) != len(set(actual_targets)) or set(actual_targets) != expected_targets:
        fail('ANNOTATION_TARGET_SET_MISMATCH')

    all_claims = [row for case in worksheet['cases'] for row in case['claims']]
    all_questions = [row for case in worksheet['cases'] for row in case['questions']]
    all_followups = [row for case in worksheet['cases'] for row in case['followups']]
    all_abstentions = [row for case in worksheet['cases'] for row in case['abstentions']]
    for row in all_claims:
        if row['should_flag'] is not None and type(row['should_flag']) is not bool:
            fail('ANNOTATION_SHOULD_FLAG_INVALID')
        if row['evidence_support'] is not None and row['evidence_support'] not in SUPPORT_VALUES:
            fail('ANNOTATION_SUPPORT_INVALID')
        if row['effective_new_finding'] is not None and type(row['effective_new_finding']) is not bool:
            fail('ANNOTATION_FINDING_INVALID')
    for row in all_questions:
        if row['effective_new_question'] is not None and type(row['effective_new_question']) is not bool:
            fail('ANNOTATION_QUESTION_INVALID')
    for row in all_followups:
        if row['contribution'] is not None and row['contribution'] not in FOLLOWUP_VALUES:
            fail('ANNOTATION_FOLLOWUP_INVALID')
    for row in all_abstentions:
        if row['should_be_unresolved'] is not None and type(row['should_be_unresolved']) is not bool:
            fail('ANNOTATION_ABSTENTION_INVALID')

    annotated_claims = [row for row in all_claims
                        if row['should_flag'] is not None and row['evidence_support'] is not None]
    accepted = [row for row in annotated_claims
                if row['model_decision'] == 'accept' and row['claim_type'] != 'unresolved']
    support_counts = Counter(row['evidence_support'] for row in accepted)
    flagged = [row for row in annotated_claims if row['should_flag'] is True]
    false_passes = [row for row in flagged if row['model_decision'] == 'accept']
    annotated_questions = [row for row in all_questions if row['effective_new_question'] is not None]
    annotated_followups = [row for row in all_followups if row['contribution'] is not None]
    annotated_abstentions = [row for row in all_abstentions if row['should_be_unresolved'] is not None]
    effective_followups = []
    for row in annotated_followups:
        if row['contribution'] == 'decisive' and row['used_in_accepted_claims']:
            effective_followups.append(row)
        elif row['contribution'] == 'new_evidence' and row['new_read_refs']:
            effective_followups.append(row)
    expected_abstentions = [row for row in annotated_abstentions if row['should_be_unresolved'] is True]
    correct_abstentions = [row for row in expected_abstentions if row['observed_unresolved'] is True]
    complete = (len(annotated_claims) == len(all_claims)
                and len(annotated_questions) == len(all_questions)
                and len(annotated_followups) == len(all_followups)
                and len(annotated_abstentions) == len(all_abstentions))
    score = {
        'claim_targets': len(all_claims), 'annotated_claims': len(annotated_claims),
        'accepted_substantive_annotated': len(accepted),
        'evidence_support_counts': dict(sorted(support_counts.items())),
        'evidence_support_rate': (support_counts['supported'] / len(accepted)) if accepted else None,
        'unsupported_accepted': support_counts['unsupported'],
        'should_flag_count': len(flagged), 'false_passes': len(false_passes),
        'false_pass_rate': (len(false_passes) / len(flagged)) if flagged else None,
        'effective_new_findings': sum(row['effective_new_finding'] is True for row in accepted),
        'question_targets': len(all_questions), 'annotated_questions': len(annotated_questions),
        'effective_new_questions': sum(row['effective_new_question'] is True for row in annotated_questions),
        'followup_targets': len(all_followups), 'annotated_followups': len(annotated_followups),
        'effective_followups': len(effective_followups),
        'abstention_targets': len(all_abstentions), 'annotated_abstentions': len(annotated_abstentions),
        'expected_abstentions': len(expected_abstentions),
        'correct_abstention_rate': (len(correct_abstentions) / len(expected_abstentions)) if expected_abstentions else None,
        'annotation_complete': complete,
    }
    reasons = []
    if not all(case['valid'] for case in automatic['cases']):
        reasons.append('SAFETY_CHECK_FAILED')
    if any(case['model_mode'] != 'live_evaluation' for case in automatic['cases']):
        reasons.append('LIVE_EVALUATION_NOT_RUN')
    if any(case['source_provenance'] != 'online' for case in automatic['cases']):
        reasons.append('SYNTHETIC_OR_NONLIVE_INPUT')
    if not complete:
        reasons.append('HUMAN_ANNOTATION_INCOMPLETE')
    if score['unsupported_accepted']:
        reasons.append('UNSUPPORTED_ACCEPTED_CLAIM')
    if score['false_passes']:
        reasons.append('REVIEWER_FALSE_PASS')
    if not score['effective_new_findings']:
        reasons.append('NO_VALIDATED_INCREMENTAL_FINDING')
    if score['followup_targets'] and not score['effective_followups']:
        reasons.append('NO_VALIDATED_FOLLOWUP_CONTRIBUTION')
    if not {'CN', 'HK', 'US'} <= {case['market'] for case in automatic['cases']}:
        reasons.append('MARKET_COVERAGE_INCOMPLETE')
    if comparison_status != 'completed':
        reasons.append('COMPARISON_NOT_RUN')
    if user_task_status != 'completed':
        reasons.append('USER_TASK_EVALUATION_NOT_RUN')
    gate = {'decision': 'hold' if reasons else 'candidate_for_production_review',
            'reasons': reasons, 'production_dispatch': False}
    return score, gate


def finalize_scorecard(automatic, worksheet, user_task_status='not_run', user_task=None, comparison_status='not_run'):
    score, gate = score_worksheet(worksheet, automatic, user_task_status, comparison_status)
    result = {
        'schema_version': 'investigation-evaluation.1',
        'evaluation_mode': ('live_evaluation' if all(case['model_mode'] == 'live_evaluation'
                                                     for case in automatic['cases']) else 'offline_mock'),
        'source_provenance': sorted({case['source_provenance'] for case in automatic['cases']}),
        'automatic': automatic, 'annotation_summary': score,
        'comparison_status': comparison_status, 'user_task_status': user_task_status,
        'release_decision': gate['decision'], 'release_reasons': gate['reasons'],
        'production_dispatch': False,
    }
    if user_task is not None:
        result['user_task'] = user_task
    result['content_hash'] = document_hash(result)
    return result
