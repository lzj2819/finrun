"""2.1 plans compiled into the unchanged frozen-tool protocol."""
from ..research_tools import ResearchToolSession as OriginalSession
from ..research_validation import ResearchContext
from finrun_tools.research import FrozenResearchData
from .validation import old_plan, validate_plan


class ResearchToolSession(OriginalSession):
    @classmethod
    def from_snapshot(cls, analysis_input, *, snapshot_id, input_hash):
        data = FrozenResearchData.create(analysis_input, snapshot_id=snapshot_id, input_hash=input_hash)
        context = ResearchContext.from_evidence(data.evidence(), **data.binding)
        return cls(data, context)

    def prepare_requests(self, plan):
        checked = validate_plan(plan, self)
        # Reuse existing exact parameter validation and protocol generation.
        original = OriginalSession(self._data, self.context)
        return original.prepare_requests(old_plan(checked))
