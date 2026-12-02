"""Validate model intent and rebuild every financial assertion from evidence."""
from .contracts import AnalysisSelection, CompiledFindings, Review
from .feedback import parse, ContractError, issue
from .catalog import catalog_for, eligible
from .rendering import render_statement, VERIFICATION_LABELS
from ..research_validation import document_hash


def compile_findings(value, session, plan):
    selected=parse(AnalysisSelection,value)
    catalog=catalog_for(plan,session)
    issues=[]
    def error(code,path,target=None,**kw): issues.append(issue(code,path,target=target,**kw))
    if selected.binding!=session.context.binding: error('RESEARCH_BINDING_MISMATCH','/binding')
    if selected.plan_hash!=document_hash(plan): error('RESEARCH_PLAN_HASH_MISMATCH','/plan_hash')
    if selected.catalog_hash!=catalog['catalog_hash']: error('RESEARCH_CATALOG_MISMATCH','/catalog_hash')
    themes,statements,by_id,assignments=[],[],{},{}
    seen_themes=set()
    questions=catalog['answer_contracts']
    for ti,theme in enumerate(selected.themes):
        path=f'/themes/{ti}'
        if theme.theme_id in seen_themes: error('RESEARCH_DUPLICATE_ID',path+'/theme_id')
        seen_themes.add(theme.theme_id)
        if len(set(theme.question_ids))!=len(theme.question_ids): error('RESEARCH_DUPLICATE_ID',path+'/question_ids')
        known=[q for q in theme.question_ids if q in questions]
        if len(known)!=len(theme.question_ids): error('RESEARCH_REFERENCE_UNKNOWN',path+'/question_ids')
        compiled=[]
        for si,s in enumerate(theme.statements):
            sp=path+f'/statements/{si}'
            if s.statement_id in by_id or s.statement_id in questions:
                error('RESEARCH_DUPLICATE_ID',sp+'/statement_id'); continue
            by_id[s.statement_id]=None
            scope=catalog['scopes'].get(s.scope_id)
            if scope is None:
                error('RESEARCH_REFERENCE_UNKNOWN',sp+'/scope_id'); continue
            qids=[q for q in known if s.scope_id in questions[q]['allowed_scope_ids']]
            if not qids: error('RESEARCH_SCOPE_UNPLANNED',sp+'/scope_id',s.scope_id)
            allowed=set(scope['allowed_predicates'])
            if s.predicate not in allowed: error('RESEARCH_PREDICATE_INVALID',sp+'/predicate',s.scope_id,allowed=sorted(allowed))
            atom={'statement_id':s.statement_id,'scope_id':s.scope_id,'predicate':s.predicate,
                'fact_ids':scope['fact_ids'], 'metric_bindings':[{k:catalog['facts'][f][k] for k in ('metric_ref','formula_id','semantic_hash')} for f in scope['fact_ids']],
                'text':render_statement(s.predicate,scope,catalog) if s.predicate in allowed else '',
                'comparison_state':scope['comparison_state'],'reason':scope['reason']}
            assignments[s.statement_id]=qids
            by_id[s.statement_id]=atom
            statements.append(atom);compiled.append(atom)
        verification=[]
        seen_verification=set()
        for vi,v in enumerate(theme.verification_requests):
            vp=path+f'/verification_requests/{vi}'
            scope=catalog['scopes'].get(v.scope_id)
            if scope is None:
                error('RESEARCH_REFERENCE_UNKNOWN',vp+'/scope_id');continue
            if not any(v.scope_id in questions[q]['allowed_scope_ids'] for q in known): error('RESEARCH_SCOPE_UNPLANNED',vp+'/scope_id',v.scope_id)
            reason=str(scope['reason'] or '')
            allowed={'operating_context_not_in_current_data'}
            if 'missing_field' in reason: allowed.add('missing_financial_field')
            if any(x in reason for x in ('definition','unverified','dependency')): allowed.add('unverified_definition')
            if any(x in reason for x in ('period','stage','calendar')): allowed.add('unverified_fiscal_period')
            if any(x in reason for x in ('currency','scope')): allowed.add('noncomparable_currency_scope')
            if v.missing_evidence not in allowed: error('RESEARCH_PREDICATE_INVALID',vp+'/missing_evidence',v.scope_id,allowed=sorted(allowed))
            sig=(v.scope_id,v.missing_evidence)
            if sig in seen_verification: error('RESEARCH_DUPLICATE_ID',vp)
            seen_verification.add(sig)
            verification.append({**v.model_dump(mode='json'),'text':VERIFICATION_LABELS[v.missing_evidence],'fact_ids':scope['fact_ids']})
        themes.append({'theme_id':theme.theme_id,'question_ids':theme.question_ids,'statement_ids':[s['statement_id'] for s in compiled],'verification_requests':verification})
    if len(statements)>192: error('RESEARCH_TOTAL_STATEMENT_LIMIT','/themes',actual=len(statements),maximum=192)
    results=[];seen_questions=set();used=set();global_coverage={f:'value_listed_only' for f in catalog['facts']}
    for ri,result in enumerate(selected.question_results):
        path=f'/question_results/{ri}'
        contract=questions.get(result.question_id)
        if contract is None:
            error('RESEARCH_REFERENCE_UNKNOWN',path+'/question_id');continue
        if result.question_id in seen_questions: error('RESEARCH_DUPLICATE_ID',path+'/question_id',result.question_id)
        seen_questions.add(result.question_id)
        if len(set(result.statement_ids))!=len(result.statement_ids): error('RESEARCH_DUPLICATE_ID',path+'/statement_ids')
        required=set(contract['required_fact_ids']); covered=set();blocked=set()
        signatures=set()
        for si,sid in enumerate(result.statement_ids):
            atom=by_id.get(sid)
            if atom is None:
                error('RESEARCH_REFERENCE_UNKNOWN',path+f'/statement_ids/{si}');continue
            if result.question_id not in assignments[sid]:
                error('RESEARCH_SCOPE_UNPLANNED',path+f'/statement_ids/{si}',result.question_id);continue
            scope=catalog['scopes'][atom['scope_id']]
            if atom['predicate'] not in eligible(scope,contract['goal_code']):
                error('RESEARCH_COVERAGE_INCOMPLETE',path+f'/statement_ids/{si}',result.question_id);continue
            signature=(atom['scope_id'],atom['predicate'])
            if signature in signatures: error('RESEARCH_DUPLICATE_ID',path+f'/statement_ids/{si}',result.question_id)
            signatures.add(signature);used.add(sid)
            if atom['predicate'] in ('missing_dependency','comparison_unavailable'): blocked.update(atom['fact_ids'])
            else: covered.update(atom['fact_ids'])
        if required-(covered|blocked): error('RESEARCH_COVERAGE_INCOMPLETE',path,result.question_id,actual=len(required-(covered|blocked)))
        unresolved=(blocked-covered)&required
        status='answered' if not unresolved else 'partially_answered' if covered&required else 'data_limited'
        if (result.status!=status or set(result.unresolved_fact_ids)!=unresolved or len(set(result.unresolved_fact_ids))!=len(result.unresolved_fact_ids)
                or result.reason_code!=('none' if not unresolved else 'source_data_limited')):
            error('RESEARCH_COVERAGE_STATUS',path,result.question_id,allowed=[status])
        for fid in required:
            if fid in covered: global_coverage[fid]='analysed'
            elif fid in blocked and global_coverage[fid]!='analysed': global_coverage[fid]='blocked_by_data'
        results.append({**result.model_dump(mode='json'),'goal_code':contract['goal_code'],
            'text':contract['text'],'required_fact_ids':contract['required_fact_ids']})
    if seen_questions!=set(questions): error('RESEARCH_COVERAGE_INCOMPLETE','/question_results',actual=len(questions)-len(seen_questions))
    if used!=set(by_id): error('RESEARCH_COVERAGE_INCOMPLETE','/themes',actual=len(set(by_id)-used))
    for ti,theme in enumerate(themes):
        if any(not any(s in r['statement_ids'] for s in theme['statement_ids']) for q in theme['question_ids'] for r in results if r['question_id']==q):
            error('RESEARCH_COVERAGE_INCOMPLETE',f'/themes/{ti}/question_ids')
    if issues: raise ContractError(issues[0]['code'],issues=issues)
    return CompiledFindings(schema_version='research-findings-compiled.2.3',binding=selected.binding,
        plan_hash=selected.plan_hash,catalog_hash=selected.catalog_hash,selection=selected,
        facts=list(catalog['facts'].values()),statements=statements,themes=themes,question_results=results,coverage=global_coverage)


