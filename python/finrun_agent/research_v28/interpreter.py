"""Interpreter era 3.2: select program-owned relations, never numeric prose.

The model chooses relation IDs and optional hypotheses. The deterministic
catalog owns statement bindings, values, comparison direction, period labels and
observation text. Legacy 3.1 documents retain a separate read/replay validator.
"""
from __future__ import annotations

from decimal import Decimal, localcontext
from itertools import combinations
import re

from . import PROMPT_VERSION
from .contracts import (Interpretation, InterpretationSelection, InterpretationSource,
                        LegacyInterpretation, LegacyInterpretationSelection)
from .feedback import ContractError, issue, parse
from .formatting import format_fact
from ..model import AgentError
from ..research_validation import document_hash

INTERPRET_SOURCE_VERSION = 'research-interpret-source.1.0'
CAUSAL_MARKERS = ('因为', '由于', '导致', '因此', '原因是', '从而', '造成', '说明', '反映出', '意味着')
LEGACY_TASK = ('对已有获准结论做联合解读。每条解读必须引用至少两条结论（statement_ids），'
               'observation 只描述这些结论共同呈现的数值关系或对照（不得使用因果断言措辞），'
               '因果性解释只能写入 hypothesis（将始终以"假设（待核实）"呈现，不构成结论）。'
               '最多6条；不发明数值、不引入未列出的结论、不做预测。')
CURRENT_TASK = ('从 interpretation_contract.relations 选择最有研究价值的 relation_id，优先选择可明确核对的差额或短期债务，避免重复列数。'
                '每个 relation 的 statement_ids、数值、期间、比较方向和 observation 均由程序生成，不得改写。'
                '只能在 hypothesis 中提出需进一步核实的因果假设；假设不得包含数字或URL，不构成研究结论。')


def _findings_dict(findings):
    return findings.model_dump(mode='json') if hasattr(findings, 'model_dump') else findings


def _statement_rows(findings):
    rows = [{'statement_id': s['statement_id'], 'question_id': s['question_id'],
             'predicate': s['predicate'], 'text': s['text']} for s in findings['statements']]
    for question in findings['question_results']:
        rows.append({'statement_id': question['question_id'], 'question_id': question['question_id'],
                     'predicate': 'question_' + question['status'], 'text': question['text']})
    return rows


def _relation(kind, statements, observation):
    ids = [s['statement_id'] for s in statements]
    if len(ids) < 2 or len(set(ids)) != len(ids) or not 8 <= len(observation) <= 300:
        return None
    core = {'kind': kind, 'statement_ids': ids, 'observation': observation}
    return {'relation_id': 'rel_' + document_hash(core)[:20], **core}


def _question_profile(statements):
    text = '；'.join(s['text'].strip().rstrip('。；') for s in statements) + '。'
    return _relation('question_profile', statements, text)


def _growth_order(left_statement, right_statement, facts):
    if len(left_statement['fact_ids']) != 1 or len(right_statement['fact_ids']) != 1:
        return None
    left = facts[left_statement['fact_ids'][0]]
    right = facts[right_statement['fact_ids'][0]]
    left_metric = left['metric_ref'].split(':', 1)[1]
    right_metric = right['metric_ref'].split(':', 1)[1]
    if not left_metric.endswith('_ttm_yoy') or not right_metric.endswith('_ttm_yoy'):
        return None
    if left['state'] != 'available' or right['state'] != 'available':
        return None
    if (left['period_end'], left['unit'], left['currency']) != (right['period_end'], right['unit'], right['currency']):
        return None
    a, b = Decimal(left['value_decimal']), Decimal(right['value_decimal'])
    if min(a, b) <= -1:
        return None
    direction = '高于' if a > b else '低于' if a < b else '等于'
    lf, rf = format_fact(left), format_fact(right)
    la, lb = lf['label'].replace(' TTM', ''), rf['label'].replace(' TTM', '')
    text = ('截至' + left['period_end'] + '的最近12个月，' + la + '为' + lf['text'] + '，' + lb + '为' + rf['text']
            + '；' + la + '增速' + direction + lb + '。')
    return _relation('growth_order', [left_statement, right_statement], text)


