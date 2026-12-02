"""Bounded review targets, grounded objections, and program-owned applicability."""
from .contracts import Review, ReviewerRepairContext
from .catalog import catalog_for
from .feedback import ContractError, issue, parse
from ..model import canonical
from ..research_validation import document_hash

CHECK_ORDER = ('formula_period', 'comparability', 'evidence_support', 'limitations',
               'no_hypothesis', 'coverage', 'rendering')
CHECK_CODES = {'pass': 0, 'fail': 1, 'not_applicable': 2}
REASON_CHECKS = {
    'coverage_missing': {'coverage'}, 'selection_bias': {'coverage'},
    'unsupported_statement': {'evidence_support', 'limitations'},
    'wrong_scope': {'formula_period', 'comparability'},
    'rendering_mismatch': {'rendering'}, 'hypothesis_forbidden': {'no_hypothesis'},
}


def review_contract_for(findings, catalog):
    """Findings must have been deterministically rebuilt before this call."""
    findings = findings.model_dump(mode='json') if hasattr(findings, 'model_dump') else findings
    statements = {s['statement_id']: s for s in findings['statements']}
    selected = {s['option_id'] for s in statements.values()}
    targets = {}
    for target in findings['statements'] + findings['question_results']:
        is_statement = 'statement_id' in target
        tid = target['statement_id'] if is_statement else target['question_id']
        qid = target['question_id']
        comparison = ((is_statement and (target['predicate'].startswith('period_') or target['predicate'] == 'comparison_unavailable'))
                      or (not is_statement and target['goal_code'] == 'cross_period_order'))
        statement_ids = [tid] if is_statement else target['statement_ids']
        required = set(target['fact_ids'] if is_statement else target['required_fact_ids'])
        analysed, blocked = set(), set()
        for sid in statement_ids:
            atom = statements[sid]
            option = catalog['options'][atom['option_id']]
            (blocked if option['coverage_role'] == 'blocked' else analysed).update(atom['fact_ids'])
        blocked = (blocked - analysed) & required
        analysed &= required
        targets[tid] = {
            'target_kind': 'statement' if is_statement else 'question', 'question_id': qid,
            'goal_code': catalog['answer_contracts'][qid]['goal_code'],
            'predicate': target.get('predicate'),
            **({'statement_ids': statement_ids} if not is_statement else {}),
            'allowed_checks': {'comparability': ['pass', 'fail'] if comparison else ['not_applicable']},
            'coverage_proof': {'required_fact_ids': sorted(required), 'analysed_fact_ids': sorted(analysed),
                               'blocked_fact_ids': sorted(blocked), 'missing_fact_ids': sorted(required - analysed - blocked)},
            'data_limitations': [fid for fid in sorted(required) if fid in blocked or catalog['facts'][fid]['state'] == 'unknown'],
            'allowed_addition_option_ids': [] if is_statement else [oid for oid in catalog['answer_contracts'][qid]['allowed_option_ids'] if oid not in selected],
        }
    core = {'schema_version': 'research-review-contract.2.6',
            'binding': findings['binding'], 'findings_hash': document_hash(findings),
            'check_order': list(CHECK_ORDER), 'target_order': list(targets),
            'default_checks': {check: ['pass', 'fail'] for check in CHECK_ORDER if check != 'comparability'},
            'fact_order': sorted(catalog['facts']), 'statement_order': list(statements),
            'targets': targets,
            'addition_options': {oid: catalog['options'][oid] for t in targets.values() for oid in t['allowed_addition_option_ids']},
            'reason_checks': {kind: sorted(checks) for kind, checks in REASON_CHECKS.items()}}
    return {**core, 'catalog_hash': document_hash(core)}


