"""Bounded review targets, grounded objections, and program-owned applicability."""
import json
import re
from . import PROMPT_VERSION
from .contracts import (FairnessSelection, Review, ReviewDecision, ReviewObjection,
                        ReviewSelection, ReviewSource, ReviewerRepairContext)
from .catalog import catalog_for
from .feedback import ContractError, issue, parse
from ..model import canonical
from ..research_validation import document_hash
from ..model import AgentError

CHECK_ORDER = ('formula_period', 'comparability', 'evidence_support', 'limitations',
               'no_hypothesis', 'coverage', 'rendering')
CHECK_CODES = {'pass': 0, 'fail': 1, 'not_applicable': 2}
REASON_CHECKS = {
    'coverage_missing': {'coverage'}, 'selection_bias': {'coverage'},
    'unsupported_statement': {'evidence_support', 'limitations'},
    'wrong_scope': {'formula_period', 'comparability'},
    'rendering_mismatch': {'rendering'}, 'hypothesis_forbidden': {'no_hypothesis'},
}

# Era 3.x (附J 方向 1, ADR-0031): the model-facing grammar is the fairness
# contract. The compiled research-review.2.8 shape is unchanged — every
# mechanical check is synthesized here, and the legacy grammar below stays as
# the replay/compat path for 2.8-era artifacts.
FAIRNESS_REVIEW = PROMPT_VERSION.startswith('research-nodes.3')
FAIRNESS_SOURCE_VERSION = 'research-review-source.3.0'


def model_review_contract(contract):
    return {k: v for k, v in contract.items() if k not in {'binding', 'findings_hash', 'catalog_hash'}}


def model_findings(findings):
    return findings.model_dump(mode='json', exclude={'selection', 'binding', 'plan_hash', 'catalog_hash'})


def review_request_hash(binding, request, node_refs, tool_refs):
    return document_hash({'snapshot_hash': binding.input_hash, 'request': request,
                          'node_refs': node_refs, 'tool_refs': tool_refs})


