package runtimeapp

import (
	"embed"
	"io"
	"net/http"
	"net/url"
	"os"
	"strconv"
	"strings"
)

//go:embed web/index.html web/app.js web/history.js web/history-research.js web/research-reading.js web/history-monitors.js web/style.css web/workspace-config.js web/primary.js web/fonts/*
var webAssets embed.FS

// The directory contains only public listing metadata. User queries stay in the browser.
func serveCompanyDirectory(w http.ResponseWriter, path string) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.Header().Set("Cache-Control", "no-store")
	w.Header().Set("X-Content-Type-Options", "nosniff")
	const limit = 8 << 20
	if info, err := os.Lstat(path); err == nil && info.Mode().IsRegular() && info.Size() <= limit {
		if f, err := os.Open(path); err == nil {
			defer f.Close()
			if data, err := io.ReadAll(io.LimitReader(f, limit+1)); err == nil && len(data) <= limit {
				w.Write(data)
				return
			}
		}
	}
	w.Write([]byte("{}"))
}

// web serves a fixed list of assets, never an arbitrary filesystem path.
// All task and report reads still pass through the authenticated owner-scoped API.
func (r *Runtime) web(mux *http.ServeMux) {
	origin, _ := url.Parse(r.cfg.Origin)
	mux.HandleFunc("GET /companies.json", func(w http.ResponseWriter, q *http.Request) {
		if origin == nil || !strings.EqualFold(q.Host, origin.Host) || !r.cfg.HistoryEnabled {
			http.NotFound(w, q)
			return
		}
		serveCompanyDirectory(w, "/run/finrun/directory/companies.json")
	})
	for _, asset := range []struct{ path, file, kind string }{
		{"/", "web/index.html", "text/html; charset=utf-8"},
		{"/app.js", "web/app.js", "text/javascript; charset=utf-8"},
		{"/workspace-config.js", "web/workspace-config.js", "text/javascript; charset=utf-8"},
		{"/primary.js", "web/primary.js", "text/javascript; charset=utf-8"},
		{"/history.js", "web/history.js", "text/javascript; charset=utf-8"},
		{"/history-research.js", "web/history-research.js", "text/javascript; charset=utf-8"},
		{"/research-reading.js", "web/research-reading.js", "text/javascript; charset=utf-8"},
		{"/history-monitors.js", "web/history-monitors.js", "text/javascript; charset=utf-8"},
		{"/style.css", "web/style.css", "text/css; charset=utf-8"},
		{"/fonts/ibm-plex-sans-400.woff2", "web/fonts/ibm-plex-sans-400.woff2", "font/woff2"},
		{"/fonts/ibm-plex-sans-500.woff2", "web/fonts/ibm-plex-sans-500.woff2", "font/woff2"},
		{"/fonts/ibm-plex-sans-600.woff2", "web/fonts/ibm-plex-sans-600.woff2", "font/woff2"},
		{"/fonts/ibm-plex-mono-400.woff2", "web/fonts/ibm-plex-mono-400.woff2", "font/woff2"},
		{"/fonts/OFL.txt", "web/fonts/OFL.txt", "text/plain; charset=utf-8"},
	} {
		asset := asset
		pattern := "GET " + asset.path
		if asset.path == "/" {
			pattern = "GET /{$}"
		}
		mux.HandleFunc(pattern, func(w http.ResponseWriter, q *http.Request) {
			if q.URL.Path != asset.path {
				http.NotFound(w, q)
				return
			}
			if origin == nil || !strings.EqualFold(q.Host, origin.Host) {
				http.Error(w, "origin_rejected", http.StatusForbidden)
				return
			}
			data, err := webAssets.ReadFile(asset.file)
			if err != nil {
				http.Error(w, "asset_unavailable", http.StatusServiceUnavailable)
				return
			}
			if asset.path == "/workspace-config.js" && r.cfg.HistoryEnabled {
				data = []byte(strings.Replace(string(data), "const FINRUN_HISTORY_PRIMARY = false;", "const FINRUN_HISTORY_PRIMARY = true;", 1))
				if r.cfg.ResearchV28Enabled && !r.cfg.HistoryLiveValidation {
					mode := "mock"
					if r.modelMode() == "live" {
						mode = "live"
					}
					data = []byte(strings.Replace(string(data), `const FINRUN_RESEARCH_MODE = "";`, `const FINRUN_RESEARCH_MODE = "`+mode+`";`, 1))
				}
			}
			w.Header().Set("Content-Type", asset.kind)
			w.Header().Set("Content-Length", strconv.Itoa(len(data)))
			w.Header().Set("Cache-Control", "no-store")
			w.Header().Set("X-Content-Type-Options", "nosniff")
			w.Header().Set("Referrer-Policy", "no-referrer")
			w.Header().Set("Content-Security-Policy", "default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; connect-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'; object-src 'none'")
			w.WriteHeader(http.StatusOK)
			if q.Method != http.MethodHead {
				_, _ = w.Write(data)
			}
		})
	}
}
