package runtimeapp

import "finrun/internal/taskstore"

const research28Workflow = "finrun-research-agent.2.8"

// 3.2 makes interpreter observations program-owned relation selections; 3.1
// added the interpreter role (附J 解读层, ADR-0033). Legacy reports keep their
// original schema and replay path. Era history: 3.0 = fairness review grammar
// (ADR-0031); 2.9 = instant date points (附G #8).
const research28Prompt = "research-nodes.3.2"

func research28Run(run taskstore.Run) bool {
	return researchRun(run) && run.VersionPins.WorkflowVersion == research28Workflow
}

func (r *Runtime) research28LiveAllowed() bool {
	if r.cfg.HistoryLiveValidation {
		return r.cfg.ResearchV28LiveApproval == taskstore.Research28LiveApproval || r.cfg.ResearchV28LiveApproval == taskstore.Research28RecoveryLiveApproval || r.cfg.ResearchV28LiveApproval == taskstore.Research28Reading3LiveApproval
	}
	return r.cfg.ResearchV28ProductionApproved
}
