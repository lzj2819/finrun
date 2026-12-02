"""Ablation: can a no-model pipeline reproduce the live findings? (附J #6)

This is the baseline experiment every future agent-role decision builds on.
Two deterministic variants run per market, both through the REAL compiler
(catalog_for + compile_findings) — never bypassing any contract:

- V1 "default window": controlled_plan as-is (history = largest allowed set).
- V2 "smallest window": identical, except the history question takes the
  smallest allowed_metric_ref_set.

Statement rule (附J #6): select every allowed option of every question (each
option is pre-predicated to its fact's state); one theme per topic; one
verification request per blocked option with the first allowed reason. The
comparison with the live findings is per-question on semantic fields
(predicate, fact_ids, text, option set), plus verification requests and
question_results. Differences are REPORTED, not asserted away — the three
outcomes (identical / few fields / broadly different) are the measurement.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'python'))

from finrun_tools.history_metrics import digest
from finrun_agent.research_v28.tools import ResearchToolSession
from finrun_agent.research_v28.validation import compile_plan
from finrun_agent.research_v28.profile import SLOTS, controlled_plan, profile_for
from finrun_agent.research_v28.catalog import catalog_for
from finrun_agent.research_v28.compiler import compile_findings
from finrun_agent.research_v28.effects import validated_documents

ROOT = Path(__file__).resolve().parents[2]
MARKETS = ('CN', 'HK', 'US')
BLOCKED_PREDICATES = ('missing_dependency', 'relation_unavailable')


def fixture():
    return json.loads((ROOT / 'contracts/fixtures/research-2.8-live-regressions.json').read_text(encoding='utf-8'))


def ablation_plan(session, *, smallest_window):
    value = controlled_plan(session, optional=True)
    if smallest_window:
        windows = profile_for(session)['slots']['history']['allowed_metric_ref_sets']
        for question in value['questions']:
            if question['slot_id'] == 'history':
                question['required_metric_refs'] = windows[0]
    return compile_plan(value, session)


def ablation_selection(session, plan):
    catalog = catalog_for(plan, session)
    slot_by_question = {q.question_id: q.slot_id for q in plan.questions}
    # history is not in SLOTS; its topic is fixed by the profile contract.
    topic_of = {slot: spec[0] for slot, spec in SLOTS.items()}
    topic_of['history'] = 'period_comparability'
    topic_by_question = {qid: topic_of[slot] for qid, slot in slot_by_question.items()}
    options_by_question = {}
    for question, contract in catalog['answer_contracts'].items():
        options_by_question[question] = [catalog['options'][oid] for oid in contract['allowed_option_ids']]
    themes, theme_index = [], {}
    statements = []
    for question in plan.questions:
        topic = topic_by_question[question.question_id]
        if topic not in theme_index:
            theme_index[topic] = len(themes)
            themes.append({'theme_id': topic, 'statements': [], 'verification_requests': []})
        theme = themes[theme_index[topic]]
        for index, option in enumerate(options_by_question[question.question_id]):
            statement_id = 's_%s_%02d' % (slot_by_question[question.question_id], index)
            theme['statements'].append({'option_id': option['option_id'], 'statement_id': statement_id})
            statements.append(option)
            if option['predicate'] in BLOCKED_PREDICATES:
                scope = catalog['scopes'][option['scope_id']]
                theme['verification_requests'].append({
                    'question_id': question.question_id, 'scope_id': option['scope_id'],
                    'missing_evidence': sorted(scope['allowed_missing_evidence'])[0]})
    selection = {
        'schema_version': 'research-analysis-selection.2.8',
        'binding': session.context.binding.model_dump(mode='json'),
        'plan_hash': catalog['plan_hash'], 'catalog_hash': catalog['catalog_hash'],
        'themes': themes,
    }
    return selection, catalog


def semantic_rows(findings):
    rows = []
    for statement in findings['statements'] if isinstance(findings, dict) else [s.model_dump(mode='json') for s in findings.statements]:
        row = dict(statement) if isinstance(statement, dict) else statement.model_dump(mode='json')
        rows.append({k: row[k] for k in ('question_id', 'option_id', 'predicate', 'fact_ids', 'text')})
    return sorted(rows, key=lambda r: (r['question_id'], r['option_id']))


def question_option_sets(findings):
    sets = {}
    for statement in findings['statements'] if isinstance(findings, dict) else [s.model_dump(mode='json') for s in findings.statements]:
        row = dict(statement) if isinstance(statement, dict) else statement.model_dump(mode='json')
        sets.setdefault(row['question_id'], set()).add(row['option_id'])
    return sets


def verification_rows(selection_or_themes):
    themes = selection_or_themes['themes'] if 'themes' in selection_or_themes else selection_or_themes
    return sorted((v['question_id'], v['scope_id'], v['missing_evidence'])
                  for theme in themes for v in theme.get('verification_requests', []))


def compare(market, live_findings, live_selection, abl_findings, abl_selection):
    live_sets, abl_sets = question_option_sets(live_findings), question_option_sets(abl_findings)
    matching = mismatched = 0
    for question in sorted(set(live_sets) | set(abl_sets)):
        if live_sets.get(question) == abl_sets.get(question):
            matching += 1
        else:
            mismatched += 1
    same_statements = semantic_rows(live_findings) == semantic_rows(abl_findings)
    same_verification = verification_rows(live_selection) == verification_rows(abl_selection)
    return {'market': market, 'questions_matching': matching, 'questions_mismatched': mismatched,
            'statements_identical': same_statements, 'verification_identical': same_verification}


class AblationTests(unittest.TestCase):
    def test_no_model_pipeline_vs_live_findings(self):
        data = fixture()
        for smallest in (False, True):
            variant = 'V2 smallest-window' if smallest else 'V1 default-window'
            for market in MARKETS:
                with self.subTest(variant=variant, market=market):
                    case = data['cases'][market]
                    session = ResearchToolSession.from_snapshot(
                        case['frozen'], snapshot_id=case['binding']['snapshot_id'],
                        input_hash=case['binding']['input_hash'])
                    plan = ablation_plan(session, smallest_window=smallest)
                    selection, _ = ablation_selection(session, plan)
                    findings = compile_findings(selection, session, plan)
                    live_findings = case['documents']['analyst']
                    result = compare(market, live_findings, case['documents']['analyst']['selection'],
                                     findings.model_dump(mode='json'), selection)
                    print(f"ablation {variant} {market}: "
                          f"questions {result['questions_matching']}match/{result['questions_mismatched']}differ "
                          f"statements_identical={result['statements_identical']} "
                          f"verification_identical={result['verification_identical']}")
                    # The ablation must COMPILE — that is the point: the rule
                    # output passes every contract. Differences vs live are the
                    # measurement, not a failure.
                    self.assertGreaterEqual(result['questions_matching'], 0)

    def test_decision_freedom_and_correction_contribution(self):
        data = fixture()
        for market in MARKETS:
            case = data['cases'][market]
            session = ResearchToolSession.from_snapshot(
                case['frozen'], snapshot_id=case['binding']['snapshot_id'],
                input_hash=case['binding']['input_hash'])
            live_plan = validated_documents(session, {'planner': case['documents']['planner']})['planner']
            catalog = catalog_for(live_plan, session)
            live_opts = {s['option_id'] for t in case['documents']['analyst']['selection']['themes']
                         for s in t['statements']}
            freedoms = []
            for question, contract in catalog['answer_contracts'].items():
                allowed = len(contract['allowed_option_ids'])
                chosen = sum(1 for oid in contract['allowed_option_ids'] if oid in live_opts)
                freedoms.append((allowed, chosen))
            objections = sum(len(d.get('objections', []))
                             for d in case['documents']['reviewer']['decisions'])
            windows = profile_for(session)['slots']['history']['allowed_metric_ref_sets']
            hist_refs = len([q for q in case['documents']['planner']['questions']
                             if q['slot_id'] == 'history'][0]['required_metric_refs'])
            print(f"value metrics {market}: freedom(allowed/chosen)={freedoms} "
                  f"history_window={hist_refs}facts/choices={len(windows)} objections={objections}")


if __name__ == '__main__':
    unittest.main()
