package dataapi

import (
	"context"
	"encoding/json"
	"net/http"
	"strings"
	"testing"
)

func TestHistoryOperationKeepsTypedLifecycle(t *testing.T) {
	c := testClient(t)
	sent := 0
	c.http.Transport = transportFunc(func(r *http.Request) (*http.Response, error) {
		sent++
		var body map[string]any
		if r.Method == http.MethodPost {
			if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
				t.Fatal(err)
			}
			payload := body["payload"].(map[string]any)
			if body["kind"] != "history_bundle" || payload["market"] != "HK" || payload["code"] != "00700" || payload["refresh"] != true {
				t.Fatal(body)
			}
		}
		return response(202, `{"schema_version":"0.2.0","instance_id":"instance.test","operation_id":"hist.1","kind":"history_bundle","status":"running","exit_confirmed":false}`), nil
	})
	v, err := c.BeginHistory(context.Background(), "hist.1", HistoryInput{Market: "HK", Code: "700", Refresh: true}, 120)
	if err != nil || v.Kind != "history_bundle" || Terminal(v) {
		t.Fatal(v, err)
	}
	if _, err = c.GetHistory(context.Background(), "hist.1", HistoryInput{Market: "HK", Code: "00700"}); err != nil {
		t.Fatal(err)
	}
	if _, err = c.CancelHistory(context.Background(), "hist.1", HistoryInput{Market: "HK", Code: "00700"}); err != nil {
		t.Fatal(err)
	}
	if sent != 3 {
		t.Fatal(sent)
	}
}
func TestHistoryRejectsChangedKindAndConflictingRefresh(t *testing.T) {
	c := testClient(t)
	sent := 0
	c.http.Transport = transportFunc(func(*http.Request) (*http.Response, error) {
		sent++
		return response(200, `{"schema_version":"0.2.0","instance_id":"instance.test","operation_id":"hist.1","kind":"bundle","status":"completed","exit_confirmed":true}`), nil
	})
	if _, err := c.GetHistory(context.Background(), "hist.1", HistoryInput{Market: "US", Code: "AAPL"}); err == nil {
		t.Fatal("accepted legacy kind")
	}
	if _, err := c.BeginHistory(context.Background(), "hist.1", HistoryInput{Market: "US", Code: "AAPL", Version: strings.Repeat("a", 64), Refresh: true}, 120); err == nil || sent != 1 {
		t.Fatal("dispatched invalid request", err, sent)
	}
}

func TestHistoryOuterResponseBoundary(t *testing.T) {
	c := testClient(t)
	body := `{}` + strings.Repeat(" ", (32<<20)-2)
	c.http.Transport = transportFunc(func(*http.Request) (*http.Response, error) { return response(200, body), nil })
	if raw, _, err := c.request(context.Background(), http.MethodGet, "/v1/operations/hist.1", nil); err != nil || len(raw) != 32<<20 {
		t.Fatal("32MiB response rejected", err)
	}
	body += " "
	if _, _, err := c.request(context.Background(), http.MethodGet, "/v1/operations/hist.1", nil); err == nil {
		t.Fatal("oversize operation accepted")
	}
}
