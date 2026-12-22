"""Offline mock-only report build over existing frozen inputs; never dispatches."""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'python'), str(ROOT / 'scripts')]
from finrun_agent.research_v28 import WORKFLOW_VERSION, PROMPT_VERSION
from finrun_agent.research_v28.__main__ import MockModel
from finrun_agent.research_v28.tools import ResearchToolSession
from finrun_agent.research_v28.prompts import build_node_request
from finrun_agent.research_v28.validation import compile_plan
from finrun_agent.research_v28.compiler import compile_findings
from finrun_agent.research_v28.reporting import candidate
from finrun_agent.research_v28.markdown import bundle
from finrun_tools.history_metrics import digest
from finrun_tools.research import execute_request
from research28_preview import program_interpretation, program_review, preview_metadata

FROZEN = Path(os.environ.get('FINRUN_B28_FROZEN_DIR', str(ROOT / 'artifacts/validation/agent-a27-live-20261025T071316Z-b61cf3/frozen-inputs')))


def frozen_input(market):
    """The checked-in replay already contains the three identical input snapshots."""
    if market not in ('CN', 'HK', 'US'):
        raise ValueError('unsupported market')
    if 'FINRUN_B28_FROZEN_DIR' in os.environ or FROZEN.parent.exists() or os.getenv('FINRUN_REQUIRE_ARCHIVES') == '1':
        return json.loads((FROZEN / (market + '.json')).read_text(encoding='utf-8-sig'))
    public = ROOT / 'contracts/fixtures/research-2.8-live-regressions.json'
    return json.loads(public.read_bytes())['cases'][market]['frozen']


# research-reading.1.0 here is a LEGACY-FORMAT-ONLY sample: production generates
# 3.0 exclusively (附I #2); 1.0/2.0 trees are read-only compatibility layers.
async def build(market='CN', *, optional=True, data=None, reading_version='research-reading.1.0'):
    if data is None:
        data = frozen_input(market)
    session = ResearchToolSession.from_snapshot(data, snapshot_id='h-b28-controlled-' + market, input_hash=digest(data))
    model, requests = MockModel('controlled', broad=optional), {}
    async def choose(role, **kwargs):
        request = build_node_request(role, model=model.model, context=session.context, tool_session=session, **kwargs)
        requests[role] = request
        return json.loads((await model.complete(request))['message']['content'])
    plan = compile_plan(await choose('planner'), session)
    tools = [execute_request(request['tool_name'], request) for request in session.prepare_requests(plan)]
    selected = await choose('analyst', plan=plan, tool_results=tools)
    findings = compile_findings(selected, session, plan)
    review = program_review(await choose('reviewer', plan=plan, findings=findings, tool_results=tools), session, plan, findings, tools)
    interpretation = program_interpretation(await choose('interpreter', plan=plan, findings=findings), session, plan, findings, requests['interpreter'])
    review_source = review.model_dump(mode='json')['source']
    meta = {'run_id': session.context.binding.snapshot_id, 'workflow_version': WORKFLOW_VERSION,
            'prompt_version': PROMPT_VERSION, 'model_mode': 'mock', 'model': 'controlled',
            'model_calls': 4, 'generated_at': '2026-10-25T00:00:00Z',
            'node_refs': interpretation['source']['node_refs'], 'tool_refs': review_source['tool_refs'],
            'model_refs': [review_source['model_ref'], interpretation['source']['model_ref']]}
    documents = {'planner': plan.model_dump(mode='json'), 'analyst': findings.model_dump(mode='json'),
                 'reviewer': review.model_dump(mode='json'), 'interpreter': interpretation}
    result = candidate(session, {'documents': documents, 'tool_results': tools, 'metadata': meta}, reading_version=reading_version)
    return session, plan, selected, findings, tools, review, result, requests


async def main():
    if len(sys.argv) != 2:
        raise SystemExit('Usage: build_research28_fixtures.py NEW_OUTPUT_DIRECTORY')
    target = Path(sys.argv[1]).resolve()
    target.mkdir(parents=True, exist_ok=False)
    manifest = {'synthetic_model': True, 'live_model_calls': 0, 'new_source_requests': 0, 'reports': []}
    for market in ('CN', 'HK', 'US'):
        session, plan, selected, findings, tools, review, result, requests = await build(market)
        report = result['report']
        (target / (market + '-report.json')).write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        (target / (market + '-report.md')).write_text(result['markdown'], encoding='utf-8')
        (target / (market + '-reading.zip')).write_bytes(bundle(report))
        (target / (market + '-requests.json')).write_text(json.dumps(requests, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        for chart in report['reading']['charts']:
            dest = target / chart['asset_name']
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(chart['svg'], encoding='utf-8')
        manifest['reports'].append({'market': market, 'facts': len(findings.facts), 'statements': len(findings.statements),
            'charts': len(report['reading']['charts']), 'coverage_map_members': len(report['reading']['coverage_map']),
            'request_bytes': {role: len(__import__('finrun_agent.model', fromlist=['canonical']).canonical(request)) for role, request in requests.items()},
            'source_hash': session.context.binding.input_hash, 'review_source': 'explicit synthetic preview; not Go or supplier provenance'})
    manifest['file_sha256'] = {p.relative_to(target).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in target.rglob('*') if p.is_file()}
    (target / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'output': str(target), 'reports': manifest['reports']}, ensure_ascii=False))


if __name__ == '__main__':
    asyncio.run(main())
