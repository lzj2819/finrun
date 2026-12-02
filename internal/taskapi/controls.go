package taskapi

import (
	"context"
	"errors"
	"net/http"
)

var (
	ErrControlConflict  = errors.New("control conflict")
	ErrRecoveryNotReady = errors.New("recovery not ready")
	ErrBudget           = errors.New("budget exhausted")
)

type ControlStore interface {
	Control(context.Context, string, string, string) (Run, error)
	Checkpoint(context.Context, string, string) (map[string]any, error)
}

func controlError(w http.ResponseWriter, e error) {
	switch {
	case errors.Is(e, ErrControlConflict):
		fail(w, 409, "control_conflict")
	case errors.Is(e, ErrRecoveryNotReady):
		fail(w, 409, "recovery_not_ready")
	case errors.Is(e, ErrBudget):
		fail(w, 409, "budget_exhausted")
	default:
		storeError(w, e)
	}
}
func (s *server) control(w http.ResponseWriter, r *http.Request, sess Session) {
	id, ok := pathID(w, r)
	if !ok {
		return
	}
	var body struct{}
	if decode(r, &body) != nil || r.URL.RawQuery != "" {
		fail(w, 400, "invalid_json")
		return
	}
	provider, ok := s.store.(ControlStore)
	if !ok {
		fail(w, 404, "not_found")
		return
	}
	run, e := provider.Control(r.Context(), sess.OwnerID, id, r.PathValue("action"))
	if e != nil {
		controlError(w, e)
		return
	}
	status := 200
	if run.ControlIntent != "" && (run.Status == "running" || run.Status == "starting") {
		status = 202
	}
	writeJSON(w, status, map[string]any{"run": run})
}
func (s *server) checkpoint(w http.ResponseWriter, r *http.Request, sess Session) {
	id, ok := pathID(w, r)
	if !ok {
		return
	}
	if r.URL.RawQuery != "" {
		fail(w, 400, "invalid_input")
		return
	}
	provider, ok := s.store.(ControlStore)
	if !ok {
		fail(w, 404, "not_found")
		return
	}
	view, e := provider.Checkpoint(r.Context(), sess.OwnerID, id)
	if e != nil {
		controlError(w, e)
		return
	}
	writeJSON(w, 200, map[string]any{"checkpoint": view})
}
