"""2.7 plans compiled into the unchanged frozen-tool protocol."""
from ..research_tools import ResearchToolSession as OriginalSession
from ..research_validation import ResearchContext
from finrun_tools.research import FrozenResearchData
from .validation import validate_plan
from finrun_tools.research import PROTOCOL, MAX_INPUT_BYTES, ResearchToolError
from finrun_tools.history_metrics import canonical


class ResearchToolSession(OriginalSession):
    @classmethod
    def from_snapshot(cls, analysis_input, *, snapshot_id, input_hash):
        data = FrozenResearchData.create(analysis_input, snapshot_id=snapshot_id, input_hash=input_hash)
        context = ResearchContext.from_evidence(data.evidence(), **data.binding)
        return cls(data, context)

    def prepare_requests(self, plan):
        checked = validate_plan(plan, self)
        requests = []
        for intent in checked.tool_intents:
            arguments = {'metric_refs': list(intent.metric_refs), 'period_ids': list(intent.period_ids)}
            self._data.validate_arguments(intent.tool, arguments)
            request = {'schema_version': PROTOCOL, 'tool_name': intent.tool, 'call_id': intent.intent_id,
                'binding': self._data.binding, 'arguments': arguments, 'analysis_input': self._data.analysis_input}
            if len(canonical(request)) >= MAX_INPUT_BYTES:
                raise ResearchToolError('RESEARCH_TOOL_INPUT_LIMIT')
            requests.append(request)
        return requests
