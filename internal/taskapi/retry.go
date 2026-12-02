package taskapi

import (
	"context"
	"net/http"
)

type RetryStore interface {
	Retry(context.Context, string, string, string) (Run, bool, error)
}

func (s *server) retry(w http.ResponseWriter, r *http.Request, sess Session) {
	id, ok := pathID(w, r)
	if !ok {
		return
	}
	var body struct {
		RequestKey string `json:"request_key"`
	}
	if r.URL.RawQuery != "" || decode(r, &body) != nil || !idPattern.MatchString(body.RequestKey) {
		fail(w, 400, "invalid_input")
		return
	}
	provider, ok := s.store.(RetryStore)
	if !ok {
		fail(w, 404, "not_found")
		return
	}
	run, replay, e := provider.Retry(r.Context(), sess.OwnerID, id, body.RequestKey)
	if e != nil {
		controlError(w, e)
		return
	}
	status := 201
	if replay {
		status = 200
	}
	w.Header().Set("Location", "/v1/runs/"+run.ID)
	writeJSON(w, status, map[string]any{"run": run, "replayed": replay})
}
