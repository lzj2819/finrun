package taskapi

import "net/http"

// Both public names share the history implementation: changing the default
// must not create a third financial workflow or coerce history into legacy data.
func (s *server) primaryRoutes(mux *http.ServeMux) {
	mux.HandleFunc("POST /v1/runs", s.auth(s.historyResearchSubmit, true))
	mux.HandleFunc("GET /v1/runs", s.auth(s.historyResearchList, false))
	mux.HandleFunc("GET /v1/runs/{id}", s.auth(s.historyResearchGet, false))
	mux.HandleFunc("GET /v1/runs/{id}/events", s.auth(s.historyResearchEvents, false))
	mux.HandleFunc("GET /v1/runs/{id}/checkpoint", s.auth(s.historyResearchCheckpoint, false))
	mux.HandleFunc("GET /v1/runs/{id}/report", s.auth(s.historyResearchReport, false))
	s.investigationRoutes(mux, "/v1/runs")
	mux.HandleFunc("POST /v1/runs/{id}/{action}", s.auth(s.historyResearchControl, true))
	mux.HandleFunc("POST /v1/monitors", s.auth(s.historyMonitorCreate, true))
	mux.HandleFunc("GET /v1/monitors", s.auth(s.historyMonitorList, false))
	mux.HandleFunc("GET /v1/monitors/{id}", s.auth(s.historyMonitorGet, false))
	mux.HandleFunc("GET /v1/monitors/{id}/events", s.auth(s.historyMonitorEvents, false))
	mux.HandleFunc("POST /v1/monitors/{id}/check", s.auth(s.historyMonitorMutate, true))
	mux.HandleFunc("PATCH /v1/monitors/{id}", s.auth(s.historyMonitorMutate, true))
	mux.HandleFunc("DELETE /v1/monitors/{id}", s.auth(s.historyMonitorMutate, true))

	// Archive routes are owner-scoped reads. Existing tasks can finish using
	// their frozen contract; no archive route creates another legacy run.
	mux.HandleFunc("GET /v1/archive/runs", s.auth(s.list, false))
	mux.HandleFunc("GET /v1/archive/runs/{id}", s.auth(s.get, false))
	mux.HandleFunc("GET /v1/archive/runs/{id}/events", s.auth(s.events, false))
	mux.HandleFunc("GET /v1/archive/runs/{id}/artifacts/{digest}", s.auth(s.artifact, false))
	mux.HandleFunc("GET /v1/archive/runs/{id}/checkpoint", s.auth(s.checkpoint, false))
	mux.HandleFunc("GET /v1/archive/runs/{id}/report", s.auth(s.report, false))
	mux.HandleFunc("POST /v1/archive/runs/{id}/{action}", s.auth(s.control, true))
	mux.HandleFunc("GET /v1/archive/monitors", s.auth(s.listMonitors, false))
	mux.HandleFunc("GET /v1/archive/monitors/{id}", s.auth(s.getMonitor, false))
	mux.HandleFunc("GET /v1/archive/monitors/{id}/events", s.auth(s.monitorEvents, false))
}
