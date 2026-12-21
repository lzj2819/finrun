"""Isolated A1 fixed-image tests and Go -> real Worker/tools/PG mock acceptance.

The default modes are synthetic and never read model credentials. The optional
cashflow pilot uses verified local public input and can dispatch a single live
investigation after Mock succeeds. Only owned resources are removed.
"""
from __future__ import annotations
import argparse, datetime as dt, hashlib, json, os, secrets, subprocess, sys, time, uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

PROTOCOL15_MODEL_PREFLIGHT = """
import asyncio
import json
import sys
from finrun_agent.investigation_v1.__main__ import build_live_model
from finrun_agent.model_gateway import GatewayModel


async def main():
    image, name = sys.argv[1:]
    model = build_live_model('controlled-protocol15-preflight', name)
    try:
        assert isinstance(model, GatewayModel)
        assert model.model == name
        assert model._request_bytes == 524288 and model._response_bytes == 2097152
        print(json.dumps({'image': image, 'model': name, 'gateway': True,
                          'request_bytes': model._request_bytes, 'response_bytes': model._response_bytes}))
    finally:
        await model.close()


asyncio.run(main())
"""

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--image',required=True);parser.add_argument('--workflow',choices=['2.0','2.1','2.2','2.3','2.4','2.5','2.6','2.7','2.8','investigation'],default='2.0')
    parser.add_argument('--focus',choices=['all','reading','live-gate','cashflow-pilot'],default='all',help='reading reruns only 2.8 reading tests plus the complete Go/Worker/PG flow; does not claim baseline tests ran')
    parser.add_argument('--history-envelope',type=Path)
    filings=parser.add_mutually_exclusive_group()
    filings.add_argument('--pdf',type=Path);filings.add_argument('--sec-html',type=Path)
    parser.add_argument('--official-url');parser.add_argument('--filing-sha256')
    parser.add_argument('--filing-period');parser.add_argument('--page-start',type=int);parser.add_argument('--page-end',type=int)
    parser.add_argument('--net-profit-native');parser.add_argument('--cashflow-native');parser.add_argument('--currency')
    parser.add_argument('--expected-change-page',type=int)
    parser.add_argument('--expected-change-text',help='literal text in the verified native PDF evidence for cashflow_change')
    parser.add_argument('--expect-partial',action='store_true',help='expect support for cashflow change and unresolved profit divergence')
    parser.add_argument('--auto-prepare-cn',action='store_true',help='exercise official CN preparation through the trusted queue and the supplied pinned local PDF')
    parser.add_argument('--live-once-ledger',type=Path,help='exclusive durable live-dispatch marker in the existing pilot scope directory')
    args=parser.parse_args()
    pilot=args.focus=='cashflow-pilot'
    expected_change=args.expected_change_page is not None or args.expected_change_text is not None
    if args.focus in ('reading','live-gate') and args.workflow!='2.8':parser.error('reading focus requires workflow 2.8')
    if pilot:
        if args.workflow!='investigation' or not all((args.history_envelope,args.pdf or args.sec_html,args.official_url,
                args.filing_sha256,args.filing_period,args.net_profit_native,args.cashflow_native,args.currency)):
            parser.error('cashflow pilot requires investigation workflow and verified financial/filing inputs')
        if args.pdf and not (args.page_start and args.page_end and 1 <= args.page_start <= args.page_end):
            parser.error('cashflow pilot PDF requires an explicit valid page range')
        if args.auto_prepare_cn and not args.pdf:
            parser.error('official CN queue acceptance requires a pinned local PDF')
        if expected_change and not (args.pdf and args.expected_change_page and args.expected_change_text and
                args.page_start <= args.expected_change_page <= args.page_end):
            parser.error('expected change evidence requires a PDF page in scope and literal text')
        if (args.expect_partial or args.live_once_ledger) and not expected_change:
            parser.error('partial or live readiness requires the verified expected change page and text')
        if args.live_once_ledger and (args.live_once_ledger.exists() or not args.live_once_ledger.parent.is_dir()):
            parser.error('provide an unused live dispatch marker inside the existing pilot scope directory')
    elif args.live_once_ledger or expected_change or args.expect_partial or args.auto_prepare_cn:
        parser.error('cashflow readiness and live dispatch require a cashflow pilot')
    uid=dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:6]
    folder=ROOT/'artifacts/validation'/('agent-a1-acceptance-'+uid);folder.mkdir()
    record={'stage':'A1-fixed-image-acceptance','synthetic':not pilot,'result':'fail','external_model_calls':0,'external_source_requests':0,'checks':[],'cleanup':[]}
    record['runner_sha256']=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    record['workflow']=args.workflow
    record['focus']=args.focus
    docker=['docker','--host','npipe:////./pipe/dockerDesktopLinuxEngine'];owned=[];network='finrun-a1-'+uid
    env={k:v for k,v in os.environ.items() if not k.startswith(('DEEPSEEK_','FINRUN_'))}
    redactions=[]
    def persist(name='progress.json'):
        # No private environment or credentials are in record. Persist before and
        # after every labelled check so cleanup cannot erase completed evidence.
        (folder/name).write_text(json.dumps(record,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    persist()
    def call(argv,*,data=None,label=None,timeout=30,check=True,private=False):
        try:
            result=subprocess.run(argv,input=data,capture_output=True,env=env,cwd=ROOT,timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            if label:
                for stream,raw in [('stdout',exc.stdout or b''),('stderr',exc.stderr or b'')]:
                    for secret in redactions+[env.get('POSTGRES_PASSWORD','')]:
                        if secret:raw=raw.replace(secret.encode(),b'[REDACTED]')
                    (folder/(label+'-'+stream+'.log')).write_bytes(raw)
                record['checks'].append({'name':label,'exit_code':'timeout','timeout_seconds':timeout});persist()
            raise RuntimeError((label or 'owned resource command')+' exceeded its bound; partial logs retained') from None
        if label:
            for stream,raw in [('stdout',result.stdout),('stderr',result.stderr)]:
                for secret in redactions+[env.get('POSTGRES_PASSWORD','')]:
                    if secret:raw=raw.replace(secret.encode(),b'[REDACTED]')
                (folder/(label+'-'+stream+'.log')).write_bytes(raw)
            record['checks'].append({'name':label,'exit_code':result.returncode});persist()
        if check and result.returncode:
            message=result.stderr.decode('utf-8','replace')[:1600]
            for secret in redactions+[env.get('POSTGRES_PASSWORD','')]:
                if secret:message=message.replace(secret,'[REDACTED]')
            record['command_failure']={'action':label or argv[3] if len(argv)>3 else 'command','exit_code':result.returncode,'stderr':message}
            raise RuntimeError((label or 'owned resource command')+' failed')
        return result
    def d(*argv,**kw):return call([*docker,*argv],**kw)
    try:
        info=json.loads(d('image','inspect',args.image).stdout)[0]
        assert info['Id']==args.image and info['Os']=='linux' and info['Architecture']=='amd64'
        record['image_id']=args.image
        build=next(json.loads(p.read_text(encoding='utf-8')) for p in sorted((ROOT/'artifacts/validation').glob('history-agent-image-*.json'),reverse=True) if json.loads(p.read_text(encoding='utf-8')).get('image_id')==args.image)
        assert all(hashlib.sha256((ROOT/p).read_bytes()).hexdigest()==h for p,h in build['source_sha256'].items())
        record['image_source_sha256']=build['source_sha256'];record['lock_sha256']=build['lock_sha256']
        d('network','create','--label','io.finrun.a1='+uid,network);record['network_created']=True
        pg='finrun-a1-pg-'+uid;owned.append(pg)
        env.update(POSTGRES_PASSWORD=secrets.token_urlsafe(32),POSTGRES_USER='finrun',POSTGRES_DB='finrun')
        pgimage=json.loads(d('image','inspect','postgres:16-alpine').stdout)[0]['Id'];record['postgres_image_id']=pgimage
        d('run','-d','--pull=never','--name',pg,'--label','io.finrun.a1='+uid,'--network',network,'--network-alias','postgres',
          '--publish','127.0.0.1::5432','--env','POSTGRES_PASSWORD','--env','POSTGRES_USER','--env','POSTGRES_DB',
          '--tmpfs','/var/lib/postgresql/data:rw,size=536870912','--memory','512m','--pids-limit','128',pgimage)
        for _ in range(90):
            if d('exec',pg,'pg_isready','-h','127.0.0.1','-U','finrun',check=False).returncode==0:break
            time.sleep(.2)
        else:raise RuntimeError('PG readiness timeout')
        cp_owner=secrets.token_urlsafe(32);cp_worker=secrets.token_urlsafe(32)
        redactions.extend([cp_owner,cp_worker])
        sql=f"""REVOKE CREATE ON SCHEMA public FROM PUBLIC;
CREATE ROLE cp_owner LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD '{cp_owner}';
CREATE ROLE cp_worker LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD '{cp_worker}';
CREATE SCHEMA langgraph AUTHORIZATION cp_owner;
ALTER ROLE cp_owner SET search_path=langgraph;
ALTER ROLE cp_worker SET search_path=langgraph;
GRANT USAGE ON SCHEMA langgraph TO cp_worker;
ALTER DEFAULT PRIVILEGES FOR ROLE cp_owner IN SCHEMA langgraph GRANT SELECT,INSERT,UPDATE,DELETE ON TABLES TO cp_worker;
ALTER DEFAULT PRIVILEGES FOR ROLE cp_owner IN SCHEMA langgraph GRANT USAGE,SELECT,UPDATE ON SEQUENCES TO cp_worker;
CREATE SCHEMA app AUTHORIZATION finrun;REVOKE ALL ON SCHEMA app FROM PUBLIC,cp_owner,cp_worker;
CREATE TABLE app.access_probe(id integer);
"""
        d('exec','-i',pg,'psql','-U','finrun','-d','finrun','-v','ON_ERROR_STOP=1',data=sql.encode())
        policy=['--pull=never','--read-only','--cap-drop=ALL','--security-opt=no-new-privileges=true','--memory=768m','--pids-limit=128','--tmpfs','/tmp:rw,noexec,nosuid,size=134217728,mode=1777','--label','io.finrun.a1='+uid]
        setup='finrun-a1-setup-'+uid;owned.append(setup)
        d('run','-i','--name',setup,*policy,'--network',network,'--entrypoint','python',args.image,'-m','finrun_agent.research','checkpoint.setup',data=json.dumps({'checkpoint_dsn':f'postgresql://cp_owner:{cp_owner}@postgres/finrun'}).encode()+b'\n',label='checkpoint-setup',timeout=45)
        # Role checks never print credentials or full DSNs.
        checksql="SELECT count(*) FROM app.access_probe;"
        denied=d('exec','-i',pg,'psql','-U','cp_worker','-d','finrun','-v','ON_ERROR_STOP=1',data=checksql.encode(),check=False)
        assert denied.returncode!=0
        record['checkpoint_worker_app_access_denied']=True
        # Tests import packaged code from /opt/finrun; only test/schema/script inputs are mounted.
        name='finrun-a1-tests-'+uid;owned.append(name)
        modules=['test_research_contracts','test_research_prompts','test_research_tools','test_research_effects','test_research_workflow','test_history_workflow','test_history_metrics','test_history_reports']
        if args.workflow=='investigation':modules=['test_investigation','test_investigation_v1','test_investigation_cashflow']
        if args.workflow in ('2.1','2.2','2.3','2.4','2.5','2.6','2.7','2.8'):modules.extend(['test_research_remediation','test_research_remediation_workflow'])
        if args.workflow in ('2.2','2.3','2.4','2.5','2.6','2.7','2.8'):modules.extend(['test_research_capacity','test_research_capacity_workflow'])
        if args.workflow in ('2.3','2.4','2.5','2.6','2.7','2.8'):modules.extend(['test_research_structured','test_research_structured_workflow'])
        if args.workflow in ('2.4','2.5','2.6','2.7','2.8'):modules.extend(['test_research_planner','test_research_planner_workflow','test_research_planner_repair'])
        if args.workflow in ('2.5','2.6','2.7','2.8'):modules.extend(['test_research_analyst','test_research_analyst_workflow','test_research_analyst_repair'])
        if args.workflow in ('2.6','2.7','2.8'):modules.extend(['test_research_reviewer','test_research_reviewer_workflow','test_research_reviewer_repair'])
        if args.workflow in ('2.7','2.8'):modules.extend(['test_research_envelope','test_research_envelope_workflow'])
        if args.workflow=='2.8': modules.extend(['test_research_reading','test_research_reading_workflow','test_research_reader_v2','test_research_reader_v3','test_research28_live_gate','test_research28_interpretation','test_research28_fairness_review','test_reading_positions'])
        development_checks=['test_new_effect_schema_validates_real_compiled_plan','test_fixed_effect_schema_resolves_new_plan_and_batch_limit','test_published_schema_matches_models_and_fixtures','test_shared_schemas_validate_four_tools_and_error_response','test_shared_effect_schema_resolves_frozen_source_and_node_contracts']
        if args.workflow=='investigation':development_checks+=['test_report_schema','test_production_report_validates_shared_schema_without_old_reading_identity','test_shared_canary_input_and_effect_schemas_match_real_fixture','test_supported_observation_does_not_mark_cause_answered_or_rewrite_numbers']
        development_checks+=['test_dynamic_schema_lists_actual_option_ids_and_rejects_legacy_fields','test_diagnostic_schemas_accept_coverage_and_safe_draft'] if args.workflow in ('2.5','2.6','2.7','2.8') else []
        if args.workflow in ('2.6','2.7','2.8'):development_checks+=['test_first_inputs_and_effective_schema_expose_actual_contracts','test_shared_diagnostics_and_repair_schemas_match_runtime']
        if args.workflow in ('2.7','2.8'):development_checks+=['test_shared_schemas_match_runtime_selection_and_envelope','test_reviewer_effect_schema_and_compiled_provenance']
        if args.workflow=='2.8': development_checks+=['test_reading_schema_matches_actual_tree','test_reader2_schema_matches_actual_tree','test_reader3_schema_matches_actual_tree','test_old_reader_versions_and_sidecar_stay_exact']
        record['host_only_development_checks']=development_checks+['test_contract_schema (3 tests)']
        test_code="""import unittest,sys,pathlib,json,importlib.metadata
pathlib.Path('/opt/finrun/artifacts/validation').mkdir(exist_ok=True)
print('VERSIONS='+json.dumps({n:importlib.metadata.version(n) for n in ['langgraph','pydantic','openai']}),flush=True)
suite=unittest.defaultTestLoader.loadTestsFromNames(sys.argv[1:])
def flatten(s):
 for t in s:
  if isinstance(t,unittest.TestSuite):yield from flatten(t)
  else:yield t
excluded=set("""+repr(development_checks)+""")
suite=unittest.TestSuite(t for t in flatten(suite) if t._testMethodName not in excluded)
result=unittest.TextTestRunner(verbosity=2).run(suite)
print('LINUX_RESULTS='+json.dumps({'tests':result.testsRun,'failures':len(result.failures),'errors':len(result.errors),'skips':len(result.skipped)}),flush=True)
raise SystemExit(not result.wasSuccessful() or bool(result.skipped))
"""
        batches=[('linux-unit-contract-graph',modules,300 if args.workflow in ('2.4','2.5','2.6','2.7','2.8') else 240 if args.workflow=='2.3' else 150)]
        if args.workflow in ('2.6','2.7','2.8'):
            reviewer_modules=[m for m in modules if m.startswith('test_research_reviewer')]
            batches=[('linux-baseline-contract-graph',[m for m in modules if m not in reviewer_modules],300),
                     ('linux-reviewer-contract-graph',reviewer_modules,150)]
        if args.workflow=='2.7':
            envelope_modules=[m for m in modules if m.startswith('test_research_envelope')]
            batches=[(label,[m for m in batch if m not in envelope_modules],bound) for label,batch,bound in batches]
            batches.append(('linux-envelope-contract-graph',envelope_modules,150))
        record['linux_test_batches']=[{'name':label,'modules':batch,'timeout_seconds':bound} for label,batch,bound in batches]
        if args.workflow=='2.8':
            reading_modules=[m for m in modules if m.startswith('test_research_read') or m=='test_research28_live_gate']
            batches=[(label,[m for m in batch if m not in reading_modules],bound) for label,batch,bound in batches]
            batches.append(('linux-reading-contract-graph',reading_modules,180))
        if args.focus=='reading':
            batches=[batch for batch in batches if batch[0]=='linux-reading-contract-graph']
        record['linux_test_batches']=[{'name':label,'modules':batch,'timeout_seconds':bound} for label,batch,bound in batches]
        if args.focus in ('live-gate','cashflow-pilot'):batches=[]
        for index,(label,batch,bound) in enumerate(batches):
            batch_name=name+'-'+str(index);owned.append(batch_name)
            d('run','--name',batch_name,*policy,'--network','none','--tmpfs','/opt/finrun/artifacts:rw,size=134217728,mode=1777',
              '--mount',f'type=bind,source={ROOT/"tests/python"},target=/opt/finrun/tests/python,readonly',
              '--mount',f'type=bind,source={ROOT/"contracts"},target=/opt/finrun/contracts,readonly',
              '--mount',f'type=bind,source={ROOT/"scripts"},target=/opt/finrun/scripts,readonly',
              *(['--mount',f'type=bind,source={ROOT/"artifacts/validation/agent-a27-live-20261025T071316Z-b61cf3"},target=/tmp/b28-original,readonly','--env','FINRUN_B28_FROZEN_DIR=/tmp/b28-original/frozen-inputs','--mount',f'type=bind,source={ROOT/"artifacts/validation/agent-a28-reading3-live-20261026T083756Z-132e59"},target=/tmp/reading3-archive,readonly','--env','FINRUN_READING_ARCHIVE=/tmp/reading3-archive'] if args.workflow=='2.8' else []),
              '--env','PYTHONPATH=/opt/finrun/python:/opt/finrun/tests/python','--entrypoint','python',args.image,'-c',test_code,*batch,label=label,timeout=bound)
        # Generate synthetic inputs for the ordinary E2E matrix only.
        fixtures=folder/'fixtures';fixtures.mkdir()
        if not pilot:
            sys.path.insert(0,str(ROOT/'tests/python'));from test_research_tools import research_input
            for market,currency,code,exchange in [('CN','CNY','600000','SH'),('HK','HKD','00700','HKEX'),('US','USD','AAPL','NASDAQ')]:
                data=research_input();data['company'].update(market=market,code=code,exchange=exchange,name='Synthetic acceptance fixture '+market)
                if market=='HK':data['mapping_version']='hk-total-revenue.2'
                for period in data['periods']:
                    for field in period['fields'].values():field['currency']=currency
                (fixtures/(market+'.json')).write_text(json.dumps(data,ensure_ascii=False),encoding='utf-8')
        if args.workflow == 'investigation' and not pilot:
            from evaluate_cashflow_investigation import FIXTURE, make_input
            cashflow_fixtures = json.loads(FIXTURE.read_text(encoding='utf-8'))
            cases = {case['id']: case for case in cashflow_fixtures['cases']}
            for case_id in ('cn_both_aspects_supported', 'hk_partial_with_low_confidence_ocr', 'us_supported_html_locator'):
                case = cases[case_id]
                value = make_input(case, cashflow_fixtures)
                value.pop('report_anchor')
                (fixtures / ('cashflow-' + case['market'] + '.json')).write_text(
                    json.dumps(value, ensure_ascii=False), encoding='utf-8')
        port=json.loads(d('inspect','--format','{{json .NetworkSettings.Ports}}',pg).stdout)['5432/tcp'][0]['HostPort']
        env.update(FINRUN_TEST_DSN=f'postgresql://finrun:{env["POSTGRES_PASSWORD"]}@127.0.0.1:{port}/finrun?sslmode=disable',
            FINRUN_A1_IMAGE=args.image,FINRUN_A1_NETWORK=network,FINRUN_A1_DOCKER_HOST=docker[2],
            FINRUN_A1_CP_DSN=f'postgresql://cp_worker:{cp_worker}@postgres/finrun',FINRUN_A1_FIXTURES=str(fixtures),FINRUN_A1_OUTPUT=str(folder),
            GOTOOLCHAIN='local',GOPROXY='off',GOCACHE=str(ROOT/'.cache/go-build'),GOMODCACHE=env.get('GOMODCACHE',str(ROOT/'.cache/go-mod')))
        target={'2.0':'TestResearchV2RealContainerFlow','2.1':'TestResearchV21RealContainerFlow','2.2':'TestResearchV22RealContainerFlow','2.3':'TestResearchV23RealContainerFlow','2.4':'TestResearchV24RealContainerFlow','2.5':'TestResearchV25RealContainerFlow','2.6':'TestResearchV26RealContainerFlow','2.7':'TestResearchV27RealContainerFlow','2.8':'TestResearchV28RealContainerFlow','investigation':'TestInvestigationRealContainerFlow'}[args.workflow]
        if args.focus=='live-gate':target='TestResearchV28LocalLiveContainerGate'
        if args.workflow=='investigation':target='(TestInvestigationRealContainerFlow|TestPGInvestigationDisabledFailsBeforeWorkerOrModel|TestPGReportBoundInvestigationAdmission)'
        test_seconds=360
        if pilot:
            target='TestReportBoundCashflowPilot';test_seconds=980 if args.live_once_ledger else 360
            env.update(FINRUN_PILOT_HISTORY_ENVELOPE=str(args.history_envelope.resolve(strict=True)),FINRUN_PILOT_PYTHON=sys.executable,
                FINRUN_PILOT_FILING=str((args.pdf or args.sec_html).resolve(strict=True)),FINRUN_PILOT_OFFICIAL_URL=args.official_url,
                FINRUN_PILOT_FILING_SHA256=args.filing_sha256,FINRUN_PILOT_REPORT_PERIOD=args.filing_period,
                FINRUN_PILOT_NET_PROFIT=args.net_profit_native,FINRUN_PILOT_CASHFLOW=args.cashflow_native,FINRUN_PILOT_CURRENCY=args.currency,
                FINRUN_PILOT_FILING_KIND='pdf' if args.pdf else 'sec-html',FINRUN_PILOT_PAGE_START=str(args.page_start or ''),
                FINRUN_PILOT_PAGE_END=str(args.page_end or ''),FINRUN_PILOT_EXPECTED_CHANGE_PAGE=str(args.expected_change_page or ''),
                FINRUN_PILOT_EXPECTED_CHANGE_TEXT=args.expected_change_text or '',FINRUN_PILOT_EXPECT_PARTIAL='1' if args.expect_partial else '0',
                FINRUN_PILOT_AUTO_PREPARE='1' if args.auto_prepare_cn else '0')
            if args.live_once_ledger:
                import model_settings
                settings=model_settings.load()
                name='finrun-a1-model-preflight-'+uid;owned.append(name)
                preflight=d('run','--name',name,*policy,'--network','none','--env',
                    'FINRUN_MODEL_GATEWAY_URL=http://127.0.0.1:1/internal/v1/model','--entrypoint','python',args.image,
                    '-c',PROTOCOL15_MODEL_PREFLIGHT,args.image,settings.model,label='protocol15-model-preflight',timeout=45)
                attestation=json.loads(preflight.stdout)
                if attestation != {'image':args.image,'model':settings.model,'gateway':True,'request_bytes':524288,'response_bytes':2097152}:
                    raise RuntimeError('protocol15 offline model preflight did not verify')
                record['protocol15_model_preflight']=attestation
                env.update(FINRUN_PILOT_LIVE_LEDGER=str(args.live_once_ledger.resolve()),
                    FINRUN_PILOT_MODEL_PREFLIGHT=json.dumps(attestation),
                    FINRUN_PILOT_MODEL_KEY=settings.key,FINRUN_PILOT_MODEL_NAME=settings.model)
                redactions.append(settings.key)
        call([str(ROOT/'.tools/go1.27.2/go/bin/go.exe'),'test','-count=1','-json',f'-timeout={test_seconds}s','./internal/runtimeapp','-run','^'+target+'$'],label='go-worker-tool-postgres-e2e',timeout=test_seconds+120)
        record['result']='pass'
    except Exception as exc:record['error']=type(exc).__name__+': '+str(exc)
    finally:
        if pilot and args.live_once_ledger:
            dispatch=folder/'cashflow-live-dispatch.json'
            if dispatch.is_file():
                try:
                    record['external_model_calls']=json.loads(dispatch.read_text(encoding='utf-8'))['provider_https_attempts']
                except (OSError, UnicodeError, ValueError, KeyError, TypeError):
                    record['external_model_calls']=None
            elif args.live_once_ledger.is_file():
                record['external_model_calls']=None
        # Cleanup is bounded per resource, independently recorded, and cannot
        # prevent the final manifest from being written after a partial failure.
        record['cleanup_complete']=False
        persist()
        children=[]
        if record.get('network_created'):
            try:
                query=d('network','inspect',network,check=False,timeout=15)
                if query.returncode:
                    record['network_inspection']='unknown'
                else:
                    info=json.loads(query.stdout)[0]
                    if (info.get('Labels') or {}).get('io.finrun.a1')!=uid:
                        raise ValueError('Owned network label mismatch')
                    children=list((info.get('Containers') or {}).keys())
                    record['network_inspection']='owned'
            except Exception as exc:
                record['network_inspection']='unknown';record['cleanup_error']=type(exc).__name__
        for name in list(dict.fromkeys(children+owned)):
            item={'resource':name,'state':'unknown','removed':False}
            try:
                check=d('inspect',name,check=False,timeout=15)
                if check.returncode:
                    if b'no such' in (check.stderr+check.stdout).lower():item.update(state='not_found',removed=True)
                else:
                    obj=json.loads(check.stdout)[0]
                    direct_owned=(obj.get('Config',{}).get('Labels') or {}).get('io.finrun.a1')==uid
                    child_owned=record.get('network_inspection')=='owned' and network in (obj.get('NetworkSettings',{}).get('Networks') or {})
                    if not (direct_owned or child_owned):raise ValueError('Container ownership mismatch')
                    item.update(state='running' if obj['State']['Running'] else 'exited',exit_code=obj['State']['ExitCode'])
                    result=d('rm','-f',name,check=False,timeout=15)
                    item['removed']=result.returncode==0
            except Exception as exc:item['error']=type(exc).__name__
            record['cleanup'].append(item);persist()
        if record.get('network_created'):
            try:
                result=d('network','rm',network,check=False,timeout=15)
                record['network_removed']=result.returncode==0 or b'not found' in (result.stderr+result.stdout).lower()
            except Exception as exc:record['network_removed']=False;record['network_cleanup_error']=type(exc).__name__
        else:record['network_removed']=True
        record['cleanup_complete']=all(x['removed'] for x in record['cleanup']) and record['network_removed']
        if not record['cleanup_complete']:record['result']='fail'
        record['source_sha256']={p.relative_to(ROOT).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in (ROOT/'internal/runtimeapp').glob('*.go')}
        record['artifact_sha256']={p.relative_to(folder).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.rglob('*') if p.is_file() and p.name not in ('progress.json','manifest.json')}
        persist('manifest.json')
        print(json.dumps({'result':record['result'],'evidence':str(folder/'manifest.json'),'error':record.get('error'),'cleanup_complete':record['cleanup_complete']},ensure_ascii=True))
    return int(record['result']!='pass')

if __name__=='__main__':raise SystemExit(main())
