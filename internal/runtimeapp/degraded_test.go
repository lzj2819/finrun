package runtimeapp

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"
)

// The degraded runtime must keep serving HTTP: reads stay available and
// /healthz names the execution backend explicitly.
func TestHealthzReportsExecutionBackendDegradation(t *testing.T) {
	ctx, r, _ := regressionRuntime(t)
	r.cfg.Origin = "http://127.0.0.1:8080"
	r.cfg.UserAToken = "degraded-a-token-0123456789abcdef"
	r.cfg.UserBToken = "degraded-b-token-0123456789abcdef"
	handler, err := r.Handler(ctx)
	if err != nil {
		t.Fatal(err)
	}
	get := func() map[string]any {
		response := httptest.NewRecorder()
		handler.ServeHTTP(response, httptest.NewRequest(http.MethodGet, "http://127.0.0.1:8080/healthz", nil))
		if response.Code != http.StatusServiceUnavailable {
			t.Fatal("degraded healthz must stay 503 until ready", response.Code)
		}
		var body map[string]any
		if json.Unmarshal(response.Body.Bytes(), &body) != nil {
			t.Fatal(err)
		}
		return body
	}
	r.setExecutionState(false, "startup reconcile failed")
	body := get()
	if body["execution_backend"] != "unavailable" || body["execution_error"] != "startup reconcile failed" {
		t.Fatal("degraded backend not reported", body)
	}
	r.setExecutionState(true, "")
	body = get()
	if body["execution_backend"] != "available" || body["execution_error"] != nil {
		t.Fatal("recovered backend not reported", body)
	}
	r.setExecutionState(false, "engine gone")
	body = get()
	if body["execution_backend"] != "unavailable" || body["execution_error"] != "engine gone" {
		t.Fatal("degraded detail lost", body)
	}
}