def validate_findings(value,session,plan):
    if isinstance(value,CompiledFindings) or isinstance(value,dict) and value.get('schema_version')=='research-findings-compiled.2.3':
        compiled=parse(CompiledFindings,value)
        expected=compile_findings(compiled.selection,session,plan)
        if compiled!=expected: raise ContractError('RESEARCH_COMPILED_MISMATCH')
        return expected
    return compile_findings(value,session,plan)


def validate_review(value,session,plan,findings):
    findings=validate_findings(findings,session,plan)
    review=parse(Review,value);issues=[]
    if review.binding!=session.context.binding: issues.append(issue('RESEARCH_BINDING_MISMATCH','/binding'))
    if review.findings_hash!=document_hash(findings): issues.append(issue('RESEARCH_FINDINGS_HASH_MISMATCH','/findings_hash'))
    targets={s['statement_id']:s for s in findings.statements}
    targets.update({q['question_id']:q for q in findings.question_results})
    seen=set();decisions=[]
    for index,d in enumerate(review.decisions):
        path=f'/decisions/{index}'
        if d.target_id not in targets:
            issues.append(issue('RESEARCH_REFERENCE_UNKNOWN',path+'/target_id'));continue
        if d.target_id in seen: issues.append(issue('RESEARCH_DUPLICATE_ID',path+'/target_id',target=d.target_id))
        seen.add(d.target_id);decisions.append(d.decision)
        target=targets[d.target_id]
        fields=['formula_period','evidence_support','limitations','no_hypothesis','coverage','rendering']
        is_compare='predicate' in target and (target['predicate'].startswith('period_') or target['predicate']=='comparison_unavailable') or target.get('goal_code')=='cross_period_order'
        if (d.comparability=='not_applicable')==is_compare:
            issues.append(issue('RESEARCH_REVIEW_CONTRADICTION',path+'/comparability',target=d.target_id))
        if any(getattr(d,f)=='not_applicable' for f in fields): issues.append(issue('RESEARCH_REVIEW_CONTRADICTION',path,target=d.target_id))
        failed=any(getattr(d,f)=='fail' for f in fields+['comparability'])
        if (d.decision=='accept' and (failed or d.reason_code!='verified')) or (d.decision!='accept' and (not failed or d.reason_code=='verified')):
            issues.append(issue('RESEARCH_REVIEW_CONTRADICTION',path,target=d.target_id))
    if seen!=set(targets): issues.append(issue('RESEARCH_REVIEW_INCOMPLETE','/decisions',actual=len(set(targets)-seen)))
    expected='stop' if 'stop' in decisions else 'revise' if 'repair' in decisions else 'pass'
    if review.status!=expected: issues.append(issue('RESEARCH_REVIEW_CONTRADICTION','/status',allowed=[expected]))
    if issues: raise ContractError(issues[0]['code'],issues=issues)
    return review
