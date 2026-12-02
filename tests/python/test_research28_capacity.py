"""Request-budget capacity at the declared statement ceiling.

Era 3.0 (ADR-0031) changed what grows: the reviewer request is the fairness
view (per question: selected + addable legal options), so it scales with the
catalog, not with the statement count — the legacy request embedded the
compiled findings through model_findings and grew linearly with statements
(2.8-era live audit recorded 129,856 bytes for 27 statements). This test now
asserts the new property at the same synthetic MAX_STATEMENTS ceiling: the
fairness request is statement-independent and far under budget.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'python'))

from finrun_tools.research import execute_request
from finrun_agent.model import canonical
from finrun_agent.research_v28.capacity import MAX_STATEMENTS, REQUEST_BYTES
from finrun_agent.research_v28.contracts import CompiledFindings
from finrun_agent.research_v28.prompts import build_node_request
from finrun_agent.research_v28.tools import ResearchToolSession

ROOT = Path(__file__).resolve().parents[2]
MODEL = 'deepseek-flash'


def us_live_case():
    data = json.loads((ROOT / 'contracts/fixtures/research-2.8-live-regressions.json').read_text(encoding='utf-8'))
    return data['cases']['US']


class CapacityTests(unittest.TestCase):
    def test_reviewer_request_is_statement_independent_and_under_budget(self):
        case = us_live_case()
        session = ResearchToolSession.from_snapshot(
            case['frozen'], snapshot_id=case['binding']['snapshot_id'], input_hash=case['binding']['input_hash'])
        documents = case['documents']
        requests = session.prepare_requests(documents['planner'])
        tool_results = [execute_request(request['tool_name'], request) for request in requests]

        # Rebind the frozen selection to the current catalog when the prompt
        # era moved (formula text changes the catalog hash, not the choices).
        from finrun_agent.research_v28.catalog import catalog_for
        from finrun_agent.research_v28.compiler import compile_findings
        from finrun_agent.research_v28.effects import validated_documents as validated
        plan = validated(session, {'planner': documents['planner']})['planner']
        selection = {**documents['analyst']['selection'], 'catalog_hash': catalog_for(plan, session)['catalog_hash']}
        findings = compile_findings(selection, session, plan)
        analyst_document = findings.model_dump(mode='json')

        baseline_request = build_node_request('reviewer', model=MODEL, context=session.context, tool_session=session,
            plan=documents['planner'], findings=analyst_document, tool_results=tool_results)
        baseline_bytes = len(canonical(baseline_request))
        self.assertLess(baseline_bytes, REQUEST_BYTES)

        # Synthetic ceiling: clone statements up to MAX_STATEMENTS with fresh
        # ids. The fairness view lists each distinct option once per question,
        # so cloning statements must not change it at all (the synthetic
        # findings deliberately do not recompile — only the view is measured,
        # mirroring the legacy projection arithmetic).
        base = findings.model_dump(mode='json')
        statements = list(base['statements'])
        for index in range(MAX_STATEMENTS - len(statements)):
            row = dict(base['statements'][index % len(base['statements'])])
            row['statement_id'] = 's_capacity_%03d' % index
            row['reason'] = 'capacity ceiling clone %d' % index
            statements.append(row)
        synthetic = CompiledFindings.model_validate({**base, 'statements': statements,
                                                     'themes': [{**theme, 'statement_ids': [row['statement_id'] for row in statements]}
                                                                for theme in base['themes']]})
        from finrun_agent.research_v28.reviewer import fairness_contract_for
        catalog = catalog_for(plan, session)
        contract_bytes = len(canonical(fairness_contract_for(findings, catalog)))
        ceiling_bytes = len(canonical(fairness_contract_for(synthetic, catalog)))
        self.assertEqual(ceiling_bytes, contract_bytes,
                         'fairness view must not depend on the statement count')
        # Report for the measurement record: legacy era measured 124,132-128,636.
        print('capacity: fairness_request=%d bytes (view %d, statement-independent at %d), limit=%d used=%.1f%%'
              % (baseline_bytes, contract_bytes, MAX_STATEMENTS, REQUEST_BYTES, 100.0 * baseline_bytes / REQUEST_BYTES))


if __name__ == '__main__':
    unittest.main()
