package runtimeapp

import (
	"bytes"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"finrun/internal/taskstore"
)

func gatewayTestRuntime(t *testing.T) *Runtime {
	t.Helper()
	r := &Runtime{cfg: Config{ModelKey: "real-provider-key", ModelName: "deepseek-flash"}}
	r.active = &activeAttempt{a: taskstore.Attempt{ID: "att_1", RunID: "run_1"}}
	return r
}

func TestModelGatewayTokenLifecycleAndAuth(t *testing.T) {
	r := gatewayTestRuntime(t)
	token := r.issueModelToken(taskstore.Attempt{ID: "att_1", RunID: "run_1"})
	if token == "" || len(token) != 64 {
		t.Fatal("token not issued", len(token))
	}
	post := func(auth string, body string) int {
		request := httptest.NewRequest(http.MethodPost, "/internal/v1/model/chat/completions", strings.NewReader(body))
		request.Header.Set("Authorization", "Bearer "+auth)
		response := httptest.NewRecorder()
		r.serveModelGateway(response, request)
		return response.Code
	}
	valid := `{"model":"deepseek-flash","stream":false}`
	if code := post("wrong-token", valid); code != http.StatusUnauthorized {
		t.Fatal("wrong token accepted", code)
	}
	if code := post(token, `{"model":"other-model","stream":false}`); code != http.StatusForbidden {
		t.Fatal("unpinned model accepted", code)
	}
	if code := post(token, "{}"); code != http.StatusForbidden {
		t.Fatal("model-less request accepted", code)
	}
	if code := post(token, strings.Repeat("x", 513*1024)); code != http.StatusRequestEntityTooLarge {
		t.Fatal("oversize request accepted", code)
	}
	// A settled attempt invalidates its token even before revocation.
	r.mu.Lock()
	r.active = nil
	r.mu.Unlock()
	if code := post(token, valid); code != http.StatusUnauthorized {
		t.Fatal("token outlived its attempt", code)
	}
	r.mu.Lock()
	r.active = &activeAttempt{a: taskstore.Attempt{ID: "att_1"}}
	r.mu.Unlock()
	r.revokeModelToken(token)
	if code := post(token, valid); code != http.StatusUnauthorized {
		t.Fatal("revoked token accepted", code)
	}
}

func TestModelGatewayForwardsWithRealKeyAndRelaysReply(t *testing.T) {
	original := gatewayUpstreamURL
	defer func() { gatewayUpstreamURL = original }()
	var seenAuth, seenBody string
	stub := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, request *http.Request) {
		seenAuth = request.Header.Get("Authorization")
		buf := new(bytes.Buffer)
		_, _ = buf.ReadFrom(request.Body)
		seenBody = buf.String()
		w.Header().Set("Content-Type", "application/json")
		w.WriteHeader(http.StatusOK)
		_, _ = w.Write([]byte(`{"id":"1","choices":[]}`))
	}))
	defer stub.Close()
	gatewayUpstreamURL = stub.URL
	r := gatewayTestRuntime(t)
	token := r.issueModelToken(taskstore.Attempt{ID: "att_1", RunID: "run_1"})
	body := `{"model":"deepseek-flash","stream":false,"messages":[]}`
	request := httptest.NewRequest(http.MethodPost, "/internal/v1/model/chat/completions", strings.NewReader(body))
	request.Header.Set("Authorization", "Bearer "+token)
	response := httptest.NewRecorder()
	r.serveModelGateway(response, request)
	if response.Code != http.StatusOK {
		t.Fatal(response.Code, response.Body.String())
	}
	if seenAuth != "Bearer real-provider-key" {
		t.Fatal("real key not injected upstream", seenAuth)
	}
	if seenBody != body {
		t.Fatal("request body not relayed byte-for-byte")
	}
	var relayed map[string]any
	if json.Unmarshal(response.Body.Bytes(), &relayed) != nil || relayed["id"] != "1" {
		t.Fatal("reply not relayed", response.Body.String())
	}
}

func TestModelGatewayCredentialModes(t *testing.T) {
	r := gatewayTestRuntime(t)
	r.cfg.WorkerURL = "http://host.docker.internal:8080"
	key, gateway := r.modelBootstrapCredential(taskstore.Attempt{ID: "a"})
	if key != "real-provider-key" || gateway != "" {
		t.Fatal("default mode must pass the real key", key, gateway)
	}
	r.cfg.ModelGatewayEnabled = true
	key, gateway = r.modelBootstrapCredential(taskstore.Attempt{ID: "a"})
	if key == "real-provider-key" || key == "" {
		t.Fatal("gateway mode must not leak the real key", key)
	}
	if gateway != "http://host.docker.internal:8080/internal/v1/model" {
		t.Fatal("gateway URL not derived", gateway)
	}
	r.revokeModelToken(key)
}
