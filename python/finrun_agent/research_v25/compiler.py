"""Compile only explicitly selected, question-bound choices; derive coverage."""
from .contracts import AnalysisSelection, CompiledFindings, Review
from .feedback import parse, ContractError, issue
from .catalog import catalog_for, eligible
from .rendering import render_statement, VERIFICATION_LABELS
from ..research_validation import document_hash
from ..model import canonical


def analyst_draft_view(selected, session, catalog):
    if sum(len(t.statements) for t in selected.themes)>192:
        return None
    question_indices = {qid: index for index, qid in enumerate(catalog['answer_contracts'])}
    value = {'schema_version': 'research-analysis-repair-context.2.5', 'structure_valid': True,
            'binding': session.context.binding.model_dump(mode='json'),
            'plan_hash': catalog['plan_hash'], 'catalog_hash': catalog['catalog_hash'],
            'draft_hash': document_hash(selected),
            'themes': [{'theme_index': ti, 'theme_id': theme.theme_id,
                        'statements': [{'statement_index': si,
                                        'option_id': s.option_id if s.option_id in catalog['options'] else None}
                                       for si, s in enumerate(theme.statements)],
                        'verification_requests': [{'verification_index': vi,
                                                   'question_index': question_indices.get(v.question_id),
                                                   'scope_id': v.scope_id if v.scope_id in catalog['scopes'] else None,
                                                   'missing_evidence': v.missing_evidence}
                                                  for vi, v in enumerate(theme.verification_requests)]}
                       for ti, theme in enumerate(selected.themes)]}
    return value if len(canonical(value))<=24*1024-128 else None


