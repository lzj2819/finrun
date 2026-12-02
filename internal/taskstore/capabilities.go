package taskstore

// RunCapabilities is the server-derived action surface of one run. The UI
// renders from it and never re-derives from status; Control/Retry remain the
// enforcing authority — capabilities are a hint, not an authorization.
type RunCapabilities struct {
	AllowedActions []string `json:"allowed_actions"`
	Retryable      bool     `json:"retryable"`
	DisplayStatus  string   `json:"display_status"`
}

// DisplayStatus hides retired status vocabulary from clients:
// checkpoint_ready is presented as checkpoint_saved; every other status maps
// to itself.
func (r Run) DisplayStatus() string {
	if r.Status == "checkpoint_ready" {
		return "checkpoint_saved"
	}
	return r.Status
}

func (r Run) Capabilities() RunCapabilities {
	caps := RunCapabilities{AllowedActions: []string{"view"}, DisplayStatus: r.DisplayStatus()}
	dataPipeline := r.InputContract == HistoryContract && (r.PipelineKind == "history_view" || r.PipelineKind == "history_check")
	switch r.Status {
	case "queued", "starting", "running":
		if !dataPipeline {
			caps.AllowedActions = append(caps.AllowedActions, "pause")
		}
		caps.AllowedActions = append(caps.AllowedActions, "cancel")
		if r.Status != "queued" && r.ControlIntent != "" {
			// A soft pause/cancel is pending; the user may escalate to an
			// immediate stop instead of waiting for the step boundary.
			caps.AllowedActions = append(caps.AllowedActions, "force_stop")
		}
	case "paused", "interrupted":
		if r.Status == "interrupted" && r.RecoveryBlockReason != "" {
			// Blocked on an unknown model result: resume is impossible and the
			// only way out is a fresh frozen retry (or starting over).
			if r.SnapshotRef != "" && (r.InputContract == "legacy" || r.InputContract == HistoryContract && r.PipelineKind == "history_research") {
				caps.AllowedActions = append(caps.AllowedActions, "retry")
				caps.Retryable = true
			} else {
				caps.AllowedActions = append(caps.AllowedActions, "new_research")
			}
		} else {
			caps.AllowedActions = append(caps.AllowedActions, "resume", "cancel")
		}
	case "failed":
		// Frozen retry keeps the original frozen input under a fresh run and
		// budget. It exists for legacy runs and for failed history research;
		// everything else restarts as a fresh query.
		if r.SnapshotRef != "" && (r.InputContract == "legacy" || r.InputContract == HistoryContract && r.PipelineKind == "history_research") {
			caps.AllowedActions = append(caps.AllowedActions, "retry")
			caps.Retryable = true
		} else {
			caps.AllowedActions = append(caps.AllowedActions, "new_research")
		}
	case "cancelled":
		caps.AllowedActions = append(caps.AllowedActions, "new_research")
	case "succeeded":
		caps.AllowedActions = append(caps.AllowedActions, "download")
	case "checkpoint_ready":
		caps.AllowedActions = append(caps.AllowedActions, "inspect")
	}
	return caps
}
