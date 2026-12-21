package taskapi

import (
	"context"
	"net/http"
)

const CashflowInvestigationQuestion = "cashflow_r03"

type InvestigationAvailability struct {
	Status       string                 `json:"status"`
	Reason       string                 `json:"reason,omitempty"`
	QuestionID   string                 `json:"question_id"`
	ReportPeriod string                 `json:"report_period,omitempty"`
	Existing     *InvestigationExisting `json:"existing,omitempty"`
	CanPrepare   bool                   `json:"can_prepare,omitempty"`
}

type InvestigationExisting struct {
	RunID  string `json:"run_id"`
	Status string `json:"status"`
}

type InvestigationSubmit struct {
	QuestionID string `json:"question_id"`
	RequestKey string `json:"request_key"`
}

type InvestigationStart struct {
	RunID   string `json:"run_id"`
	Created bool   `json:"created"`
}

type InvestigationStore interface {
	InvestigationAvailability(context.Context, string, string) (InvestigationAvailability, error)
	StartInvestigation(context.Context, string, string, InvestigationSubmit) (InvestigationStart, InvestigationAvailability, error)
}

type InvestigationPreparer interface {
	PrepareInvestigation(context.Context, string, string) (InvestigationAvailability, error)
}

func (s *server) investigationRoutes(mux *http.ServeMux, prefix string) {
	pattern := prefix + "/{id}/investigations"
	mux.HandleFunc("GET "+pattern, s.auth(s.investigationAvailability, false))
	mux.HandleFunc("POST "+pattern, s.auth(s.startInvestigation, true))
	mux.HandleFunc("POST "+pattern+"/prepare", s.auth(s.prepareInvestigation, true))
}

func (s *server) prepareInvestigation(w http.ResponseWriter, r *http.Request, sess Session) {
	store, ok := s.store.(InvestigationPreparer)
	if !ok {
		fail(w, http.StatusNotFound, "not_found")
		return
	}
	id, ok := pathID(w, r)
	if !ok {
		return
	}
	var in struct{}
	if decode(r, &in) != nil {
		fail(w, http.StatusBadRequest, "invalid_input")
		return
	}
	out, err := store.PrepareInvestigation(r.Context(), sess.OwnerID, id)
	if err != nil {
		storeError(w, err)
		return
	}
	status := http.StatusOK
	if out.Status == "preparing" {
		status = http.StatusAccepted
	}
	writeJSON(w, status, out)
}

func (s *server) investigationAvailability(w http.ResponseWriter, r *http.Request, sess Session) {
	store, ok := s.store.(InvestigationStore)
	if !ok {
		fail(w, http.StatusNotFound, "not_found")
		return
	}
	id, ok := pathID(w, r)
	if !ok {
		return
	}
	out, err := store.InvestigationAvailability(r.Context(), sess.OwnerID, id)
	if err != nil {
		storeError(w, err)
		return
	}
	writeJSON(w, http.StatusOK, out)
}

func (s *server) startInvestigation(w http.ResponseWriter, r *http.Request, sess Session) {
	store, ok := s.store.(InvestigationStore)
	if !ok {
		fail(w, http.StatusNotFound, "not_found")
		return
	}
	id, ok := pathID(w, r)
	if !ok {
		return
	}
	var in InvestigationSubmit
	if decode(r, &in) != nil || in.QuestionID != CashflowInvestigationQuestion || !idPattern.MatchString(in.RequestKey) {
		fail(w, http.StatusBadRequest, "invalid_input")
		return
	}
	out, availability, err := store.StartInvestigation(r.Context(), sess.OwnerID, id, in)
	if err != nil {
		storeError(w, err)
		return
	}
	if out.RunID == "" {
		writeJSON(w, http.StatusConflict, struct {
			InvestigationAvailability
			Error string `json:"error"`
		}{availability, availability.Reason})
		return
	}
	status := http.StatusOK
	if out.Created {
		status = http.StatusAccepted
	}
	writeJSON(w, status, out)
}
