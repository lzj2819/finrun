package runtimeapp

import (
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestWebAssetsConstrainAuthorityAndPaths(t *testing.T) {
	r := &Runtime{cfg: Config{Origin: "http://127.0.0.1:8080"}}
	mux := http.NewServeMux()
	r.web(mux)
	for _, tc := range []struct {
		method, path, host string
		code               int
	}{
		{"GET", "/", "127.0.0.1:8080", 200},
		{"GET", "/app.js", "127.0.0.1:8080", 200},
		{"GET", "/style.css", "127.0.0.1:8080", 200},
		{"GET", "/.env", "127.0.0.1:8080", 404},
		{"GET", "/web/index.html", "127.0.0.1:8080", 404},
		{"GET", "/unknown", "127.0.0.1:8080", 404},
		{"POST", "/", "127.0.0.1:8080", 405},
		{"GET", "/", "rebinding.example:8080", 403},
		{"HEAD", "/app.js", "127.0.0.1:8080", 200},
	} {
		t.Run(tc.method+tc.path+tc.host, func(t *testing.T) {
			q := httptest.NewRequest(tc.method, "http://"+tc.host+tc.path, nil)
			w := httptest.NewRecorder()
			mux.ServeHTTP(w, q)
			if w.Code != tc.code {
				t.Fatalf("status %d, want %d", w.Code, tc.code)
			}
			if tc.method == "HEAD" && w.Body.Len() != 0 {
				t.Fatal("HEAD returned an asset body")
			}
		})
	}
}

func TestWebAssetsRestrictExecutionAndExternalDependencies(t *testing.T) {
	r := &Runtime{cfg: Config{Origin: "http://127.0.0.1:8080"}}
	mux := http.NewServeMux()
	r.web(mux)
	w := httptest.NewRecorder()
	mux.ServeHTTP(w, httptest.NewRequest("GET", "http://127.0.0.1:8080/", nil))
	csp := w.Header().Get("Content-Security-Policy")
	for _, required := range []string{"default-src 'none'", "script-src 'self'", "style-src 'self'", "connect-src 'self'", "frame-ancestors 'none'", "base-uri 'none'"} {
		if !strings.Contains(csp, required) {
			t.Fatalf("missing CSP directive %s", required)
		}
	}
	if strings.Contains(csp, "unsafe-inline") || strings.Contains(csp, "unsafe-eval") {
		t.Fatal("unsafe CSP execution permission")
	}
	if w.Header().Get("Cache-Control") != "no-store" || w.Header().Get("X-Content-Type-Options") != "nosniff" {
		t.Fatal("missing asset response protections")
	}
	js, err := webAssets.ReadFile("web/app.js")
	if err != nil {
		t.Fatal(err)
	}
	for _, forbidden := range []string{".innerHTML", ".outerHTML", "insertAdjacentHTML(", "localStorage.", "sessionStorage.", "eval("} {
		if strings.Contains(string(js), forbidden) {
			t.Fatalf("unsafe browser surface %s", forbidden)
		}
	}
	for _, forbidden := range []string{"login-view", "login-form", "access-token", "login-submit", `id="logout"`} {
		if strings.Contains(w.Body.String(), forbidden) {
			t.Fatalf("removed user-token UI remains: %s", forbidden)
		}
	}
	if strings.Contains(w.Body.String(), `id="workspace" class="workspace" hidden`) {
		t.Fatal("research workspace is hidden behind an initialization view")
	}
	for _, forbidden := range []string{"/v1/sessions", "access-token", "login-form", "loggedOut", "loggedIn"} {
		if strings.Contains(string(js), forbidden) {
			t.Fatalf("removed user-token logic remains: %s", forbidden)
		}
	}
	if strings.Contains(w.Body.String(), "<script>") || strings.Contains(w.Body.String(), "https://") {
		t.Fatal("inline or external page dependency")
	}
	reader, err := webAssets.ReadFile("web/research-reading.js")
	if err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(string(reader), `schema_version==="research-interpret.1"`) || !strings.Contains(string(reader), "未经过 3.2 程序数值关系校验") {
		t.Fatal("legacy free-form interpretation warning is missing")
	}
}