def reviewer_draft_view(review, contract):
    indices = {name: {value: i for i, value in enumerate(contract[name + '_order'])}
               for name in ('target', 'fact', 'statement')}
    rows = []
    for decision in review.decisions:
        objections = []
        for objection in decision.objections:
            objections.append({'kind': objection.kind, 'check': objection.check,
                'fact_indices': [indices['fact'][f] for f in objection.fact_ids if f in indices['fact']],
                'statement_indices': [indices['statement'][s] for s in objection.statement_ids if s in indices['statement']],
                'unresolved_fact_links': sum(f not in indices['fact'] for f in objection.fact_ids),
                'unresolved_statement_links': sum(s not in indices['statement'] for s in objection.statement_ids),
                'action': objection.action,
                'option_id': objection.option_id if objection.option_id in contract['addition_options'] else None})
        rows.append([indices['target'].get(decision.target_id), decision.decision,
                     [CHECK_CODES[getattr(decision, check)] for check in CHECK_ORDER], decision.reason_code, objections])
    value = {'schema_version': 'research-review-repair-context.2.6', 'structure_valid': True,
             'binding': review.binding.model_dump(mode='json'), 'findings_hash': contract['findings_hash'],
             'review_contract_hash': contract['catalog_hash'], 'draft_hash': document_hash(review), 'rows': rows}
    return value if len(canonical(value)) <= 24 * 1024 - 128 else None


def validate_repair_view(view, contract):
    if view.findings_hash != contract['findings_hash'] or view.review_contract_hash != contract['catalog_hash']:
        raise ContractError('RESEARCH_REVIEW_CONTRACT_MISMATCH')
    for target_index, _, _, _, objections in view.rows:
        if target_index is not None and target_index >= len(contract['target_order']):
            raise ContractError('RESEARCH_REFERENCE_UNKNOWN')
        for objection in objections:
            if any(i >= len(contract['fact_order']) for i in objection.fact_indices) or any(i >= len(contract['statement_order']) for i in objection.statement_indices):
                raise ContractError('RESEARCH_REFERENCE_UNKNOWN')
            if objection.option_id is not None and objection.option_id not in contract['addition_options']:
                raise ContractError('RESEARCH_OPTION_UNKNOWN')