def _financial_checks(statements, facts):
    """Only join single-fact reviewed statements at the latest report date."""
    latest = max((f['period_end'] for f in facts.values()), default=None)
    candidates = {}
    for statement in statements.values():
        if len(statement['fact_ids']) != 1:
            continue
        fact = facts[statement['fact_ids'][0]]
        key = fact['metric_ref'].split(':', 1)[1]
        if (fact['state'] == 'available' and fact['period_end'] == latest
                and fact['metric_ref'] == latest + ':' + key
                and fact['formula_id'] == 'history-metrics.1.0:' + key
                and fact['unit'] == 'native_currency_unit' and fact['currency']):
            candidates.setdefault(key, (statement, fact))

    for kind, keys in (
        ('rolling_cash_gap', ('operating_cash_flow_ttm', 'net_profit_ttm')),
        ('near_term_debt', ('monetary_funds', 'short_term_borrowings', 'noncurrent_liabilities_due_one_year')),
        ('profit_attribution', ('net_profit_ttm', 'parent_net_profit_ttm')),
    ):
        if not all(k in candidates for k in keys):
            continue
        sources, values = zip(*(candidates[k] for k in keys))
        if len({v['currency'] for v in values}) != 1:
            continue
        with localcontext() as ctx:
            ctx.prec = 300
            amounts = [Decimal(v['value_decimal']) for v in values]
            if kind == 'near_term_debt' and (min(amounts) < 0 or sum(amounts[1:]) <= 0):
                continue
            gap = amounts[0] - sum(amounts[1:])
            if kind == 'profit_attribution' and gap == 0:
                continue
            difference = format_fact({**values[0], 'value_decimal': str(gap)})['text']
            a, b, *rest = [format_fact(v)['text'] for v in values]
            if kind == 'rolling_cash_gap':
                text = (f'截至{latest}的最近12个月，经营现金流净额为{a}，合并净利润为{b}。'
                        f'前者减后者为{difference}。这一差额使用滚动期间，核查累计差额须另看同期调节表。')
            elif kind == 'near_term_debt':
                text = (f'{latest}期末货币资金为{a}，短期借款为{b}，一年内到期的非流动负债为{rest[0]}。'
                        f'货币资金减上述两项负债为{difference}。还需核对受限资金、其他到期债务和续贷安排。')
            else:
                text = (f'截至{latest}的最近12个月，合并净利润为{a}，归母净利润为{b}，'
                        f'前者减后者为{difference}。核对少数股东损益时应使用同一期间。')
        relation = _relation(kind, sources, text)
        if relation:
            yield relation


def _relations(findings):
    statements = {s['statement_id']: s for s in findings['statements']}
    facts = {f['fact_id']: f for f in findings['facts']}
    result = list(_financial_checks(statements, facts))
    for question in findings['question_results']:
        selected = [statements[sid] for sid in question['statement_ids']]
        if len(selected) >= 2:
            relation = _question_profile(selected)
            if relation is not None:
                result.append(relation)
        for left, right in combinations(selected, 2):
            relation = _growth_order(left, right, facts)
            if relation is not None:
                result.append(relation)
    # A defensive content guard keeps duplicate program candidates out of the
    # model catalog even if a future question profile gains another renderer.
    unique = {}
    for relation in result:
        unique.setdefault(relation['relation_id'], relation)
    return list(unique.values())


def _contract(findings, *, legacy=False):
    findings = _findings_dict(findings)
    rows = _statement_rows(findings)
    core = {'schema_version': 'research-interpret-contract.1' if legacy else 'research-interpret-contract.2',
            'findings_hash': document_hash(findings),
            'statement_order': [row['statement_id'] for row in rows],
            'statements': rows,
            'task': LEGACY_TASK if legacy else CURRENT_TASK}
    if not legacy:
        relations = _relations(findings)
        core.update(relation_order=[r['relation_id'] for r in relations], relations=relations)
    return {**core, 'catalog_hash': document_hash(core)}


def interpretation_contract_for(findings):
    """Current model-facing catalog; all rendered observations are precomputed."""
    return _contract(findings)


