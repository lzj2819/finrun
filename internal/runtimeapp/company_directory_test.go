package runtimeapp

import (
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"testing"
)

func TestDirectoryUsesLocalOrigin(t *testing.T) {
	for _, tc := range []struct {
		host    string
		enabled bool
		want    int
	}{
		{"127.0.0.1:8080", true, 200},
		{"127.0.0.1:8080", false, 404},
		{"foreign.example", true, 404},
	} {
		r := &Runtime{cfg: Config{Origin: "http://127.0.0.1:8080", HistoryEnabled: tc.enabled}}
		mux := http.NewServeMux()
		r.web(mux)
		req := httptest.NewRequest("GET", "http://"+tc.host+"/companies.json", nil)
		out := httptest.NewRecorder()
		mux.ServeHTTP(out, req)
		if out.Code != tc.want {
			t.Fatalf("%s got %d", tc.host, out.Code)
		}
	}
}

func TestDirectoryFallbackAndSizeLimit(t *testing.T) {
	path := filepath.Join(t.TempDir(), "companies.json")
	read := func(want string) {
		t.Helper()
		out := httptest.NewRecorder()
		serveCompanyDirectory(out, path)
		if out.Header().Get("Cache-Control") != "no-store" || out.Body.String() != want {
			t.Fatalf("unexpected directory response (%d bytes)", out.Body.Len())
		}
	}
	read("{}")
	valid := `{"CN":{"rows":[["600519","贵州茅台","gzmt"]]}}`
	if err := os.WriteFile(path, []byte(valid), 0600); err != nil {
		t.Fatal(err)
	}
	read(valid)
	if err := os.Truncate(path, 8<<20+1); err != nil {
		t.Fatal(err)
	}
	read("{}")
}
