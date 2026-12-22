package taskapi

import (
	"context"
	"finrun/internal/history"
	"net/http"
	"strconv"
)

type HistoryResearchSubmit struct {
	RequestKey string `json:"request_key"`
	Market     string `json:"market,omitempty"`
	Code       string `json:"code,omitempty"`
	Refresh    bool   `json:"refresh,omitempty"`
	QueryID    string `json:"query_id,omitempty"`
	ModelLimit int    `json:"model_limit,omitempty"`
	NewStudy   bool   `json:"new_study,omitempty"`
}
type HistoryResearchStore interface {
	SubmitHistoryResearch(context.Context, string, HistoryResearchSubmit) (HistoryQuery, bool, error)
	ListHistoryResearch(context.Context, string, int) ([]HistoryQuery, error)
	GetHistoryResearch(context.Context, string, string) (HistoryQuery, error)
	HistoryResearchControl(context.Context, string, string, string, string) (HistoryQuery, bool, error)
	HistoryResearchEvents(context.Context, string, string, int64, int) ([]Event, error)
	HistoryResearchCheckpoint(context.Context, string, string) (any, error)
	HistoryResearchReport(context.Context, string, string, string) (Artifact, error)
}

func (s *server) historyResearchStore(w http.ResponseWriter) (HistoryResearchStore, bool) {
	store, ok := s.store.(HistoryResearchStore)
	if !ok {
		fail(w, 404, "not_found")
	}
	return store, ok
}
func (s *server) historyResearchSubmit(w http.ResponseWriter, r *http.Request, sess Session) {
	store, ok := s.historyResearchStore(w)
	if !ok {
		return
	}
	var in HistoryResearchSubmit
	if decode(r, &in) != nil || !idPattern.MatchString(in.RequestKey) || (in.NewStudy && in.QueryID == "") || (in.ModelLimit != 0 && in.ModelLimit != 4 && in.ModelLimit != 5 && in.ModelLimit != 7) {
		fail(w, 400, "invalid_input")
		return
	}
	if in.QueryID != "" {
		if !idPattern.MatchString(in.QueryID) || in.Market != "" || in.Code != "" || in.Refresh {
			fail(w, 400, "invalid_input")
			return
		}
	} else {
		code, err := history.Normalize(in.Market, in.Code)
		if err != nil {
			fail(w, 400, "invalid_input")
			return
		}
		in.Code = code
	}
	out, replay, err := store.SubmitHistoryResearch(r.Context(), sess.OwnerID, in)
	if err != nil {
		storeError(w, err)
		return
	}
	status := 202
	if replay {
		status = 200
	}
	writeJSON(w, status, map[string]any{"run": out, "replayed": replay})
}
func (s *server) historyResearchList(w http.ResponseWriter, r *http.Request, sess Session) {
	store, ok := s.historyResearchStore(w)
	if !ok {
		return
	}
	limit, err := pagination(r, "limit")
	if err != nil {
		storeError(w, err)
		return
	}
	out, err := store.ListHistoryResearch(r.Context(), sess.OwnerID, limit)
	if err != nil {
		storeError(w, err)
		return
	}
	writeHistoryJSON(w, map[string]any{"runs": out})
}
func (s *server) historyResearchGet(w http.ResponseWriter, r *http.Request, sess Session) {
	store, ok := s.historyResearchStore(w)
	if !ok {
		return
	}
	id, ok := pathID(w, r)
	if !ok {
		return
	}
	out, err := store.GetHistoryResearch(r.Context(), sess.OwnerID, id)
	if err != nil {
		storeError(w, err)
		return
	}
	writeHistoryJSON(w, out)
}
func (s *server) historyResearchControl(w http.ResponseWriter, r *http.Request, sess Session) {
	store, ok := s.historyResearchStore(w)
	if !ok {
		return
	}
	id, ok := pathID(w, r)
	if !ok {
		return
	}
	action := r.PathValue("action")
	if action != "pause" && action != "resume" && action != "cancel" && action != "retry" && action != "force_stop" {
		fail(w, 404, "not_found")
		return
	}
	var in struct {
		RequestKey string `json:"request_key,omitempty"`
	}
	if decode(r, &in) != nil || action == "retry" && !idPattern.MatchString(in.RequestKey) || action != "retry" && in.RequestKey != "" {
		fail(w, 400, "invalid_input")
		return
	}
	out, replay, err := store.HistoryResearchControl(r.Context(), sess.OwnerID, id, action, in.RequestKey)
	if err != nil {
		controlError(w, err)
		return
	}
	status := 200
	if action == "retry" && !replay {
		status = 202
	}
	writeJSON(w, status, map[string]any{"run": out, "replayed": replay})
}
func (s *server) historyResearchEvents(w http.ResponseWriter, r *http.Request, sess Session) {
	store, ok := s.historyResearchStore(w)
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
	out, err := store.HistoryResearchEvents(r.Context(), sess.OwnerID, id, after, limit)
	if err != nil {
		storeError(w, err)
		return
	}
	writeHistoryJSON(w, map[string]any{"events": out})
}
func (s *server) historyResearchCheckpoint(w http.ResponseWriter, r *http.Request, sess Session) {
	store, ok := s.historyResearchStore(w)
	if !ok {
		return
	}
	id, ok := pathID(w, r)
	if !ok {
		return
	}
	out, err := store.HistoryResearchCheckpoint(r.Context(), sess.OwnerID, id)
	if err != nil {
		storeError(w, err)
		return
	}
	writeHistoryJSON(w, out)
}
func (s *server) historyResearchReport(w http.ResponseWriter, r *http.Request, sess Session) {
	store, ok := s.historyResearchStore(w)
	if !ok {
		return
	}
	id, ok := pathID(w, r)
	if !ok {
		return
	}
	_, err := pagination(r, "format")
	format := r.URL.Query().Get("format")
	if format == "" {
		format = "json"
	}
	extension, ok := map[string]string{"json": "txt", "markdown": "txt", "bundle": "zip", "brief": "md", "html": "html", "brief_bundle": "zip"}[format]
	if err != nil || !ok {
		fail(w, 400, "invalid_format")
		return
	}
	out, err := store.HistoryResearchReport(r.Context(), sess.OwnerID, id, format)
	if err != nil {
		storeError(w, err)
		return
	}
	if len(out.Data) > 4<<20 {
		fail(w, 503, "history_unavailable")
		return
	}
	w.Header().Set("Content-Type", out.ContentType)
	w.Header().Set("Content-Security-Policy", "default-src 'none'; sandbox")
	w.Header().Set("Content-Disposition", `attachment; filename="history-report-`+id+"."+extension+`"`)
	_, _ = w.Write(out.Data)
}
