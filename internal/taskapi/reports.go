package taskapi

import (
	"net/http"
	"strconv"
)

func (s *server) report(w http.ResponseWriter, r *http.Request, sess Session) {
	id, ok := pathID(w, r)
	if !ok {
		return
	}
	format := r.URL.Query().Get("format")
	if format == "" {
		format = "json"
	}
	if (format != "json" && format != "markdown") || len(r.URL.Query()) > 1 || len(r.URL.Query()["format"]) > 1 {
		fail(w, 400, "invalid_format")
		return
	}
	provider, ok := s.store.(ReportStore)
	if !ok {
		fail(w, 404, "not_found")
		return
	}
	item, e := provider.Report(r.Context(), sess.OwnerID, id, format)
	if e != nil {
		storeError(w, e)
		return
	}
	if len(item.Data) > maxArtifactBytes {
		fail(w, 503, "report_unavailable")
		return
	}
	mime := "application/json"
	extension := "json"
	if format == "markdown" {
		mime = "text/markdown; charset=utf-8"
		extension = "md"
	}
	w.Header().Set("Content-Type", mime)
	w.Header().Set("Content-Security-Policy", "default-src 'none'; sandbox")
	if r.URL.Query().Has("format") {
		w.Header().Set("Content-Disposition", `attachment; filename="finrun-`+id+`.`+extension+`"`)
	}
	w.Header().Set("Content-Length", strconv.Itoa(len(item.Data)))
	w.WriteHeader(200)
	_, _ = w.Write(item.Data)
}
