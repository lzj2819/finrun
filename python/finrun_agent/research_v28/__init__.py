"""Independent 2.8 remediation; never changes frozen 2.0 task semantics."""

WORKFLOW_VERSION = 'finrun-research-agent.2.8'
# 3.2 makes interpreter observations program-owned relation selections;
# 3.1 adds the interpreter role (附J 解读层, ADR-0033): one extra send after
# the review passes; every interpretation must cite >=2 accepted statements
# and causal wording is only allowed in the hypothesis field ("待核实").
# Era history: 3.0 = fairness review grammar (附J 方向 1, ADR-0031);
# 2.9 = instant facts render a date point (附G #8).
# 3.3 adds same-basis financial checks and a bound interpreter repair.
PROMPT_VERSION = 'research-nodes.3.3'
ROLES = ('planner', 'analyst', 'reviewer', 'interpreter')