def compile_review(value, session, plan, findings, source):
    """Bind only to Go's persisted dispatch context, before parsing model choices."""
    from .compiler import validate_findings
    findings = validate_findings(findings, session, plan)
    contract = review_contract_for(findings, catalog_for(plan, session))
    try:
        if not isinstance(source, dict) or set(source) != {'context', 'context_ref', 'operation_id', 'attempt_id', 'model_ref', 'input_hash', 'model_step'}:
            raise ValueError()
        context = source['context']
        if set(context) != {'schema_version', 'binding', 'model_step', 'request', 'node_refs', 'tool_refs'}:
            raise ValueError()
        if (context['schema_version'] != 'research-review-source.2.8'
                or context['binding'] != session.context.binding.model_dump(mode='json')
                or set(context['node_refs']) != {'planner', 'analyst'}
                or source['model_step'] != context['model_step']
                or not re.fullmatch(r'r_reviewer_[1-3]', source['model_step'])
                or source['input_hash'] != review_request_hash(session.context.binding, context['request'], context['node_refs'], context['tool_refs'])):
            raise ValueError()
        from finrun_tools.history import strict_json
        data = strict_json(context['request']['messages'][1]['content'].split('INPUT_DATA\n', 1)[1].split('\nOUTPUT_SCHEMA\n', 1)[0].encode('utf-8'))
        if data['review_contract'] != model_review_contract(contract) or data['compiled_findings'] != model_findings(findings):
            raise ValueError()
        provenance = ReviewSource.model_validate({k: source[k] for k in ('context_ref', 'operation_id', 'attempt_id', 'model_ref', 'input_hash', 'model_step')}
            | {'selection_hash': '0' * 64, 'node_refs': context['node_refs'], 'tool_refs': context['tool_refs']})
    except (KeyError, ValueError, TypeError, IndexError, AttributeError):
        raise AgentError('RESEARCH_MODEL_CONTEXT_MISMATCH') from None
    selection = parse(ReviewSelection, value)
    provenance = provenance.model_copy(update={'selection_hash': document_hash(selection)})
    decisions = selection.decisions
    status = 'stop' if any(d.decision == 'stop' for d in decisions) else 'revise' if any(d.decision == 'repair' for d in decisions) else 'pass'
    compiled = Review(schema_version='research-review.2.8', binding=session.context.binding,
        findings_hash=contract['findings_hash'], review_contract_hash=contract['catalog_hash'],
        status=status, decisions=decisions, source=provenance)
    return validate_review(compiled, session, plan, findings)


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
                      or (not is_statement and target['goal_code'] == 'cross_period_order')
                      or catalog['answer_contracts'][qid]['goal_code'] in ('growth_direction_pair', 'cashflow_profit_relation'))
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
            **({'relation':target['relation']} if 'relation' in target else {}),
            **({'statement_ids': statement_ids} if not is_statement else {}),
            'allowed_checks': {'comparability': ['pass', 'fail'] if comparison else ['not_applicable']},
            'coverage_proof': {'required_fact_ids': sorted(required), 'analysed_fact_ids': sorted(analysed),
                               'blocked_fact_ids': sorted(blocked), 'missing_fact_ids': sorted(required - analysed - blocked)},
            'data_limitations': [fid for fid in sorted(required) if fid in blocked or catalog['facts'][fid]['state'] == 'unknown'],
            'allowed_addition_option_ids': [] if is_statement else [oid for oid in catalog['answer_contracts'][qid]['allowed_option_ids'] if oid not in selected],
        }
    core = {'schema_version': 'research-review-contract.2.8',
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
    value = {'schema_version': 'research-review-repair-context.2.8', 'structure_valid': True,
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
    if (review.source.selection_hash != document_hash({'decisions': [d.model_dump(mode='json') for d in review.decisions]})
            or set(review.source.node_refs) != {'planner', 'analyst'}
            or not re.fullmatch(r'r_reviewer_[1-3]', review.source.model_step)):
        raise AgentError('RESEARCH_MODEL_CONTEXT_MISMATCH')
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


def fairness_contract_for(findings, catalog):
    """The era-3.0 model-facing view: per question, the selected legal subset,
    the addable legal options, and the coverage proof — nothing else. The
    seven-check grammar, compiled findings and semantic catalogs are gone:
    they were mechanical, and the compiler now answers them."""
    contract = review_contract_for(findings, catalog)
    findings = findings.model_dump(mode='json') if hasattr(findings, 'model_dump') else findings
    selected_by_question = {}
    for statement in findings['statements']:
        bucket = selected_by_question.setdefault(statement['question_id'], [])
        if statement['option_id'] not in bucket:
            bucket.append(statement['option_id'])

    def option_view(option_id):
        option = catalog['options'][option_id]
        from .rendering import render_statement
        return {'option_id': option_id,
                'text': render_statement(option['predicate'], catalog['scopes'][option['scope_id']], catalog),
                'predicate': option['predicate'], 'fact_ids': sorted(option['fact_ids']),
                'coverage_role': option['coverage_role']}

    questions = []
    for tid in contract['target_order']:
        target = contract['targets'][tid]
        if target['target_kind'] != 'question':
            continue
        questions.append({
            'question_id': tid, 'goal_code': target['goal_code'],
            'selected_options': [option_view(oid) for oid in selected_by_question.get(tid, [])],
            'addable_options': [option_view(oid) for oid in target['allowed_addition_option_ids']],
            'coverage_proof': target['coverage_proof']})
    return {'schema_version': 'research-fairness-contract.1',
            'findings_hash': contract['findings_hash'], 'catalog_hash': contract['catalog_hash'],
            'question_order': [q['question_id'] for q in questions], 'questions': questions,
            'judgment': '每个问题的已选选项是全部合法选项的一个子集（机械检查已由程序保证全部通过）。'
                        '你唯一的判断：该子集对读者是否最不误导。若删除某个仍合法、仍可选的选项会使呈现'
                        '失衡（例如只保留有利方向、隐藏对照期结论），verdict=add_option 并精确给出该选项；'
                        '否则 verdict=accept。不发明选项、不输出理由文本、不判断选项之外的问题。'}


def compile_fairness_review(value, session, plan, findings, source):
    """Era-3.0 compile: parse the closed fairness verdicts, synthesize every
    mechanical check programmatically, emit the unchanged compiled review
    shape, then admit through the legacy validate_review as the safety net."""
    from .compiler import validate_findings
    findings = validate_findings(findings, session, plan)
    catalog = catalog_for(plan, session)
    contract = review_contract_for(findings, catalog)
    fairness = fairness_contract_for(findings, catalog)
    try:
        if not isinstance(source, dict) or set(source) != {'context', 'context_ref', 'operation_id', 'attempt_id', 'model_ref', 'input_hash', 'model_step'}:
            raise ValueError()
        context = source['context']
        if set(context) != {'schema_version', 'binding', 'model_step', 'request', 'node_refs', 'tool_refs'}:
            raise ValueError()
        if (context['schema_version'] != FAIRNESS_SOURCE_VERSION
                or context['binding'] != session.context.binding.model_dump(mode='json')
                or set(context['node_refs']) != {'planner', 'analyst'}
                or source['model_step'] != context['model_step']
                or not re.fullmatch(r'r_reviewer_[1-3]', source['model_step'])
                or source['input_hash'] != review_request_hash(session.context.binding, context['request'], context['node_refs'], context['tool_refs'])):
            raise ValueError()
        from finrun_tools.history import strict_json
        data = strict_json(context['request']['messages'][1]['content'].split('INPUT_DATA\n', 1)[1].split('\nOUTPUT_SCHEMA\n', 1)[0].encode('utf-8'))
        if (data.get('fairness_contract') != fairness
                or data.get('contract', {}).get('prompt_version') != PROMPT_VERSION
                or data.get('contract', {}).get('node') != 'reviewer'):
            raise ValueError()
        provenance = ReviewSource.model_validate({k: source[k] for k in ('context_ref', 'operation_id', 'attempt_id', 'model_ref', 'input_hash', 'model_step')}
            | {'selection_hash': '0' * 64, 'node_refs': context['node_refs'], 'tool_refs': context['tool_refs']})
    except (KeyError, ValueError, TypeError, IndexError, AttributeError):
        raise AgentError('RESEARCH_MODEL_CONTEXT_MISMATCH') from None
    selection = parse(FairnessSelection, value)
    issues = []

    def error(code, path, **kwargs):
        issues.append(issue(code, path, **kwargs))

    adds = {}
    for index, verdict in enumerate(selection.verdicts):
        path = f'/verdicts/{index}'
        if verdict.question_id not in fairness['question_order']:
            error('RESEARCH_QUESTION_UNKNOWN', path + '/question_id', allowed=fairness['question_order'])
            continue
        if verdict.question_id in adds:
            error('RESEARCH_DUPLICATE_ID', path + '/question_id', target=verdict.question_id)
            continue
        if verdict.verdict == 'add_option':
            allowed = contract['targets'][verdict.question_id]['allowed_addition_option_ids']
            if verdict.add_option_id not in allowed:
                error('RESEARCH_REVIEW_GROUNDING', path + '/add_option_id', allowed=allowed,
                      action='select_addable_option', related_path='/fairness_contract/questions/' + verdict.question_id)
                continue
        adds[verdict.question_id] = verdict.add_option_id if verdict.verdict == 'add_option' else None
    missing = [qid for qid in fairness['question_order'] if qid not in adds]
    if missing:
        error('RESEARCH_REVIEW_INCOMPLETE', '/verdicts', actual=len(missing), allowed=missing)
    if issues:
        raise ContractError(issues[0]['code'], issues=issues)
    decisions = []
    for tid in contract['target_order']:
        target = contract['targets'][tid]
        comparability = 'pass' if target['allowed_checks']['comparability'] == ['pass', 'fail'] else 'not_applicable'
        add_option = adds.get(tid) if target['target_kind'] == 'question' else None
        if add_option is None:
            # Program-synthesized mechanical result: the compiler already
            # guarantees every check; the model's accept adds no claim.
            decisions.append(ReviewDecision(target_id=tid, decision='accept', formula_period='pass',
                comparability=comparability, evidence_support='pass', limitations='pass',
                no_hypothesis='pass', coverage='pass', rendering='pass', reason_code='verified', objections=[]))
        else:
            option = contract['addition_options'][add_option]
            decisions.append(ReviewDecision(target_id=tid, decision='repair', formula_period='pass',
                comparability=comparability, evidence_support='pass', limitations='pass',
                no_hypothesis='pass', coverage='fail', rendering='pass', reason_code='selection_bias',
                objections=[ReviewObjection(kind='selection_bias', check='coverage',
                    fact_ids=sorted(option['fact_ids']), statement_ids=[], action='add_option', option_id=add_option)]))
    status = 'revise' if any(decision.decision == 'repair' for decision in decisions) else 'pass'
    compiled = Review(schema_version='research-review.2.8', binding=session.context.binding,
        findings_hash=contract['findings_hash'], review_contract_hash=contract['catalog_hash'],
        status=status, decisions=decisions,
        source=provenance.model_copy(update={'selection_hash': document_hash(
            {'decisions': [decision.model_dump(mode='json') for decision in decisions]})}))
    return validate_review(compiled, session, plan, findings)


def compile_model_review(value, session, plan, findings, source):
    """Era dispatch for raw model review output (validation.py entry point)."""
    if FAIRNESS_REVIEW:
        return compile_fairness_review(value, session, plan, findings, source)
    return compile_review(value, session, plan, findings, source)


def semantic_findings_hash(findings):
    """Ignore IDs, ordering and theme placement; preserve selected question-bound meaning."""
    findings = findings.model_dump(mode='json') if hasattr(findings, 'model_dump') else findings
    return document_hash({'binding': findings['binding'], 'plan_hash': findings['plan_hash'],
        'options': sorted({s['option_id'] for s in findings['statements']}),
        'relations': sorted(document_hash(s['relation']) for s in findings['statements'] if 'relation' in s),
        'verification': sorted({(v['question_id'], v['scope_id'], v['missing_evidence'])
                                for t in findings['themes'] for v in t['verification_requests']})})


def verify_revision_changed(previous, current, review):
    if semantic_findings_hash(previous) == semantic_findings_hash(current):
        raise ContractError('RESEARCH_REVISION_UNCHANGED')
    selected = {s['option_id'] for s in current.statements}
    required = {o.option_id for d in review.decisions if d.decision == 'repair' for o in d.objections}
    if not required <= selected:
        raise ContractError('RESEARCH_REVISION_UNRESOLVED')
