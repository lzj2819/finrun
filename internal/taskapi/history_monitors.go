package taskapi

import (
	"context"
	"net/http"
	"strconv"
)

type HistoryMonitorSubmit struct {
	RequestKey  string `json:"request_key"`
	QueryID     string `json:"query_id,omitempty"`
	ReportRunID string `json:"report_run_id,omitempty"`
}
type HistoryMonitorStore interface {
	CreateHistoryMonitor(context.Context, string, HistoryMonitorSubmit) (any, bool, error)
	ListHistoryMonitors(context.Context, string, bool) (any, error)
	GetHistoryMonitor(context.Context, string, string) (any, error)
	MutateHistoryMonitor(context.Context, string, string, string) (any, error)
	HistoryMonitorEvents(context.Context, string, string, int64, int) (any, error)
}

func (s *server) historyMonitorRoutes(mux *http.ServeMux) {
	mux.HandleFunc("POST /v1/history/monitors", s.auth(s.historyMonitorCreate, true))
	mux.HandleFunc("GET /v1/history/company", s.auth(s.historyCompany, false))
	mux.HandleFunc("GET /v1/history/monitors", s.auth(s.historyMonitorList, false))
	mux.HandleFunc("GET /v1/history/monitors/{id}", s.auth(s.historyMonitorGet, false))
	mux.HandleFunc("GET /v1/history/monitors/{id}/events", s.auth(s.historyMonitorEvents, false))
	mux.HandleFunc("POST /v1/history/monitors/{id}/check", s.auth(s.historyMonitorMutate, true))
	mux.HandleFunc("PATCH /v1/history/monitors/{id}", s.auth(s.historyMonitorMutate, true))
	mux.HandleFunc("DELETE /v1/history/monitors/{id}", s.auth(s.historyMonitorMutate, true))
}
func (s *server) historyMonStore(w http.ResponseWriter) (HistoryMonitorStore, bool) {
	store, ok := s.store.(HistoryMonitorStore)
	if !ok {
		fail(w, 404, "not_found")
	}
	return store, ok
}
func (s *server) historyMonitorCreate(w http.ResponseWriter, r *http.Request, sess Session) {
	store, ok := s.historyMonStore(w)
	if !ok {
		return
	}
	var in HistoryMonitorSubmit
	if decode(r, &in) != nil || !idPattern.MatchString(in.RequestKey) || (in.QueryID == "") == (in.ReportRunID == "") || !idPattern.MatchString(in.QueryID+in.ReportRunID) {
		fail(w, 400, "invalid_input")
		return
	}
	out, replay, err := store.CreateHistoryMonitor(r.Context(), sess.OwnerID, in)
	if err != nil {
		monitorError(w, err)
		return
	}
	status := 201
	if replay {
		status = 200
	}
	writeJSON(w, status, map[string]any{"monitor": out, "replayed": replay})
}
func (s *server) historyMonitorList(w http.ResponseWriter, r *http.Request, sess Session) {
	store, ok := s.historyMonStore(w)
	if !ok {
		return
	}
	_, err := pagination(r, "include_removed")
	text := r.URL.Query().Get("include_removed")
	if err != nil || text != "" && text != "true" && text != "false" {
		fail(w, 400, "invalid_input")
		return
	}
	out, err := store.ListHistoryMonitors(r.Context(), sess.OwnerID, text == "true")
	if err != nil {
		monitorError(w, err)
		return
	}
	writeHistoryJSON(w, out)
}
func (s *server) historyMonitorGet(w http.ResponseWriter, r *http.Request, sess Session) {
	store, ok := s.historyMonStore(w)
	if !ok {
		return
	}
	id, ok := pathID(w, r)
	if !ok {
		return
	}
	out, err := store.GetHistoryMonitor(r.Context(), sess.OwnerID, id)
	if err != nil {
		monitorError(w, err)
		return
	}
	writeHistoryJSON(w, out)
}
func (s *server) historyMonitorMutate(w http.ResponseWriter, r *http.Request, sess Session) {
	store, ok := s.historyMonStore(w)
	if !ok {
		return
	}
	id, ok := pathID(w, r)
	if !ok {
		return
	}
	action := "remove"
	if r.Method == http.MethodPatch {
		var in struct {
			Enabled *bool `json:"enabled"`
		}
		if decode(r, &in) != nil || in.Enabled == nil {
			fail(w, 400, "invalid_input")
			return
		}
		action = "pause"
		if *in.Enabled {
			action = "resume"
		}
	} else if r.Method == http.MethodPost {
		var in struct{}
		if decode(r, &in) != nil {
			fail(w, 400, "invalid_input")
			return
		}
		action = "check"
	}
	out, err := store.MutateHistoryMonitor(r.Context(), sess.OwnerID, id, action)
	if err != nil {
		monitorError(w, err)
		return
	}
	writeHistoryJSON(w, out)
}
func (s *server) historyMonitorEvents(w http.ResponseWriter, r *http.Request, sess Session) {
	store, ok := s.historyMonStore(w)
	if !ok {
		return
	}
	id, ok := pathID(w, r)
	if !ok {
		return
	}
	limit, err := pagination(r, "limit", "after")
	after := int64(0)
	if v := r.URL.Query().Get("after"); v != "" {
		after, err = strconv.ParseInt(v, 10, 64)
	}
	if err != nil || after < 0 {
		fail(w, 400, "invalid_pagination")
		return
	}
	out, err := store.HistoryMonitorEvents(r.Context(), sess.OwnerID, id, after, limit)
	if err != nil {
		monitorError(w, err)
		return
	}
	writeHistoryJSON(w, map[string]any{"events": out})
}

func (s *server) historyCompany(w http.ResponseWriter, r *http.Request, sess Session) {
	store, ok := s.store.(interface {
		HistoryCompany(context.Context, string, string, string) (any, error)
	})
	if !ok {
		fail(w, 404, "not_found")
		return
	}
	q := r.URL.Query()
	if _, err := pagination(r, "market", "code"); err != nil || q.Get("market") == "" || q.Get("code") == "" {
		fail(w, 400, "invalid_input")
		return
	}
	result, err := store.HistoryCompany(r.Context(), sess.OwnerID, q.Get("market"), q.Get("code"))
	if err != nil {
		storeError(w, err)
		return
	}
	writeJSON(w, 200, result)
}
