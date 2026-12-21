package taskapi

import (
	"context"
	"testing"
)

type companyFake struct {
	*fakeStore
	HistoryMonitorStore
	owner  string
	submit HistoryMonitorSubmit
}

func (f *companyFake) HistoryCompany(_ context.Context, owner, market, code string) (any, error) {
	f.owner = owner
	return map[string]string{"market": market, "code": code}, nil
}
func (f *companyFake) CreateHistoryMonitor(_ context.Context, owner string, in HistoryMonitorSubmit) (any, bool, error) {
	f.owner = owner
	f.submit = in
	return map[string]string{"id": "monitor"}, false, nil
}
func TestCompanyRoutes(t *testing.T) {
	f := fixture(t)
	store := &companyFake{fakeStore: f.store}
	f.cfg.HistoryPrimary = true
	var err error
	f.handler, err = New(f.cfg, store, f.sessions)
	if err != nil {
		t.Fatal(err)
	}
	cookie, csrf := localSession(t, f)
	url := "/v1/history/company?market=HK&code=700"
	if w := req(t, f.handler, "GET", url, "", cookie, "", ""); w.Code != 200 || store.owner == "" {
		t.Fatal(w.Code, w.Body.String())
	}
	owner := store.owner
	if req(t, f.handler, "GET", url, "", nil, "", "").Code != 401 || req(t, f.handler, "GET", url+"&owner=other", "", cookie, "", "").Code != 400 {
		t.Fatal("invalid owner access")
	}
	report := `{"request_key":"key","report_run_id":"published"}`
	for _, path := range []string{"/v1/monitors", "/v1/history/monitors"} {
		if req(t, f.handler, "POST", path, report, cookie, "", origin).Code != 403 {
			t.Fatal("no CSRF")
		}
		for _, bad := range []string{`{"request_key":"key"}`, `{"request_key":"key","report_run_id":"published","query_id":"query"}`, `{"request_key":"key","report_run_id":"published","code":"00700"}`} {
			if req(t, f.handler, "POST", path, bad, cookie, csrf, origin).Code != 400 {
				t.Fatal("accepted ambiguous identity", bad)
			}
		}
		if w := req(t, f.handler, "POST", path, report, cookie, csrf, origin); w.Code != 201 || store.owner != owner || store.submit.ReportRunID != "published" {
			t.Fatal(w.Code, w.Body.String())
		}
		if w := req(t, f.handler, "POST", path, `{"request_key":"second","query_id":"query"}`, cookie, csrf, origin); w.Code != 201 || store.submit.QueryID != "query" {
			t.Fatal("lost query subscription", w.Code)
		}
	}
}
