"""Measure reachable 2.8 profiles and bounded feedback; no supplier calls."""
import asyncio
import copy
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import uuid

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'python'),str(ROOT/'scripts')]
from build_research28_fixtures import build
from finrun_agent.model import canonical
from finrun_agent.research_v28 import WORKFLOW_VERSION,PROMPT_VERSION
from finrun_agent.research_v28.catalog import catalog_for
from finrun_agent.research_v28.compiler import compile_findings
from finrun_agent.research_v28.contracts import ThemeID
from finrun_agent.research_v28.feedback import ContractError
from finrun_agent.research_v28.prompts import build_node_request
from finrun_agent.research_v28.reporting import candidate
from finrun_agent.research_v28.__main__ import MockModel
from finrun_agent.research_v28.markdown import bundle
from finrun_agent.research_v28.validation import compile_plan
from finrun_agent.research_v28.profile import controlled_plan
from finrun_agent.research_v28.capacity import REQUEST_BYTES,RESPONSE_BYTES,EFFECT_INPUT_BYTES,EFFECT_OUTPUT_BYTES
from finrun_tools.research import execute_request
from research28_preview import program_review,preview_metadata
from typing import get_args


async def main():
    folder=ROOT/'artifacts/validation'/('reading3-capacity-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:6])
    folder.mkdir()
    record={'result':'running','external_model_calls':0,'new_source_requests':0,'cases':[],
            'declared_limits':{'facts':96,'statements':192,'review_targets':200,'themes':8},
            'reachable_profile_note':'The approved five required and three finite optional slots admit at most 28 distinct facts and 33 options; this does not claim a valid 96-fact/192-statement profile exists.'}
    for market in ('CN','HK','US'):
        session,plan,selection,findings,tools,review,result,requests=await build(market,reading_version="research-reading.3.0")
        row={'market':market,'kind':'normal','facts':len(findings.facts),'statements':len(findings.statements),
             'review_targets':len(review.decisions),'requests':{k:len(canonical(v)) for k,v in requests.items()},
             'report_bytes':len(canonical(result['report'])),'markdown_bytes':len(result['markdown'].encode()),'zip_bytes':len(bundle(result['report']))}
        assert max(row['requests'].values())<REQUEST_BYTES and max(row['report_bytes'],row['markdown_bytes'],row['zip_bytes'])<=4<<20
        record['cases'].append(row)
        # Long model-authored identifiers; actual financial references stay unchanged.
        value=controlled_plan(session)
        for i,q in enumerate(value['questions']):q['question_id']='q'+str(i)+'x'*78
        value['tool_choices']=[{'intent_id':'i'+'x'*79,'tool':'financial_context','question_ids':[q['question_id'] for q in value['questions']]}]
        plan=compile_plan(value,session);tools=[execute_request(v['tool_name'],v) for v in session.prepare_requests(plan)]
        model=MockModel('controlled')
        request=build_node_request('analyst',model=model.model,context=session.context,tool_session=session,plan=plan,tool_results=tools)
        selected=json.loads((await model.complete(request))['message']['content']);catalog=catalog_for(plan,session)
        availability=next(q for q in plan.questions if q.slot_id=='availability')
        available_rows=[s for s in selected['themes'][0]['statements'] if catalog['options'][s['option_id']]['question_id']==availability.question_id]
        remaining=[s for s in selected['themes'][0]['statements'] if s not in available_rows]
        themes=[]
        scopes=catalog['answer_contracts'][availability.question_id]['allowed_scope_ids']
        for index,theme in enumerate(get_args(ThemeID)):
            statements=[available_rows[index]]+(remaining if index==0 else [])
            for j,s in enumerate(statements):s['statement_id']='s'+str(index)+str(j).zfill(2)+'x'*76
            verification=[{'question_id':availability.question_id,'scope_id':sid,
                           'missing_evidence':catalog['scopes'][sid]['allowed_missing_evidence'][0]} for sid in scopes]
            themes.append({'theme_id':theme,'statements':statements,'verification_requests':verification})
        selected['themes']=themes
        findings=compile_findings(selected,session,plan)
        bad=copy.deepcopy(selected);bad['themes'][0]['statements'].append(copy.deepcopy(bad['themes'][0]['statements'][0]))
        try:compile_findings(bad,session,plan)
        except ContractError as error:diagnostic=error
        else:raise AssertionError('Duplicate not rejected')
        repair=build_node_request('analyst',model=model.model,context=session.context,tool_session=session,plan=plan,tool_results=tools,
                                 repair_error=diagnostic,repair_feedback=diagnostic.feedback,repair_context=diagnostic.repair_context)
        reviewer_request=build_node_request('reviewer',model=model.model,context=session.context,tool_session=session,plan=plan,findings=findings,tool_results=tools)
        raw=json.loads((await model.complete(reviewer_request))['message']['content']);review=program_review(raw,session,plan,findings,tools)
        metadata={'run_id':session.context.binding.snapshot_id,'workflow_version':WORKFLOW_VERSION,'prompt_version':PROMPT_VERSION,
                  'model_mode':'mock','model_calls':3,**preview_metadata(review.model_dump(mode='json'))}
        data={'documents':{'planner':plan.model_dump(mode='json'),'analyst':findings.model_dump(mode='json'),'reviewer':review.model_dump(mode='json')},'tool_results':tools,'metadata':metadata}
        result=candidate(session,data)
        row={'market':market,'kind':'long-id-eight-themes-64-verification','facts':len(findings.facts),'statements':len(findings.statements),
             'review_targets':len(review.decisions),'verification_requests':sum(len(t['verification_requests']) for t in findings.themes),
             'requests':{'analyst':len(canonical(request)),'analyst_repair':len(canonical(repair)),'reviewer':len(canonical(reviewer_request))},
             'safe_draft_bytes':len(canonical(diagnostic.repair_context)),'feedback_bytes':len(canonical(diagnostic.feedback)),
             'effect_input_bytes':len(canonical(data)),'effect_output_bytes':len(canonical(result)),
             'zip_bytes':len(bundle(result['report']))}
        assert row['verification_requests']==64 and row['safe_draft_bytes']<=24*1024 and row['feedback_bytes']<=16*1024
        assert max(row['requests'].values())<=REQUEST_BYTES and row['effect_input_bytes']<=EFFECT_INPUT_BYTES and row['effect_output_bytes']<=EFFECT_OUTPUT_BYTES and row['zip_bytes']<=4<<20
        record['cases'].append(row)
        (folder/(market+'-reviewer-request.json')).write_text(json.dumps(reviewer_request,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    record['result']='pass'
    (folder/'result.json').write_text(json.dumps(record,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'result':record['result'],'evidence':str(folder/'result.json'),'cases':record['cases']},ensure_ascii=False))


if __name__=='__main__':asyncio.run(main())
