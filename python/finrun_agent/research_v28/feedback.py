"""Finite diagnostic vocabulary, trusted paths/IDs and bounded model feedback."""
from pydantic import BaseModel, ValidationError
from collections import Counter
from ..model import AgentError, canonical, strict_object
from ..research_validation import document_hash
from .capacity import RESPONSE_BYTES

CODES = frozenset({'RESEARCH_PROFILE_INCOMPLETE','RESEARCH_SLOT_MISMATCH','RESEARCH_RELATION_INVALID','RESEARCH_READING_MISMATCH','RESEARCH_REVIEW_GROUNDING','RESEARCH_REVIEW_CONTRACT_MISMATCH','RESEARCH_REVISION_UNCHANGED','RESEARCH_REVISION_UNRESOLVED','RESEARCH_OPTION_UNKNOWN','RESEARCH_OPTION_DUPLICATE','RESEARCH_GOAL_PREDICATE_MISMATCH','RESEARCH_METRIC_REF_FORMAT','RESEARCH_METRIC_REF_UNKNOWN','RESEARCH_METRIC_UNKNOWN','RESEARCH_QUESTION_UNKNOWN','RESEARCH_TOOL_REFERENCE_LIMIT','RESEARCH_TOOL_METRIC_SCOPE','RESEARCH_TOOL_TOPIC_MISMATCH','RESEARCH_DUPLICATE_TOOL_INTENT','RESEARCH_STOP_CONDITION','RESEARCH_DUPLICATE_REFERENCE','RESEARCH_NODE_SCHEMA','RESEARCH_BINDING_MISMATCH','RESEARCH_PLAN_HASH_MISMATCH','RESEARCH_CATALOG_MISMATCH','RESEARCH_DUPLICATE_ID','RESEARCH_REFERENCE_UNKNOWN','RESEARCH_PREDICATE_INVALID','RESEARCH_SCOPE_UNPLANNED','RESEARCH_COVERAGE_INCOMPLETE','RESEARCH_COVERAGE_STATUS','RESEARCH_COMPILED_MISMATCH','RESEARCH_REVIEW_INCOMPLETE','RESEARCH_REVIEW_CONTRADICTION','RESEARCH_FINDINGS_HASH_MISMATCH','RESEARCH_REQUEST_LIMIT','RESEARCH_REVIEW_REVISION','RESEARCH_INTERPRET_REJECTED','RESEARCH_MODEL_TRUNCATED','RESEARCH_MODEL_SHAPE','RESEARCH_NODE_REJECTED','RESEARCH_TOTAL_STATEMENT_LIMIT'})

def issue(code, path='/document', *, target=None, allowed=None, actual=None, maximum=None, allowed_limit=16, action='repair_selection', related_path=None):
    assert code in CODES
    value = {'code':code, 'path':path, 'action':action}
    if target is not None: value['target_id'] = target
    if allowed is not None: value.update(allowed=allowed[:allowed_limit],allowed_count=len(allowed),allowed_truncated=len(allowed)>allowed_limit)
    if actual is not None: value['actual'] = actual
    if maximum is not None: value['maximum'] = maximum
    if related_path is not None: value['related_path'] = related_path
    return value

def report(issues, stage='semantic', blocked_checks=(), coverage=()):
    result = {'schema_version':'research-validation.2.8','stage':stage,'issues':issues,'total_count':len(issues),'blocked_checks':list(blocked_checks),
              'issue_counts':dict(sorted(Counter(i['code'] for i in issues).items())), 'coverage':list(coverage)}
    return {**result, 'report_ref':document_hash(result)}

def feedback_page(full, offset=0):
    value = {'schema_version':'research-feedback.2.8','stage':full['stage'],'issues':[],
             'offset':offset,'returned_count':0,'total_count':full['total_count'],
             'truncated':True,'report_ref':full['report_ref'],
             'blocked_checks':full.get('blocked_checks',[]), 'issue_counts':full.get('issue_counts',{}),
             'coverage':full.get('coverage',[])}
    for item in full['issues'][offset:offset+32]:
        candidate = {**value, 'issues': [*value['issues'], item]}
        if len(canonical(candidate)) > 16*1024-128:
            break
        value['issues'].append(item)
    value.update(returned_count=len(value['issues']), truncated=offset+len(value['issues'])<full['total_count'])
    if len(canonical(value))>16*1024:
        raise ValueError('Fixed feedback coverage exceeded bounded capacity')
    return value

class ContractError(AgentError):
    def __init__(self, code, path='/document', allowed=None, *, issues=None, stage='semantic', blocked_checks=(), repair_context=None, coverage=()):
        super().__init__(code if code in CODES else 'RESEARCH_NODE_REJECTED')
        self.validation_report = report(issues or [issue(self.code, path, allowed=allowed)], stage, blocked_checks, coverage)
        self.feedback = feedback_page(self.validation_report)
        self.repair_context = repair_context

def reject(code, path='/document', allowed=None):
    raise ContractError(code, path, allowed)

def parse(model, value):
    try:
        if isinstance(value, BaseModel): value=value.model_dump(mode='json')
        elif isinstance(value,str): value=strict_object(value,max_bytes=RESPONSE_BYTES)
        if len(canonical(value))>RESPONSE_BYTES: reject('RESEARCH_NODE_SCHEMA')
        return model.model_validate(value)
    except ContractError: raise
    except ValidationError as exc:
        # Loc strings are whitelisted schema field names; arbitrary extra keys
        # and rejected values must not be echoed into future model requests.
        fields = set()
        def names(cls):
            fields.update(cls.model_fields)
        from . import contracts
        for cls in vars(contracts).values():
            if isinstance(cls,type) and issubclass(cls,BaseModel): names(cls)
        schema=model.model_json_schema()
        def expected_values(location):
            node=schema
            for segment in location:
                while '$ref' in node:
                    node=schema.get('$defs',{}).get(node['$ref'].split('/')[-1],{})
                node=node.get('items',{}) if type(segment) is int else node.get('properties',{}).get(segment,{})
            while '$ref' in node: node=schema.get('$defs',{}).get(node['$ref'].split('/')[-1],{})
            return node.get('enum',[node['const']] if 'const' in node else [])
        issues=[]
        for e in exc.errors(include_input=False,include_context=True):
            path='/'+'/'.join(str(x) if type(x) is int and 0<=x<=1024 else x if isinstance(x,str) and x in fields else 'document' for x in e['loc'])
            ctx=e.get('ctx',{}); counts={}
            for source,dest in [('actual_length','actual'),('max_length','maximum')]:
                if type(ctx.get(source)) is int: counts[dest]=ctx[source]
            allowed=expected_values(e['loc'])
            issues.append(issue('RESEARCH_NODE_SCHEMA',path,allowed=allowed or None,**counts))
        raise ContractError('RESEARCH_NODE_SCHEMA',issues=issues,stage='schema') from None
    except (AgentError,ValueError,TypeError,RecursionError):
        raise ContractError('RESEARCH_NODE_SCHEMA',stage='schema') from None
