"""selection_bias injection probe (附H #6): the defect class is expressible.

The compiler blocks most semantic errors (unknown options, coverage gaps,
predicate misuse). This probe constructs the one defect class that compiles
cleanly: dropping a selectable pair whose facts stay covered by the remaining
pairs. Coverage stays complete (missing_fact_ids empty) while the dropped
option remains in the question's allowed_addition_option_ids — so a reviewer
doing its job must flag selection_bias and add the option back. Accepting the
dropped-pair findings is a genuine false negative.

This is the offline half: it proves the probe is live-ready. The live half
ran twice on 2026-11-08 (scripts/agent_selection_bias_live.py): the legacy
grammar false-passed 3/3 (ADR-0030, the direction-1 gate evidence), and the
era-3.0 fairness grammar caught it 3/3 with exact add_option verdicts
(ADR-0031) — the same model, the same defect, only the contract changed.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'python'))

from finrun_agent.research_v28.tools import ResearchToolSession
from finrun_agent.research_v28.effects import validated_documents
from finrun_agent.research_v28.compiler import compile_findings
from finrun_agent.research_v28.catalog import catalog_for
from finrun_agent.research_v28.reviewer import review_contract_for, model_review_contract

ROOT = Path(__file__).resolve().parents[2]
MODEL = 'deepseek-flash'


def load_case(market):
    data = json.loads((ROOT / 'contracts/fixtures/research-2.8-live-regressions.json').read_text(encoding='utf-8'))
    return data['cases'][market]


def injectable_selection(market):
    """Return (session, plan, modified selection, dropped option, question id)
    for the first droppable pair whose coverage stays complete."""
    case = load_case(market)
    session = ResearchToolSession.from_snapshot(
        case['frozen'], snapshot_id=case['binding']['snapshot_id'], input_hash=case['binding']['input_hash'])
    documents = case['documents']
    plan = validated_documents(session, {'planner': documents['planner']})['planner']
    rebinding = catalog_for(plan, session)['catalog_hash']
    base = documents['analyst']['selection']
    for theme_idx, theme in enumerate(base['themes']):
        if len(theme['statements']) < 3:
            continue
        for drop_idx in range(len(theme['statements'])):
            selection = json.loads(json.dumps(base))
            dropped = selection['themes'][theme_idx]['statements'].pop(drop_idx)
            selection['catalog_hash'] = rebinding
            try:
                findings = compile_findings(selection, session, plan)
            except Exception:
                continue
            contract = review_contract_for(findings, catalog_for(plan, session))
            remaining = {s['statement_id'] for s in selection['themes'][theme_idx]['statements']}
            for tid, target in contract['targets'].items():
                if target['target_kind'] != 'question':
                    continue
                if not (remaining & set(target.get('statement_ids', []))):
                    continue
                if (not target['coverage_proof']['missing_fact_ids']
                        and dropped['option_id'] in target['allowed_addition_option_ids']):
                    return session, plan, selection, dropped, tid, contract
            break
    raise AssertionError(f'{market}: no injectable selection found')


class SelectionBiasProbeTests(unittest.TestCase):
    def test_defect_compiles_and_contract_keeps_the_dropped_option(self):
        for market in ('CN', 'HK', 'US'):
            with self.subTest(market=market):
                session, plan, selection, dropped, question_id, contract = injectable_selection(market)
                # The defect passes the compiler: coverage stays complete, so
                # nothing structural rejects the biased selection.
                # The review contract keeps the dropped pair available for the
                # question target: a correct reviewer flags selection_bias and
                # re-adds it; accepting is a false negative.
                target = contract['targets'][question_id]
                self.assertEqual(target['coverage_proof']['missing_fact_ids'], [])
                self.assertIn(dropped['option_id'], target['allowed_addition_option_ids'])
                self.assertIn(dropped['option_id'], contract['addition_options'])
                print(f'selection_bias probe {market}: question={question_id} '
                      f'dropped_option={dropped["option_id"]} (live: legacy 3/3 false_pass, fairness 3/3 fixed — ADR-0030/0031)')


if __name__ == '__main__':
    unittest.main()