def compile_findings(value, session, plan):
    selected = parse(AnalysisSelection, value)
    catalog = catalog_for(plan, session)
    issues = []
    def error(code, path, target=None, **kw):
        issues.append(issue(code, path, target=target, **kw))
    if selected.binding != session.context.binding:
        error('RESEARCH_BINDING_MISMATCH', '/binding')
    if selected.plan_hash != document_hash(plan):
        error('RESEARCH_PLAN_HASH_MISMATCH', '/plan_hash')
    if selected.catalog_hash != catalog['catalog_hash']:
        error('RESEARCH_CATALOG_MISMATCH', '/catalog_hash')
    # A foreign binding must not receive a projection of this snapshot's options.
    if issues:
        raise ContractError(issues[0]['code'], issues=issues, blocked_checks=['analysis_compilation'])
    contracts, options = catalog['answer_contracts'], catalog['options']
    covered = {q: set() for q in contracts}
    blocked = {q: set() for q in contracts}
    statement_ids = {q: [] for q in contracts}
    themes, statements = [], []
    seen_ids, seen_options, seen_themes = set(), set(), set()
    for ti, theme in enumerate(selected.themes):
        path = f'/themes/{ti}'
        if theme.theme_id in seen_themes:
            error('RESEARCH_DUPLICATE_ID', path + '/theme_id')
        seen_themes.add(theme.theme_id)
        compiled, qids = [], set()
        for si, statement in enumerate(theme.statements):
            sp = path + f'/statements/{si}'
            if statement.statement_id in seen_ids or statement.statement_id in contracts:
                error('RESEARCH_DUPLICATE_ID', sp + '/statement_id')
                continue
            seen_ids.add(statement.statement_id)
            option = options.get(statement.option_id)
            if option is None:
                error('RESEARCH_OPTION_UNKNOWN', sp + '/option_id', allowed=sorted(options),
                      action='select_question_option', related_path='/catalog/options')
                continue
            if statement.option_id in seen_options:
                error('RESEARCH_OPTION_DUPLICATE', sp + '/option_id', statement.option_id,
                      action='remove_duplicate_option')
                continue
            seen_options.add(statement.option_id)
            qid, scope_id, predicate = option['question_id'], option['scope_id'], option['predicate']
            scope = catalog['scopes'][scope_id]
            # These are program-owned choices. Reassert their goal constraint.
            if predicate not in eligible(scope, contracts[qid]['goal_code']):
                error('RESEARCH_GOAL_PREDICATE_MISMATCH', sp + '/option_id', qid,
                      allowed=contracts[qid]['allowed_option_ids'], related_path='/catalog/answer_contracts/' + qid)
                continue
            atom = {'statement_id': statement.statement_id, 'option_id': statement.option_id,
                    'question_id': qid, 'scope_id': scope_id, 'predicate': predicate,
                    'fact_ids': list(option['fact_ids']),
                    'metric_bindings': [{k: catalog['facts'][fid][k] for k in ('metric_ref', 'formula_id', 'semantic_hash')}
                                        for fid in option['fact_ids']],
                    'text': render_statement(predicate, scope, catalog),
                    'comparison_state': scope['comparison_state'], 'reason': scope['reason']}
            (blocked[qid] if option['coverage_role'] == 'blocked' else covered[qid]).update(option['fact_ids'])
            statement_ids[qid].append(statement.statement_id)
            qids.add(qid)
            statements.append(atom)
            compiled.append(atom)
        verification, seen_verification = [], set()
        for vi, verification_request in enumerate(theme.verification_requests):
            vp = path + f'/verification_requests/{vi}'
            qid, sid = verification_request.question_id, verification_request.scope_id
            if qid not in contracts:
                error('RESEARCH_QUESTION_UNKNOWN', vp + '/question_id', allowed=sorted(contracts))
                continue
            if sid not in contracts[qid]['allowed_scope_ids']:
                error('RESEARCH_SCOPE_UNPLANNED', vp + '/scope_id', qid,
                      allowed=contracts[qid]['allowed_scope_ids'], related_path='/catalog/answer_contracts/' + qid)
                continue
            if qid not in qids:
                error('RESEARCH_COVERAGE_INCOMPLETE', vp + '/question_id', qid,
                      allowed=contracts[qid]['allowed_option_ids'], action='select_question_option')
            scope = catalog['scopes'][sid]
            reason = str(scope['reason'] or '')
            allowed = {'operating_context_not_in_current_data'}
            if 'missing_field' in reason: allowed.add('missing_financial_field')
            if any(x in reason for x in ('definition', 'unverified', 'dependency')): allowed.add('unverified_definition')
            if any(x in reason for x in ('period', 'stage', 'calendar')): allowed.add('unverified_fiscal_period')
            if any(x in reason for x in ('currency', 'scope')): allowed.add('noncomparable_currency_scope')
            if verification_request.missing_evidence not in allowed:
                error('RESEARCH_PREDICATE_INVALID', vp + '/missing_evidence', sid, allowed=sorted(allowed))
            signature = (qid, sid, verification_request.missing_evidence)
            if signature in seen_verification:
                error('RESEARCH_DUPLICATE_ID', vp)
            seen_verification.add(signature)
            verification.append({**verification_request.model_dump(mode='json'),
                                 'text': VERIFICATION_LABELS[verification_request.missing_evidence],
                                 'fact_ids': scope['fact_ids']})
        themes.append({'theme_id': theme.theme_id, 'question_ids': sorted(qids),
                       'statement_ids': [s['statement_id'] for s in compiled],
                       'verification_requests': verification})
    count = sum(len(t.statements) for t in selected.themes)
    if count > 192:
        error('RESEARCH_TOTAL_STATEMENT_LIMIT', '/themes', actual=count, maximum=192)
    results, ledger = [], []
    global_coverage = {fid: 'value_listed_only' for fid in catalog['facts']}
    for qid, contract in contracts.items():
        required = set(contract['required_fact_ids'])
        analysed = covered[qid] & required
        limited = (blocked[qid] - analysed) & required
        missing = required - (analysed | limited)
        ledger.append({'question_id': qid, 'required_fact_ids': sorted(required),
                       'analysed_fact_ids': sorted(analysed), 'blocked_fact_ids': sorted(limited),
                       'missing_fact_ids': sorted(missing)})
        if missing:
            candidates = [oid for oid in contract['allowed_option_ids'] if set(options[oid]['fact_ids']) & missing]
            error('RESEARCH_COVERAGE_INCOMPLETE', '/themes', qid, actual=len(missing),
                  allowed=candidates, action='select_missing_coverage', related_path='/catalog/answer_contracts/' + qid)
        # No model-authored status can turn an omission into a data limitation.
        status = 'answered' if not limited else 'partially_answered' if analysed else 'data_limited'
        results.append({'question_id': qid, 'status': status, 'statement_ids': statement_ids[qid],
                        'unresolved_fact_ids': sorted(limited),
                        'reason_code': 'source_data_limited' if limited else 'none',
                        'goal_code': contract['goal_code'], 'text': contract['text'],
                        'required_fact_ids': contract['required_fact_ids']})
        for fid in analysed: global_coverage[fid] = 'analysed'
        for fid in limited:
            if global_coverage[fid] != 'analysed': global_coverage[fid] = 'blocked_by_data'
    if issues:
        view=analyst_draft_view(selected, session, catalog)
        raise ContractError(issues[0]['code'], issues=issues, stage='analysis', coverage=ledger,
                            repair_context=view, blocked_checks=['draft_view_capacity'] if view is None else [])
    return CompiledFindings(schema_version='research-findings-compiled.2.5', binding=selected.binding,
                            plan_hash=selected.plan_hash, catalog_hash=selected.catalog_hash, selection=selected,
                            facts=list(catalog['facts'].values()), statements=statements, themes=themes,
                            question_results=results, coverage=global_coverage)


def validate_findings(value,session,plan):
    if isinstance(value,CompiledFindings) or isinstance(value,dict) and value.get('schema_version')=='research-findings-compiled.2.5':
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
