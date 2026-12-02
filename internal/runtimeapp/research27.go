package runtimeapp

import "finrun/internal/taskstore"

const research27Workflow = "finrun-research-agent.2.7"
const research27Prompt = "research-nodes.2.7"

func research27Run(run taskstore.Run) bool {
	return researchRun(run) && run.VersionPins.WorkflowVersion == research27Workflow
}

func (r *Runtime) research27LiveAllowed() bool {
	if r.cfg.HistoryLiveValidation {
		return r.cfg.ResearchV27LiveApproval == taskstore.Research27LiveApproval
	}
	return r.cfg.ResearchV27ProductionApproved
}
