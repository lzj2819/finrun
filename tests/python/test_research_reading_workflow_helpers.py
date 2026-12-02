from finrun_tools.history_metrics import digest
from finrun_agent.research_v28.reviewer import FAIRNESS_SOURCE_VERSION, review_request_hash

def source_for(session, request, *, node_refs=None, tool_refs=None, step='r_reviewer_1', model_ref='a'*64):
    refs = node_refs or {'planner': 'b'*64, 'analyst': 'c'*64}
    tools = tool_refs or {}
    context = {'schema_version': FAIRNESS_SOURCE_VERSION, 'binding': session.context.binding.model_dump(mode='json'),
               'model_step': step, 'request': request, 'node_refs': refs, 'tool_refs': tools}
    return {'context': context, 'context_ref': digest(context), 'model_step': step, 'model_ref': model_ref,
            'operation_id': 'o_controlled', 'attempt_id': 'a_controlled',
            'input_hash': review_request_hash(session.context.binding, request, refs, tools)}

