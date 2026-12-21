package taskapi

import (
	"context"
	"encoding/json"
	"net/http"
	"strings"

	"finrun/internal/history"
)

type HistorySubmit struct {
	Quick      bool   `json:"quick,omitempty"`
	RequestKey string `json:"request_key"`
	Market     string `json:"market"`
	Code       string `json:"code"`
	Refresh    bool   `json:"refresh,omitempty"`
	Version    string `json:"version,omitempty"`
}
type HistoryQuery struct {
	Summary   *ResearchSummary `json:"summary,omitempty"`
	Run       Run              `json:"run"`
	Market    string           `json:"market"`
	Pipeline  string           `json:"pipeline_kind"`
	Data      any              `json:"data,omitempty"`
	ErrorCode string           `json:"error_code,omitempty"`
}

// ResearchSummary contains display metadata only, never report evidence or model output.
type ResearchSummary struct {
	CompanyName   string `json:"company_name,omitempty"`
	PeriodEnd     string `json:"period_end,omitempty"`
	ModelMode     string `json:"model_mode,omitempty"`
	Investigation bool   `json:"investigation,omitempty"`
}
type HistoryStore interface {
	SubmitHistoryQuery(context.Context, string, HistorySubmit) (HistoryQuery, bool, error)
	ListHistoryQueries(context.Context, string, int) ([]HistoryQuery, error)
	GetHistoryQuery(context.Context, string, string) (HistoryQuery, error)
	CancelHistoryQuery(context.Context, string, string) (HistoryQuery, error)
	ExportHistoryQuery(context.Context, string, string, string) (Artifact, error)
	HistoryVersions(context.Context, string, string, string) (any, error)
}

