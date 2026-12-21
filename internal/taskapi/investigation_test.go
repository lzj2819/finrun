package taskapi

import (
	"context"
	"net/http"
	"strings"
	"testing"
)

type investigationFake struct {
	*fakeStore
	starts       int
	preparations int
}

func (f *investigationFake) PrepareInvestigation(_ context.Context, owner, id string) (InvestigationAvailability, error) {
	if owner != "local-a" || id != "history-one" {
		return InvestigationAvailability{}, ErrNotFound
	}
	f.preparations++
	return InvestigationAvailability{Status: "preparing", QuestionID: CashflowInvestigationQuestion}, nil
}

func (f *investigationFake) InvestigationAvailability(_ context.Context, owner, id string) (InvestigationAvailability, error) {
	if owner != "local-a" || (id != "history-one" && id != "unavailable") {
		return InvestigationAvailability{}, ErrNotFound
	}
	if id == "unavailable" {
		return InvestigationAvailability{Status: "unavailable", Reason: "r03_not_triggered", QuestionID: CashflowInvestigationQuestion}, nil
	}
	return InvestigationAvailability{Status: "ready", QuestionID: CashflowInvestigationQuestion, ReportPeriod: "2026-06-30"}, nil
}

func (f *investigationFake) StartInvestigation(ctx context.Context, owner, id string, in InvestigationSubmit) (InvestigationStart, InvestigationAvailability, error) {
	out, err := f.InvestigationAvailability(ctx, owner, id)
	if err != nil || out.Status != "ready" {
		return InvestigationStart{}, out, err
	}
	f.starts++
	return InvestigationStart{RunID: "investigation-one", Created: in.RequestKey == "new"}, out, nil
}

func TestInvestigationRoutesStrictOwnerScopedSubmission(t *testing.T) {
	f := fixture(t)
	f.cfg.HistoryPrimary = true
	store := &investigationFake{fakeStore: f.store}
	var err error
	f.handler, err = New(f.cfg, store, f.sessions)
	if err != nil {
		t.Fatal(err)
	}
	a, csrf := localSession(t, f)
	path := "/v1/runs/history-one/investigations"
	post := `{"question_id":"cashflow_r03","request_key":"new"}`
	for _, tc := range []struct {
		path, method, body, token, wantBody string
		want                                int
	}{
		{path, "GET", "", "", `"status":"ready"`, http.StatusOK},
		{"/v1/history/runs/history-one/investigations", "GET", "", "", `"report_period":"2026-06-30"`, http.StatusOK},
		{"/v1/runs/another-owner/investigations", "GET", "", "", `"error":"not_found"`, http.StatusNotFound},
		{path, "POST", post, "", "", http.StatusForbidden},
		{path, "POST", `{"question_id":"cashflow_r03","request_key":"new","documents":[]}`, csrf, "", http.StatusBadRequest},
		{path, "POST", `{"question_id":"other","request_key":"new"}`, csrf, "", http.StatusBadRequest},
		{"/v1/runs/unavailable/investigations", "POST", post, csrf, `"reason":"r03_not_triggered"`, http.StatusConflict},
		{path, "POST", post, csrf, `"created":true`, http.StatusAccepted},
		{path, "POST", `{"question_id":"cashflow_r03","request_key":"old"}`, csrf, `"created":false`, http.StatusOK},
		{path + "/prepare", "POST", `{}`, "", "", http.StatusForbidden},
		{path + "/prepare", "POST", `{"url":"https://example.com"}`, csrf, `"error":"invalid_input"`, http.StatusBadRequest},
		{"/v1/runs/another-owner/investigations/prepare", "POST", `{}`, csrf, `"error":"not_found"`, http.StatusNotFound},
		{path + "/prepare", "POST", `{}`, csrf, `"status":"preparing"`, http.StatusAccepted},
	} {
		w := req(t, f.handler, tc.method, tc.path, tc.body, a, tc.token, origin)
		if w.Code != tc.want || !strings.Contains(w.Body.String(), tc.wantBody) {
			t.Fatalf("%s %s got %d %s", tc.method, tc.path, w.Code, w.Body.String())
		}
	}
	if store.starts != 2 {
		t.Fatal("unexpected calls to investigation submission", store.starts)
	}
	if store.preparations != 1 {
		t.Fatal("unexpected calls to evidence preparation", store.preparations)
	}
}