def _normalize_hypothesis(text):
    if text is None:
        return None
    for prefix in ('假设（待核实）：', '假设（待核实）:', '假设(待核实)：', '假设(待核实):',
                   '假设（待核实）', '假设：', '假设:', '假设'):
        if text.startswith(prefix):
            return text[len(prefix):].strip() or None
    return text


def _legacy_grounding_issues(selection, contract):
    issues = []
    allowed = set(contract['statement_order'])
    seen = set()
    for index, item in enumerate(selection.items):
        path = f'/items/{index}'
        ids = item.statement_ids
        if len(set(ids)) != len(ids):
            issues.append(issue('RESEARCH_INTERPRET_REJECTED', path + '/statement_ids',
                                action='cite_distinct_statements'))
            continue
        unknown = sorted(set(ids) - allowed)
        if unknown:
            issues.append(issue('RESEARCH_INTERPRET_REJECTED', path + '/statement_ids',
                                allowed=sorted(allowed)[:12], allowed_limit=12,
                                action='cite_listed_statements'))
            continue
        signature = document_hash(sorted(ids))
        if signature in seen:
            issues.append(issue('RESEARCH_INTERPRET_REJECTED', path + '/statement_ids',
                                action='interpret_new_combinations'))
            continue
        seen.add(signature)
        if any(marker in item.observation for marker in CAUSAL_MARKERS):
            issues.append(issue('RESEARCH_INTERPRET_REJECTED', path + '/observation',
                                allowed=['数值关系', '对照', '差异方向'],
                                action='move_causality_to_hypothesis'))
    return issues


def _compile_selection(selection, contract):
    relations = {r['relation_id']: r for r in contract['relations']}
    items, issues, seen = [], [], set()
    for index, choice in enumerate(selection.items):
        path = f'/items/{index}'
        relation = relations.get(choice.relation_id)
        if relation is None:
            issues.append(issue('RESEARCH_INTERPRET_REJECTED', path + '/relation_id',
                                allowed=contract['relation_order'][:12], allowed_limit=12,
                                action='select_listed_relation'))
            continue
        if choice.relation_id in seen:
            issues.append(issue('RESEARCH_INTERPRET_REJECTED', path + '/relation_id',
                                action='select_distinct_relations'))
            continue
        seen.add(choice.relation_id)
        hypothesis = _normalize_hypothesis(choice.hypothesis)
        if hypothesis is not None and (re.search(r'[0-9０-９]', hypothesis)
                                       or re.search(r'https?://|www\.', hypothesis, re.IGNORECASE)):
            issues.append(issue('RESEARCH_INTERPRET_REJECTED', path + '/hypothesis',
                                action='hypothesis_without_numbers_or_urls'))
            continue
        items.append({'relation_id': choice.relation_id,
                      'statement_ids': list(relation['statement_ids']),
                      'observation': relation['observation'], 'hypothesis': hypothesis,
                      'item_id': 'i_' + document_hash({'relation_id': choice.relation_id})[:12]})
    return items, issues