func (s *server) historyRoutes(mux *http.ServeMux) {
	s.historyMonitorRoutes(mux)
	mux.HandleFunc("POST /v1/history/queries", s.auth(s.historySubmit, true))
	mux.HandleFunc("GET /v1/history/queries", s.auth(s.historyList, false))
	mux.HandleFunc("GET /v1/history/queries/{id}", s.auth(s.historyGet, false))
	mux.HandleFunc("POST /v1/history/queries/{id}/disclosures", s.auth(s.historyDisclosures, true))
	mux.HandleFunc("POST /v1/history/queries/{id}/cancel", s.auth(s.historyCancel, true))
	mux.HandleFunc("GET /v1/history/queries/{id}/export", s.auth(s.historyExport, false))
	mux.HandleFunc("GET /v1/history/versions", s.auth(s.historyVersions, false))
	mux.HandleFunc("POST /v1/history/runs", s.auth(s.historyResearchSubmit, true))
	mux.HandleFunc("GET /v1/history/runs", s.auth(s.historyResearchList, false))
	mux.HandleFunc("GET /v1/history/runs/{id}", s.auth(s.historyResearchGet, false))
	mux.HandleFunc("GET /v1/history/runs/{id}/events", s.auth(s.historyResearchEvents, false))
	mux.HandleFunc("GET /v1/history/runs/{id}/checkpoint", s.auth(s.historyResearchCheckpoint, false))
	mux.HandleFunc("GET /v1/history/runs/{id}/report", s.auth(s.historyResearchReport, false))
	s.investigationRoutes(mux, "/v1/history/runs")
	mux.HandleFunc("POST /v1/history/runs/{id}/{action}", s.auth(s.historyResearchControl, true))
}
func (s *server) historyStore(w http.ResponseWriter) (HistoryStore, bool) {
	store, ok := s.store.(HistoryStore)
	if !ok {
		fail(w, 404, "not_found")
	}
	return store, ok
}
func (s *server) historySubmit(w http.ResponseWriter, r *http.Request, sess Session) {
	store, ok := s.historyStore(w)
	if !ok {
		return
	}
	var in HistorySubmit
	if decode(r, &in) != nil || !idPattern.MatchString(in.RequestKey) || (in.Refresh && in.Version != "") || (in.Version != "" && !digestPattern.MatchString(in.Version)) {
		fail(w, 400, "invalid_input")
		return
	}
	code, err := history.Normalize(in.Market, in.Code)
	if err != nil {
		fail(w, 400, "invalid_input")
		return
	}
	in.Code = code
	out, replayed, err := store.SubmitHistoryQuery(r.Context(), sess.OwnerID, in)
	if err != nil {
		storeError(w, err)
		return
	}
	status := 202
	if replayed {
		status = 200
	}
	w.Header().Set("Location", "/v1/history/queries/"+out.Run.ID)
	writeJSON(w, status, map[string]any{"query": out, "replayed": replayed})
}
func (s *server) historyList(w http.ResponseWriter, r *http.Request, sess Session) {
	store, ok := s.historyStore(w)
	if !ok {
		return
	}
	limit, err := pagination(r, "limit")
	if err != nil {
		storeError(w, err)
		return
	}
	out, err := store.ListHistoryQueries(r.Context(), sess.OwnerID, limit)
	if err != nil {
		storeError(w, err)
		return
	}
	if out == nil {
		out = []HistoryQuery{}
	}
	writeJSON(w, 200, map[string]any{"queries": out})
}
func (s *server) historyGet(w http.ResponseWriter, r *http.Request, sess Session) {
	store, ok := s.historyStore(w)
	if !ok {
		return
	}
	id, ok := pathID(w, r)
	if !ok {
		return
	}
	out, err := store.GetHistoryQuery(r.Context(), sess.OwnerID, id)
	if err != nil {
		storeError(w, err)
		return
	}
	writeHistoryJSON(w, out)
}
func writeHistoryJSON(w http.ResponseWriter, out any) {
	raw, err := json.Marshal(out)
	if err != nil || len(raw) > 4<<20 {
		fail(w, 503, "history_unavailable")
		return
	}
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(200)
	_, _ = w.Write(raw)
}
func (s *server) historyCancel(w http.ResponseWriter, r *http.Request, sess Session) {
	store, ok := s.historyStore(w)
	if !ok {
		return
	}
	id, ok := pathID(w, r)
	if !ok {
		return
	}
	var body struct{}
	if decode(r, &body) != nil {
		fail(w, 400, "invalid_input")
		return
	}
	out, err := store.CancelHistoryQuery(r.Context(), sess.OwnerID, id)
	if err != nil {
		storeError(w, err)
		return
	}
	writeHistoryJSON(w, out)
}
func (s *server) historyExport(w http.ResponseWriter, r *http.Request, sess Session) {
	store, ok := s.historyStore(w)
	if !ok {
		return
	}
	id, ok := pathID(w, r)
	if !ok {
		return
	}
	_, err := pagination(r, "format")
	format := r.URL.Query().Get("format")
	ext, valid := map[string]string{"json": "json", "csv": "csv", "brief": "md", "html": "html", "brief_bundle": "zip"}[format]
	if err != nil || !valid {
		fail(w, 400, "invalid_format")
		return
	}
	out, err := store.ExportHistoryQuery(r.Context(), sess.OwnerID, id, format)
	if err != nil {
		storeError(w, err)
		return
	}
	if len(out.Data) > 4<<20 {
		fail(w, 503, "history_unavailable")
		return
	}
	w.Header().Set("Content-Type", out.ContentType)
	w.Header().Set("Content-Disposition", `attachment; filename="history-`+id+`.`+ext+`"`)
	w.Header().Set("Content-Security-Policy", "default-src 'none'; sandbox")
	_, _ = w.Write(out.Data)
}
func (s *server) historyVersions(w http.ResponseWriter, r *http.Request, sess Session) {
	store, ok := s.historyStore(w)
	if !ok {
		return
	}
	_, err := pagination(r, "market", "code")
	market := r.URL.Query().Get("market")
	code, normalErr := history.Normalize(market, strings.TrimSpace(r.URL.Query().Get("code")))
	if err != nil || normalErr != nil {
		fail(w, 400, "invalid_input")
		return
	}
	out, err := store.HistoryVersions(r.Context(), sess.OwnerID, market, code)
	if err != nil {
		storeError(w, err)
		return
	}
	writeHistoryJSON(w, map[string]any{"versions": out})
}

func (s *server) historyDisclosures(w http.ResponseWriter, r *http.Request, sess Session) {
	store, ok := s.store.(interface {
		PrepareDisclosures(context.Context, string, string) (string, error)
	})
	if !ok {
		fail(w, 404, "not_found")
		return
	}
	id, ok := pathID(w, r)
	if !ok {
		return
	}
	var body struct{}
	if decode(r, &body) != nil {
		fail(w, 400, "invalid_input")
		return
	}
	status, err := store.PrepareDisclosures(r.Context(), sess.OwnerID, id)
	if err != nil {
		storeError(w, err)
		return
	}
	writeHistoryJSON(w, map[string]string{"status": status})
}
