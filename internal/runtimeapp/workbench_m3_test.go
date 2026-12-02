package runtimeapp

import (
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestM3WorkbenchAssetsRoutesDrawerAndFonts(t *testing.T) {
	r := &Runtime{cfg: Config{Origin: "http://127.0.0.1:8080"}}
	mux := http.NewServeMux()
	r.web(mux)
	for _, path := range []string{"/", "/primary.js", "/history-research.js", "/research-reading.js", "/style.css"} {
		w := httptest.NewRecorder()
		mux.ServeHTTP(w, httptest.NewRequest("GET", "http://127.0.0.1:8080"+path, nil))
		if w.Code != 200 {
			t.Fatalf("%s returned %d", path, w.Code)
		}
		body := w.Body.String()
		switch path {
		case "/":
			for _, required := range []string{`id="evidence-drawer"`, `id="history-study-refresh"`, `data-view="overview"`} {
				if !strings.Contains(body, required) {
					t.Fatal("missing workbench element", required)
				}
			}
			if !strings.Contains(w.Header().Get("Content-Security-Policy"), "font-src 'self'") {
				t.Fatal("self-hosted fonts are blocked by CSP")
			}
		case "/primary.js":
			for _, required := range []string{"primaryRunID", `research/"+id`, `dataset.view`} {
				if !strings.Contains(body, required) {
					t.Fatal("missing report route", required)
				}
			}
		case "/history-research.js":
			for _, required := range []string{"needsPolling", "reportRoute", "history-study-refresh"} {
				if !strings.Contains(body, required) {
					t.Fatal("missing polling/error state", required)
				}
			}
		case "/research-reading.js":
			for _, required := range []string{"openEvidenceDrawer", "closeEvidenceDrawer", "evidenceDrawerState"} {
				if !strings.Contains(body, required) {
					t.Fatal("missing evidence drawer behavior", required)
				}
			}
		}
	}
	w := httptest.NewRecorder()
	mux.ServeHTTP(w, httptest.NewRequest("GET", "http://127.0.0.1:8080/fonts/ibm-plex-sans-400.woff2", nil))
	if w.Code != 200 || w.Header().Get("Content-Type") != "font/woff2" || !strings.HasPrefix(w.Body.String(), "wOF2") {
		t.Fatal("self-hosted font is not served correctly")
	}
	w = httptest.NewRecorder()
	mux.ServeHTTP(w, httptest.NewRequest("GET", "http://127.0.0.1:8080/fonts/OFL.txt", nil))
	if w.Code != 200 || !strings.Contains(w.Body.String(), "SIL OPEN FONT LICENSE") {
		t.Fatal("font license is unavailable")
	}
}
