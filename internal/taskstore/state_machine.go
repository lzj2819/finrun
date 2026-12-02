package taskstore

// The run lifecycle as data. The table is the single source of truth for
// which status transitions exist; every writer must call requireTransition
// before UPDATE app.runs SET status=... Context guards (epoch, control
// intent, exit proof, quiescent state, budgets, version pins) stay in the
// guarded writers — the table only decides transition legality.

type TransitionEvent string

const (
	TransitionClaim   TransitionEvent = "claim"   // admission: queued -> starting, epoch+1
	TransitionStart   TransitionEvent = "start"   // worker confirmed started
	TransitionFinish  TransitionEvent = "finish"  // attempt exit settles a chosen target
	TransitionRecover TransitionEvent = "recover" // controller recovery after lost execution
	TransitionPause   TransitionEvent = "pause"   // queued -> paused (quiescent)
	TransitionCancel  TransitionEvent = "cancel"  // quiescent paths -> cancelled
	TransitionResume  TransitionEvent = "resume"  // paused/interrupted -> requeued
	TransitionPublish TransitionEvent = "publish" // agent report publication -> succeeded
)

type transition struct {
	from, to string
	event    TransitionEvent
	// legacy marks transitions only the retired non-agent pipeline may take.
	legacy bool
}

var runTransitions = []transition{
	{"queued", "starting", TransitionClaim, false},
	{"starting", "running", TransitionStart, false},
	{"starting", "failed", TransitionFinish, false},
	{"starting", "cancelled", TransitionFinish, false},
	{"starting", "interrupted", TransitionRecover, false},
	{"running", "succeeded", TransitionFinish, false},
	{"running", "succeeded", TransitionPublish, false},
	{"running", "failed", TransitionFinish, false},
	{"running", "paused", TransitionFinish, false},
	{"running", "cancelled", TransitionFinish, false},
	{"running", "interrupted", TransitionRecover, false},
	{"running", "checkpoint_ready", TransitionFinish, true},
	{"paused", "queued", TransitionResume, false},
	{"interrupted", "queued", TransitionResume, false},
	{"queued", "paused", TransitionPause, false},
	{"queued", "cancelled", TransitionCancel, false},
	{"paused", "cancelled", TransitionCancel, false},
	{"interrupted", "cancelled", TransitionCancel, false},
}

// RunStatuses is the closed status set, mirroring the app.runs CHECK.
var RunStatuses = []string{"queued", "starting", "running", "paused", "checkpoint_ready", "succeeded", "failed", "interrupted", "cancelled"}

func transitionAllowed(from, to string) bool {
	for _, t := range runTransitions {
		if t.from == from && t.to == to {
			return true
		}
	}
	return false
}

// Next returns the destination of an event from a status. A false result
// means no such edge exists; callers translate it to ErrConflict.
func Next(from string, ev TransitionEvent) (string, bool) {
	for _, t := range runTransitions {
		if t.from == from && t.event == ev {
			return t.to, true
		}
	}
	return "", false
}

// requireTransition is the gate every status write passes through. The
// checkpoint_ready destination is structurally frozen: only legacy-contract
// runs (the retired non-agent pipeline) may settle there, so history and
// agent runs can never persist it even through future code paths.
func requireTransition(from, to, inputContract string) error {
	for _, t := range runTransitions {
		if t.from == from && t.to == to {
			if t.legacy && inputContract != "legacy" {
				return ErrConflict
			}
			return nil
		}
	}
	return ErrConflict
}

func validRunStatus(s string) bool {
	for _, status := range RunStatuses {
		if status == s {
			return true
		}
	}
	return false
}
