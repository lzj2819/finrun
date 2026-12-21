package taskapi

import (
	"context"
	"testing"
)

type primaryFake struct {
	*fakeStore
	input HistoryResearchSubmit
	calls int
}

func (f *primaryFake) SubmitHistoryResearch(_ context.Context, o string, in HistoryResearchSubmit) (HistoryQuery, bool, error) {
	f.calls++
	f.input = in
	return HistoryQuery{Run: Run{ID: "history-one"}, Market: in.Market, Pipeline: "history_research"}, false, nil
}
func (f *primaryFake) ListHistoryResearch(context.Context, string, int) ([]HistoryQuery, error) {
	return []HistoryQuery{}, nil
}
func (f *primaryFake) GetHistoryResearch(_ context.Context, o, id string) (HistoryQuery, error) {
	if o != "local-a" || id != "history-one" {
		return HistoryQuery{}, ErrNotFound
	}
	return HistoryQuery{Run: Run{ID: id}}, nil
}
func (f *primaryFake) HistoryResearchControl(ctx context.Context, o, id, a, k string) (HistoryQuery, bool, error) {
	v, e := f.GetHistoryResearch(ctx, o, id)
	return v, false, e
}
func (f *primaryFake) HistoryResearchEvents(ctx context.Context, o, id string, a int64, l int) ([]Event, error) {
	_, e := f.GetHistoryResearch(ctx, o, id)
	return []Event{}, e
}
func (f *primaryFake) HistoryResearchCheckpoint(ctx context.Context, o, id string) (any, error) {
	_, e := f.GetHistoryResearch(ctx, o, id)
	return map[string]any{}, e
}
func (f *primaryFake) HistoryResearchReport(ctx context.Context, o, id, format string) (Artifact, error) {
	_, e := f.GetHistoryResearch(ctx, o, id)
	return Artifact{ContentType: "application/json", Data: []byte(`{"schema_version":"history-report.1.0"}`)}, e
}

func TestPrimaryResearchUsesHistoryAndArchiveCannotCreateLegacy(t *testing.T) {
	f := fixture(t)
	store := &primaryFake{fakeStore: f.store}
	f.cfg.HistoryPrimary = true
	var err error
	f.handler, err = New(f.cfg, store, f.sessions)
	if err != nil {
		t.Fatal(err)
	}
	a, csrf := localSession(t, f)
	body := `{"request_key":"primary","market":"HK","code":"700"}`
	if w := req(t, f.handler, "POST", "/v1/runs", body, a, csrf, origin); w.Code != 202 || store.input.Code != "00700" {
		t.Fatal(w.Code, w.Body.String())
	}
	if len(store.submissions) != 0 || store.calls != 1 {
		t.Fatal("primary reached legacy creation")
	}
	for _, path := range []string{"/v1/runs", "/v1/history/runs"} {
		if w := req(t, f.handler, "POST", path, `{"request_key":"old","code":"000000","source_mode":"sample"}`, a, csrf, origin); w.Code != 400 {
			t.Fatal(w.Code, w.Body.String())
		}
	}
	if w := req(t, f.handler, "POST", "/v1/archive/runs", body, a, csrf, origin); w.Code < 400 {
		t.Fatal("archive created run")
	}
	if w := req(t, f.handler, "POST", "/v1/archive/runs/run-a/retry", `{"request_key":"retry"}`, a, csrf, origin); w.Code < 400 {
		t.Fatal("archive created retry")
	}
	for _, path := range []string{"/v1/archive/runs/run-a", "/v1/runs/history-one", "/v1/runs/history-one/report?format=json", "/v1/runs/history-one/checkpoint"} {
		if w := req(t, f.handler, "GET", path, "", a, "", ""); w.Code != 200 {
			t.Fatal(path, w.Code, w.Body.String())
		}
		if w := req(t, f.handler, "GET", path, "", nil, "", ""); w.Code != 401 {
			t.Fatal("session required", path, w.Code)
		}
	}
	for format, ext := range map[string]string{"html": "html", "brief": "md", "brief_bundle": "zip"} {
		path := "/v1/history/runs/history-one/report?format=" + format
		w := req(t, f.handler, "GET", path, "", a, "", "")
		if w.Code != 200 || w.Header().Get("Content-Disposition") != `attachment; filename="history-report-history-one.`+ext+`"` {
			t.Fatal(format, w.Code, w.Header())
		}
		if req(t, f.handler, "GET", path, "", nil, "", "").Code != 401 {
			t.Fatal("missing session check")
		}
	}
	if w := req(t, f.handler, "GET", "/v1/archive/runs/run-b", "", a, "", ""); w.Code != 404 {
		t.Fatal("other owner archive record was visible", w.Code)
	}
	if w := req(t, f.handler, "POST", "/v1/runs", body, a, "", origin); w.Code != 403 {
		t.Fatal("CSRF", w.Code)
	}
}
