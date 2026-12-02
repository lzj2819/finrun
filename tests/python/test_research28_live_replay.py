"""Replay the frozen 2026-10-26 three-market 2.8 live artifacts.

Era semantics: the fixture records the prompt version its live bytes were
produced under. While the current PROMPT_VERSION matches that era, the test
pins everything to the live bytes — compiled documents, pinned hashes and the
rebuilt planner/analyst request gate hashes. Across a deliberate version
change (e.g. 2.9's instant-interval formula text), era-locked pinning
downgrades: planner-side replay (which carries no semantics), tool-result
reproduction and a full report rebuild from the embedded model selections
still run, so the report contract keeps coverage in every era.

Raw wire replies are not archived; this is a replay of existing live
evidence, not new model-quality evidence.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'python'))

from finrun_tools.history_metrics import digest
from finrun_tools.research import execute_request
from finrun_agent.research_v28 import PROMPT_VERSION
from finrun_agent.research_v28.tools import ResearchToolSession
from finrun_agent.research_v28.effects import validated_documents
from finrun_agent.research_v28.prompts import build_node_request
from finrun_agent.research_v28.catalog import catalog_for
from finrun_agent.research_v28.compiler import compile_findings
from finrun_agent.research_v28.reviewer import review_contract_for, review_request_hash

ROOT = Path(__file__).resolve().parents[2]
MODEL = 'deepseek-flash'


def fixture():
    return json.loads((ROOT / 'contracts/fixtures/research-2.8-live-regressions.json').read_text(encoding='utf-8'))


def era_matches():
    return fixture()['prompt_version'] == PROMPT_VERSION


class LiveReplayTests(unittest.TestCase):
    def test_schema_and_note_declare_replay_semantics(self):
        data = fixture()
        self.assertEqual(data['schema_version'], 'research-2.8-live-regressions.1')
        self.assertIn('not new model-quality evidence', data['note'])
        self.assertEqual(sorted(data['cases']), ['CN', 'HK', 'US'])
        self.assertRegex(data['prompt_version'], r'^research-nodes\.')

    def test_three_market_compilation_and_request_hashes_replay(self):
        for market, case in fixture()['cases'].items():
            with self.subTest(market=market):
                session = ResearchToolSession.from_snapshot(
                    case['frozen'], snapshot_id=case['binding']['snapshot_id'], input_hash=case['binding']['input_hash'])
                snapshot_hash = case['binding']['input_hash']
                documents = case['documents']

                # Era-free: the compiled planner document revalidates (its
                # compilation re-runs on the embedded selection) and the
                # frozen tool intents reproduce their tool results.
                plan = validated_documents(session, {'planner': documents['planner']})['planner']
                self.assertEqual(plan.model_dump(mode='json'), documents['planner'])
                requests = session.prepare_requests(documents['planner'])
                tool_results = [execute_request(request['tool_name'], request) for request in requests]
                session.validate_results(documents['planner'], tool_results)

                if not era_matches():
                    continue

                # Era-locked byte pinning against the live artifacts. Every
                # node request embeds the prompt contract (version + hashes),
                # so a version bump moves all gate hashes by design.
                checked = validated_documents(session, {'planner': documents['planner'], 'analyst': documents['analyst'],
                                                        'reviewer': documents['reviewer']})
                self.assertEqual(checked['analyst'].model_dump(mode='json'), documents['analyst'])
                self.assertEqual(checked['reviewer'].model_dump(mode='json'), documents['reviewer'])
                catalog = catalog_for(checked['planner'], session)
                self.assertEqual(catalog['catalog_hash'], documents['analyst']['catalog_hash'])
                self.assertEqual(catalog['plan_hash'], documents['analyst']['plan_hash'])
                contract = review_contract_for(checked['analyst'], catalog)
                self.assertEqual(contract['findings_hash'], documents['reviewer']['findings_hash'])
                self.assertEqual(contract['catalog_hash'], documents['reviewer']['review_contract_hash'])
                planner_send = case['model_sends']['planner'][-1]
                planner_request = build_node_request('planner', model=MODEL, context=session.context, tool_session=session)
                planner_hash = digest({'snapshot_hash': snapshot_hash, 'request': planner_request})
                if len(case['model_sends']['planner']) == 1:
                    self.assertEqual(planner_hash, planner_send['input_hash'])
                else:
                    # A repaired second attempt embeds unarchived feedback.
                    self.assertNotEqual(planner_hash, planner_send['input_hash'])
                analyst_request = build_node_request('analyst', model=MODEL, context=session.context,
                    tool_session=session, plan=documents['planner'], tool_results=tool_results)
                self.assertEqual(digest({'snapshot_hash': snapshot_hash, 'request': analyst_request}),
                                 case['model_sends']['analyst'][-1]['input_hash'])

    def test_full_report_builds_and_records_metrics_engine_version(self):
        case = fixture()['cases']['US']
        session = ResearchToolSession.from_snapshot(
            case['frozen'], snapshot_id=case['binding']['snapshot_id'], input_hash=case['binding']['input_hash'])
        documents = case['documents']
        requests = session.prepare_requests(documents['planner'])
        tool_results = [execute_request(request['tool_name'], request) for request in requests]
        source = documents['reviewer']['source']

        if era_matches():
            analyst_document, reviewer_document = documents['analyst'], documents['reviewer']
            source = documents['reviewer']['source']
        else:
            # Recompile the model's own choices under the current era: the
            # selections are identical, only their pinned catalog hash is
            # rebound to the current (formula-text changed) catalog. Choice
            # ids are binding-derived and stable across eras.
            plan = validated_documents(session, {'planner': documents['planner']})['planner']
            rebinding = catalog_for(plan, session)['catalog_hash']
            selection = {**documents['analyst']['selection'], 'catalog_hash': rebinding}
            findings = compile_findings(selection, session, plan)
            analyst_document = findings.model_dump(mode='json')
            reviewer_request = build_node_request('reviewer', model=MODEL, context=session.context,
                tool_session=session, plan=documents['planner'], findings=analyst_document, tool_results=tool_results)
            frozen_source = documents['reviewer']['source']
            node_refs = {key: frozen_source['node_refs'][key] for key in ('planner', 'analyst')}
            from finrun_agent.research_v28.reviewer import (FAIRNESS_SOURCE_VERSION, compile_model_review,
                                                            fairness_contract_for)
            fairness = fairness_contract_for(findings, catalog_for(plan, session))
            # The era grammar differs (fairness verdicts since 3.0), but the
            # legacy decisions translate mechanically: a question target is
            # add_option exactly when its legacy decision repaired by adding
            # an option; everything else is accept.
            legacy_adds = {d['target_id']: o['option_id'] for d in documents['reviewer']['decisions']
                           if d['decision'] == 'repair' for o in d.get('objections', [])
                           if o.get('action') == 'add_option' and o.get('option_id')}
            verdicts = [{'question_id': qid, 'verdict': 'add_option' if qid in legacy_adds else 'accept',
                         'add_option_id': legacy_adds.get(qid)} for qid in fairness['question_order']]
            context = {'schema_version': FAIRNESS_SOURCE_VERSION,
                'binding': session.context.binding.model_dump(mode='json'),
                'model_step': case['reviewer_model_step'], 'request': reviewer_request,
                'node_refs': node_refs, 'tool_refs': {}}
            dispatch = {'context': context, 'context_ref': digest(context),
                'model_step': case['reviewer_model_step'], 'model_ref': frozen_source['model_ref'],
                'operation_id': 'o_replay', 'attempt_id': 'a_replay',
                'input_hash': review_request_hash(session.context.binding, reviewer_request, node_refs, {})}
            review = compile_model_review({'schema_version': 'research-review-fairness.1', 'verdicts': verdicts},
                                          session, plan, findings, dispatch)
            reviewer_document = review.model_dump(mode='json')
            source = reviewer_document['source']

        from finrun_agent.research_v28.reporting import candidate
        meta = {'workflow_version': 'finrun-research-agent.2.8', 'prompt_version': PROMPT_VERSION,
                'run_id': case['binding']['snapshot_id'], 'model_calls': 3, 'model_mode': 'live',
                'node_refs': {k: source['node_refs'][k] for k in ('planner', 'analyst')},
                'tool_refs': source['tool_refs'], 'model_refs': [source['model_ref']]}
        built = candidate(session, {'documents': {'planner': documents['planner'], 'analyst': analyst_document,
                                                  'reviewer': reviewer_document},
                                   'tool_results': tool_results, 'metadata': meta})
        report = built['report']
        # The metrics engine version must be visible in the report header, not
        # only inside per-fact formula ids.
        from finrun_tools.history_metrics import VERSION
        self.assertEqual(report['versions']['metrics'], VERSION)
        self.assertEqual(report['versions']['prompt'], PROMPT_VERSION)
        self.assertTrue(built['markdown'])


if __name__ == '__main__':
    unittest.main()
