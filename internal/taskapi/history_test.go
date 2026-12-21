package taskapi

import (
	"context"
	"encoding/json"
	"testing"
)

type historyFake struct {
	*fakeStore
	calls int
	input HistorySubmit
	owner string
}

func (f *historyFake) SubmitHistoryQuery(_ context.Context, o string, in HistorySubmit) (HistoryQuery, bool, error) {
	f.calls++
	f.input = in
	f.owner = o
	return HistoryQuery{Run: Run{ID: "h-one"}, Market: in.Market}, false, nil
}
func (f *historyFake) ListHistoryQueries(context.Context, string, int) ([]HistoryQuery, error) {
	return []HistoryQuery{}, nil
}
func (f *historyFake) GetHistoryQuery(_ context.Context, o, id string) (HistoryQuery, error) {
	if o != "local-a" || id != "h-one" {
		return HistoryQuery{}, ErrNotFound
	}
	return HistoryQuery{Run: Run{ID: id}}, nil
}
func (f *historyFake) CancelHistoryQuery(ctx context.Context, o, id string) (HistoryQuery, error) {
	return f.GetHistoryQuery(ctx, o, id)
}
func (f *historyFake) ExportHistoryQuery(ctx context.Context, o, id, format string) (Artifact, error) {
	_, err := f.GetHistoryQuery(ctx, o, id)
	return Artifact{ContentType: "application/json", Data: []byte(`{}`)}, err
}
func (f *historyFake) HistoryVersions(context.Context, string, string, string) (any, error) {
	return []any{}, nil
}
func TestHistoryRoutesRetainAuthenticationStrictBodyAndOwner(t *testing.T) {
	f := fixture(t)
	h := &historyFake{fakeStore: f.store}
	var err error
	f.handler, err = New(f.cfg, h, f.sessions)
	if err != nil {
		t.Fatal(err)
	}
	a, csrf := localSession(t, f)
	body := `{"request_key":"one","market":"HK","code":"700.HK"}`
	if w := req(t, f.handler, "POST", "/v1/history/queries", body, nil, "", origin); w.Code != 401 {
		t.Fatal(w.Code)
	}
	if w := req(t, f.handler, "POST", "/v1/history/queries", body, a, "", origin); w.Code != 403 {
		t.Fatal(w.Code)
	}
	w := req(t, f.handler, "POST", "/v1/history/queries", body, a, csrf, origin)
	if w.Code != 202 || h.input.Code != "00700" || h.owner != "local-a" {
		t.Fatal(w.Code, w.Body.String(), h.input)
	}
	for _, invalid := range []string{`{"request_key":"x","market":"US","code":"AAPL","market":"CN"}`, `{"request_key":"x","market":"US","code":"AAPL","model_key":"x"}`, `{"request_key":"x","market":"XX","code":"AAPL"}`, `{"request_key":"x","market":"US","code":"AAPL","refresh":true,"version":"` + hash("version") + `"}`} {
		if w := req(t, f.handler, "POST", "/v1/history/queries", invalid, a, csrf, origin); w.Code != 400 {
			t.Fatal(w.Code, w.Body.String())
		}
	}
	if h.calls != 1 {
		t.Fatal("invalid input reached storage")
	}
	for _, suffix := range []string{"", "/export?format=json"} {
		if w := req(t, f.handler, "GET", "/v1/history/queries/h-one"+suffix, "", nil, "", ""); w.Code != 401 {
			t.Fatal(w.Code)
		}
		if w := req(t, f.handler, "GET", "/v1/history/queries/other"+suffix, "", a, "", ""); w.Code != 404 {
			t.Fatal(w.Code)
		}
	}
	if w := req(t, f.handler, "POST", "/v1/history/queries/h-one/cancel", `{}`, nil, csrf, origin); w.Code != 401 {
		t.Fatal(w.Code)
	}
	if w := req(t, f.handler, "GET", "/v1/history/queries/h-one", "", a, "", ""); w.Code != 200 || !json.Valid(w.Body.Bytes()) {
		t.Fatal(w.Code)
	}
}

func (f *historyFake) PrepareDisclosures(ctx context.Context, owner, id string) (string, error) {
	_, err := f.GetHistoryQuery(ctx, owner, id)
	return "preparing", err
}
func TestDisclosureRoute(t *testing.T) {
	f := fixture(t)
	var err error
	f.handler, err = New(f.cfg, &historyFake{fakeStore: f.store}, f.sessions)
	if err != nil {
		t.Fatal(err)
	}
	a, csrf := localSession(t, f)
	path := "/v1/history/queries/h-one/disclosures"
	if w := req(t, f.handler, "POST", path, "{}", nil, csrf, origin); w.Code != 401 {
		t.Fatal(w.Code)
	}
	if w := req(t, f.handler, "POST", path, "{}", a, "", origin); w.Code != 403 {
		t.Fatal(w.Code)
	}
	if w := req(t, f.handler, "POST", path, `{"url":"https://example.org"}`, a, csrf, origin); w.Code != 400 {
		t.Fatal(w.Code)
	}
	if w := req(t, f.handler, "POST", "/v1/history/queries/other/disclosures", "{}", a, csrf, origin); w.Code != 404 {
		t.Fatal(w.Code)
	}
	if w := req(t, f.handler, "POST", path, "{}", a, csrf, origin); w.Code != 200 {
		t.Fatal(w.Code)
	}
}
