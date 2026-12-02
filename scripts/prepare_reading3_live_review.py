"""Offline outbound review for the final 2.8 image; never reads model keys."""
import argparse
import asyncio
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import sys
import uuid

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'python'))
from finrun_agent.model import canonical,AgentError
from finrun_agent.research_validation import document_hash
from finrun_agent.research_v28 import ROLES,WORKFLOW_VERSION,PROMPT_VERSION
from finrun_agent.research_v28.__main__ import MockModel
from finrun_agent.research_v28.tools import ResearchToolSession
from finrun_agent.research_v28.validation import compile_plan
from finrun_agent.research_v28.compiler import compile_findings,validate_review
from finrun_agent.research_v28.feedback import ContractError
from finrun_agent.research_v28.prompts import build_node_request,prompt_manifest
from finrun_tools.research import execute_request


from research28_preview import program_review

async def prepare():
    parser=argparse.ArgumentParser();parser.add_argument('--image',required=True);args=parser.parse_args()
    original=ROOT/'docs/evidence/agent-a22-live-payload-review-20261023T064648Z-43a240.json'
    prior=json.loads(original.read_text(encoding='utf-8'))
    uid=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:6]
    folder=ROOT/'artifacts/validation'/('agent-a28-reading3-live-review-'+uid);folder.mkdir()
    record={'proposal_only':True,'workflow_version':WORKFLOW_VERSION,'prompt_version':PROMPT_VERSION,
        'image_id':args.image,'endpoint':'https://api.deepseek.com/chat/completions','model':'deepseek-flash',
        'source_review':original.relative_to(ROOT).as_posix(),'source_review_sha256':hashlib.sha256(original.read_bytes()).hexdigest(),
        'scope_proposed':'agent-a28-reading3-live-20261026','max_runs_proposed':3,'max_send_reservations_proposed':18,
        'per_run_max_sends':6,'per_run_active_seconds':600,'failed_reservations_refunded':False,
        'capacity_profile':{'max_output_tokens':393216,'request_bytes':524288,'response_bytes':2097152,'facts':96,'statements':192,'review_targets':200},
        'external_model_calls':0,'external_source_requests':0,
        'payload_categories':['Existing CN/HK/US frozen company identity and native-currency financial metrics or null',
            'Program-bound Reviewer identity; model selects decisions only; versioned closed schemas, financial formula/fiscal/scope evidence, program-owned atomic facts and allowed scopes',
            'Validated model choices, compiled draft, coverage, per-target review, bounded feedback and sanitized prior Planner/Analyst draft views and exact per-question option/coverage data'],
        'excluded':['Credentials, login tokens, database/checkpoint DSNs','Raw source HTML/PDF/Base64','New financial data sources'],
        'examples_note':'Actual retained frozen inputs; synthetic selections and reviews, not provider outcomes. Five required slots and eligible optional R1/R2/history slots are exercised. Actual later requests depend on validated choices within the same frozen data and schemas.',
        'budget_note':'User authorized live and deployment 2026-10-26; main-agent review gate pending. Fresh independent budget. All prior agent scopes have exhausted their three run slots. No automatic fourth run, refund or reset. 2.8 live dispatch remains blocked pending new approval and binding. All old scopes and their remaining sends are excluded.',
        'prompts':{role:prompt_manifest(role) for role in ROLES},'cases':[]}
    for case in prior['cases']:
        market,sha=case['market'],case['frozen_hash']
        raw=(ROOT/'artifacts/validation/agent-a27-live-20261025T071316Z-b61cf3/frozen-inputs'/(market+'.json')).read_bytes()
        assert hashlib.sha256(raw).hexdigest()==sha
        frozen=json.loads(raw)
        session=ResearchToolSession.from_snapshot(frozen,snapshot_id='preview-'+market+'-new-run',input_hash=sha)
        model=MockModel(record['model']);examples=[];plan=None;findings=None;tools=[]
        def save(role,kind,value):
            raw=canonical(value)+b'\n';path=folder/(market.lower()+'-'+role+'-'+kind+'.json');path.write_bytes(raw)
            examples.append({'role':role,'kind':kind,'path':path.relative_to(ROOT).as_posix(),
                'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw)})
        for role in ROLES:
            kwargs={'model':model.model,'context':session.context,'tool_session':session,
                'plan':plan,'findings':findings,'tool_results':None if role=='planner' else tools}
            payload=build_node_request(role,**kwargs)
            save(role,'normal',payload)
            doc=json.loads((await model.complete(payload))['message']['content'])
            extra={}
            repair=ContractError('RESEARCH_NODE_SCHEMA','/themes' if role=='analyst' else '/decisions')
            if role=='planner':
                invalid=json.loads(json.dumps(doc))
                for q in invalid['questions']:q['required_metric_refs']=[r.split(':',1)[1] for r in q['required_metric_refs']]
                try:compile_plan(invalid,session)
                except ContractError as error:
                    repair=error;extra={'repair_context':{**error.repair_context,'source_model_ref':'0'*64}} if error.repair_context else {}
            if role=='reviewer':
                from research28_preview import invalid_review
                _,repair=invalid_review(doc,session,plan,findings,tools)
                extra={'repair_context':{**repair.repair_context,'source_model_ref':'0'*64}}
            if role=='analyst':
                invalid=json.loads(json.dumps(doc))
                invalid['themes'][0]['statements'][0]['option_id']='unknown_option'
                try:compile_findings(invalid,session,plan)
                except ContractError as error:
                    repair=error;extra={'repair_context':{**error.repair_context,'source_model_ref':'0'*64}} if error.repair_context else {}
            save(role,'invalid-output-repair',build_node_request(role,**kwargs,repair_error=repair,repair_feedback=repair.feedback,**extra))
            if role=='planner':
                plan=compile_plan(doc,session)
                tools=[execute_request(r['tool_name'],r) for r in session.prepare_requests(plan)]
            elif role=='analyst':findings=compile_findings(doc,session,plan)
            else:review=program_review(doc,session,plan,findings,tools,payload).model_dump(mode='json')
        from research28_preview import revision_example
        revision_result=await revision_example(session,plan,findings,tools,model)
        if revision_result:
            reduced,revision=revision_result
            save('analyst','review-revision',build_node_request('analyst',model=model.model,context=session.context,tool_session=session,plan=plan,findings=reduced,review=revision,tool_results=tools,repair_error=AgentError('RESEARCH_REVIEW_REVISION')))
        record['cases'].append({'market':market,'company':frozen['company'],'frozen_hash':sha,
            'selected_metric_count':len(findings.facts),'statement_count':len(findings.statements),
            'tool_batches':len(tools),'revision_example_available':bool(revision_result),'revision_note':'legal omitted-option repair' if revision_result else 'no legal removal found within required coverage; no fabricated repair','examples':examples})
    path=ROOT/'docs/evidence'/('agent-a28-reading3-live-payload-review-'+uid+'.json')
    path.write_text(json.dumps(record,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'review':path.relative_to(ROOT).as_posix(),'samples':sum(len(c['examples']) for c in record['cases']),
        'external_model_calls':0}))


if __name__=='__main__':asyncio.run(prepare())
