"""Pure Agent-side preparation/replay checks for fixed research tools.

Go must provide the authorized frozen input and execute prepared requests in a
registered, network-disabled tool image. This module sends nothing itself.
"""
from __future__ import annotations

from dataclasses import dataclass

from finrun_tools.research import FrozenResearchData, ResearchToolError, PROTOCOL, MAX_INPUT_BYTES, execute_request
from finrun_tools.history_metrics import canonical

from .research_validation import ResearchContext, validate_plan


@dataclass(frozen=True, repr=False)
class ResearchToolSession:
    _data: FrozenResearchData
    context: ResearchContext

    @classmethod
    def from_snapshot(cls, analysis_input: dict, *, snapshot_id: str, input_hash: str):
        data = FrozenResearchData.create(analysis_input, snapshot_id=snapshot_id, input_hash=input_hash)
        context = ResearchContext.from_evidence(data.evidence(), **data.binding)
        return cls(data, context)

    def prepare_requests(self, plan) -> list[dict]:
        plan = validate_plan(plan, self.context)
        prepared = []
        # Validate the entire plan before returning any dispatchable request.
        for intent in plan.tool_intents:
            arguments = {'period_ids': list(intent.period_ids), 'metric_refs': list(intent.metric_refs)}
            self._data.validate_arguments(intent.tool, arguments)
            prepared.append({'schema_version': PROTOCOL, 'tool_name': intent.tool, 'call_id': intent.intent_id,
                             'binding': self._data.binding, 'arguments': arguments,
                             'analysis_input': self._data.analysis_input})
            if len(canonical(prepared[-1])) >= MAX_INPUT_BYTES:
                raise ResearchToolError('RESEARCH_TOOL_INPUT_LIMIT')
        return prepared

    def registry_description(self) -> list[dict]:
        return self._data.registry_description()

    def validate_results(self, plan, responses: list[dict]) -> dict:
        requests = self.prepare_requests(plan)
        if not isinstance(responses, list) or len(responses) != len(requests):
            raise ResearchToolError('RESEARCH_TOOL_RESULTS_INCOMPLETE')
        by_id = {}
        for response in responses:
            if (not isinstance(response, dict) or not isinstance(response.get('call_id'), str)
                    or response['call_id'] in by_id):
                raise ResearchToolError('RESEARCH_TOOL_RESULT_ID')
            by_id[response['call_id']] = response
        if set(by_id) != {request['call_id'] for request in requests}:
            raise ResearchToolError('RESEARCH_TOOL_RESULT_ID')
        validated = {}
        for request in requests:
            # Recompute from the actual session input, not a caller-provided
            # response hash or a freshly rehashed fabricated result.
            expected = execute_request(request['tool_name'], request)
            try:
                matches = canonical(by_id[request['call_id']]) == canonical(expected)
            except (TypeError, ValueError, RecursionError):
                matches = False
            if not matches:
                raise ResearchToolError('RESEARCH_TOOL_RESULT_MISMATCH')
            validated[request['call_id']] = expected
        return validated
