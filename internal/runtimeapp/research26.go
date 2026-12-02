package runtimeapp

import "finrun/internal/taskstore"

const research26Workflow = "finrun-research-agent.2.6"
const research26Prompt = "research-nodes.2.6"

func research26Run(run taskstore.Run) bool {
	return researchRun(run) && run.VersionPins.WorkflowVersion == research26Workflow
}