def validate_review(value, session, plan, findings):
    from .compiler import validate_findings
    findings = validate_findings(findings, session, plan)
    catalog = catalog_for(plan, session)
    contract = review_contract_for(findings, catalog)
    review = parse(Review, value)
    issues = []

    def error(code, path, target=None, **kw):
        issues.append(issue(code, path, target=target, **kw))

    if review.binding != session.context.binding: error('RESEARCH_BINDING_MISMATCH', '/binding')
    if review.findings_hash != contract['findings_hash']: error('RESEARCH_FINDINGS_HASH_MISMATCH', '/findings_hash')
    if review.review_contract_hash != contract['catalog_hash']: error('RESEARCH_REVIEW_CONTRACT_MISMATCH', '/review_contract_hash')
    if issues:
        raise ContractError(issues[0]['code'], issues=issues, blocked_checks=['review_admission'])
    seen, decisions = set(), []
    for index, decision in enumerate(review.decisions):
        path = f'/decisions/{index}'
        tid = decision.target_id
        target = contract['targets'].get(tid)
        if target is None:
            error('RESEARCH_REFERENCE_UNKNOWN', path + '/target_id', allowed=contract['target_order'])
            continue
        if tid in seen: error('RESEARCH_DUPLICATE_ID', path + '/target_id', tid)
        seen.add(tid)
        decisions.append(decision.decision)
        failed = {check for check in CHECK_ORDER if getattr(decision, check) == 'fail'}
        for check in CHECK_ORDER:
            allowed = target['allowed_checks'].get(check) or contract['default_checks'][check]
            if getattr(decision, check) not in allowed:
                error('RESEARCH_REVIEW_CONTRADICTION', path + '/' + check, tid, allowed=allowed,
                      related_path='/review_contract/targets/' + tid + '/allowed_checks/' + check)
        if decision.decision == 'accept':
            if failed or decision.reason_code != 'verified' or decision.objections:
                error('RESEARCH_REVIEW_CONTRADICTION', path, tid)
            continue
        if not failed or decision.reason_code == 'verified' or not decision.objections:
            error('RESEARCH_REVIEW_GROUNDING', path + '/objections', tid, action='locate_review_objection')
        grounded_checks, signatures = set(), set()
        for oi, objection in enumerate(decision.objections):
            op = path + f'/objections/{oi}'
            signature = document_hash(objection)
            valid = signature not in signatures
            signatures.add(signature)
            facts, links = set(objection.fact_ids), set(objection.statement_ids)
            valid &= len(facts) == len(objection.fact_ids) and len(links) == len(objection.statement_ids)
            valid &= facts <= set(target['coverage_proof']['required_fact_ids'])
            valid &= links <= set(target.get('statement_ids', [tid]))
            valid &= objection.check in failed and objection.check in REASON_CHECKS[objection.kind]
            if objection.kind in ('coverage_missing', 'selection_bias'):
                option = contract['addition_options'].get(objection.option_id)
                valid &= (decision.decision == 'repair' and objection.action == 'add_option'
                          and objection.option_id in target['allowed_addition_option_ids'])
                valid &= option is not None and facts == set(option['fact_ids']) if option else False
                if objection.kind == 'coverage_missing':
                    # Unknown/incomparable but documented evidence is not an omission.
                    valid &= bool(facts & set(target['coverage_proof']['missing_fact_ids']))
            else:
                # Potential compiler/source defects cannot be repaired by inventing values.
                # A bound, located concern stops the run for inspection; it is never auto-dismissed.
                valid &= decision.decision == 'stop' and objection.action == 'stop' and objection.option_id is None and bool(links)
            if not valid:
                error('RESEARCH_REVIEW_GROUNDING', op, tid,
                      allowed=target['allowed_addition_option_ids'] if objection.action == 'add_option' else None,
                      related_path='/review_contract/targets/' + tid, action='locate_review_objection')
            else:
                grounded_checks.add(objection.check)
        if failed != grounded_checks or decision.reason_code not in {o.kind for o in decision.objections}:
            error('RESEARCH_REVIEW_GROUNDING', path + '/objections', tid, action='locate_review_objection')
    missing = sorted(set(contract['targets']) - seen)
    if missing: error('RESEARCH_REVIEW_INCOMPLETE', '/decisions', actual=len(missing), allowed=missing)
    expected = 'stop' if 'stop' in decisions else 'revise' if 'repair' in decisions else 'pass'
    if review.status != expected: error('RESEARCH_REVIEW_CONTRADICTION', '/status', allowed=[expected])
    if issues:
        view = reviewer_draft_view(review, contract)
        raise ContractError(issues[0]['code'], issues=issues, repair_context=view,
                            blocked_checks=['draft_view_capacity'] if view is None else [])
    return review


def semantic_findings_hash(findings):
    """Ignore IDs, ordering and theme placement; preserve selected question-bound meaning."""
    findings = findings.model_dump(mode='json') if hasattr(findings, 'model_dump') else findings
    return document_hash({'binding': findings['binding'], 'plan_hash': findings['plan_hash'],
        'options': sorted({s['option_id'] for s in findings['statements']}),
        'verification': sorted({(v['question_id'], v['scope_id'], v['missing_evidence'])
                                for t in findings['themes'] for v in t['verification_requests']})})


def verify_revision_changed(previous, current, review):
    if semantic_findings_hash(previous) == semantic_findings_hash(current):
        raise ContractError('RESEARCH_REVISION_UNCHANGED')
    selected = {s['option_id'] for s in current.statements}
    required = {o.option_id for d in review.decisions if d.decision == 'repair' for o in d.objections}
    if not required <= selected:
        raise ContractError('RESEARCH_REVISION_UNRESOLVED')