def compile_interpretations(value, session, plan, findings, source):
    from .compiler import validate_findings
    findings = validate_findings(findings, session, plan)
    contract = interpretation_contract_for(findings)
    try:
        if not isinstance(source, dict) or set(source) != {'context', 'context_ref', 'operation_id', 'attempt_id', 'model_ref', 'input_hash', 'model_step'}:
            raise ValueError()
        context = source['context']
        if set(context) != {'schema_version', 'binding', 'model_step', 'request', 'node_refs', 'tool_refs'}:
            raise ValueError()
        from .reviewer import review_request_hash
        if (context['schema_version'] != INTERPRET_SOURCE_VERSION
                or context['binding'] != session.context.binding.model_dump(mode='json')
                or set(context['node_refs']) != {'planner', 'analyst', 'reviewer'}
                or source['model_step'] != context['model_step']
                or not re.fullmatch(r'r_interpreter_[12]', source['model_step'])
                or source['input_hash'] != review_request_hash(session.context.binding, context['request'],
                                                               context['node_refs'], context['tool_refs'])):
            raise ValueError()
        from finrun_tools.history import strict_json
        data = strict_json(context['request']['messages'][1]['content'].split('INPUT_DATA\n', 1)[1].split('\nOUTPUT_SCHEMA\n', 1)[0].encode('utf-8'))
        if (data.get('interpretation_contract') != contract
                or data.get('contract', {}).get('prompt_version') != PROMPT_VERSION
                or data.get('contract', {}).get('node') != 'interpreter'
                or data['contract'].get('repair') is not (source['model_step'] == 'r_interpreter_2')
                or ('REPAIR_DATA' in data) != (source['model_step'] == 'r_interpreter_2')):
            raise ValueError()
        provenance = InterpretationSource.model_validate({k: source[k] for k in ('context_ref', 'operation_id', 'attempt_id', 'model_ref', 'input_hash', 'model_step')}
            | {'selection_hash': '0' * 64, 'node_refs': context['node_refs'], 'tool_refs': context['tool_refs']})
    except (KeyError, ValueError, TypeError, IndexError, AttributeError):
        raise AgentError('RESEARCH_MODEL_CONTEXT_MISMATCH') from None
    selection = parse(InterpretationSelection, value)
    items, issues = _compile_selection(selection, contract)
    if issues:
        raise ContractError(issues[0]['code'], issues=issues)
    compiled = Interpretation(schema_version='research-interpret.2', binding=session.context.binding,
        findings_hash=contract['findings_hash'], items=items,
        source=provenance.model_copy(update={'selection_hash': document_hash({'items': items})}))
    return validate_interpretation(compiled, session, plan, findings)


def _validate_legacy(value, session, plan, findings):
    interpretation = parse(LegacyInterpretation, value)
    contract = _contract(findings, legacy=True)
    if interpretation.binding != session.context.binding:
        raise ContractError('RESEARCH_BINDING_MISMATCH', '/binding')
    if interpretation.findings_hash != contract['findings_hash']:
        raise ContractError('RESEARCH_FINDINGS_HASH_MISMATCH', '/findings_hash')
    selection = LegacyInterpretationSelection.model_validate(
        {'schema_version': 'research-interpret-selection.1',
         'items': [{'statement_ids': item.statement_ids, 'observation': item.observation,
                    'hypothesis': item.hypothesis} for item in interpretation.items]})
    issues = _legacy_grounding_issues(selection, contract)
    if issues:
        raise ContractError(issues[0]['code'], issues=issues)
    return interpretation


def validate_interpretation(value, session, plan, findings):
    """Replay legacy .1 read-only; fully rebuild current .2 relation bindings."""
    from .compiler import validate_findings
    findings = validate_findings(findings, session, plan)
    schema = value.schema_version if hasattr(value, 'schema_version') else value.get('schema_version')
    if schema == 'research-interpret.1':
        return _validate_legacy(value, session, plan, findings)
    interpretation = parse(Interpretation, value)
    contract = interpretation_contract_for(findings)
    if interpretation.binding != session.context.binding:
        raise ContractError('RESEARCH_BINDING_MISMATCH', '/binding')
    if interpretation.findings_hash != contract['findings_hash']:
        raise ContractError('RESEARCH_FINDINGS_HASH_MISMATCH', '/findings_hash')
    selection = InterpretationSelection.model_validate(
        {'schema_version': 'research-interpret-selection.2',
         'items': [{'relation_id': item.relation_id, 'hypothesis': item.hypothesis}
                   for item in interpretation.items]})
    items, issues = _compile_selection(selection, contract)
    if issues:
        raise ContractError(issues[0]['code'], issues=issues)
    actual = [item.model_dump(mode='json') for item in interpretation.items]
    if actual != items:
        raise ContractError('RESEARCH_INTERPRET_REJECTED',
                            issues=[issue('RESEARCH_INTERPRET_REJECTED', '/items', action='use_program_relation_binding')])
    if interpretation.source.selection_hash != document_hash({'items': actual}):
        raise ContractError('RESEARCH_INTERPRET_REJECTED',
                            issues=[issue('RESEARCH_INTERPRET_REJECTED', '/source/selection_hash', action='preserve_compiled_selection')])
    return interpretation
