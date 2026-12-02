package runtimeapp

import (
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"

	"finrun/internal/snapshot"
)

func TestPGDataValidationRejectionDoesNotBecomeUnknown(t *testing.T) {
	for _, tc := range []struct {
		name, instance string
		status         int
		proven         bool
	}{
		{"same_instance_validation", "data-fixture", 422, true},
		{"other_instance_validation", "other-instance", 422, false},
		{"ambiguous_server_failure", "data-fixture", 503, false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			ctx, r, a := regressionRuntime(t)
			a.Run.SourceMode, a.Run.CompanyCode, a.Run.ExchangeHint = "online", "600519", "SH"
			var posts, cancels atomic.Int32
			srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, q *http.Request) {
				w.Header().Set("Content-Type", "application/json")
				switch {
				case q.URL.Path == "/healthz":
					fmt.Fprint(w, `{"schema_version":"0.2.0","instance_id":"data-fixture"}`)
				case q.Method == http.MethodPost && q.URL.Path == "/v1/operations":
					posts.Add(1)
					var body struct {
						Payload map[string]string `json:"payload"`
					}
					if json.NewDecoder(q.Body).Decode(&body) != nil || body.Payload["code"] != "600519.SH" {
						t.Error("exchange constraint was dropped")
					}
					w.WriteHeader(tc.status)
					fmt.Fprintf(w, `{"instance_id":%q,"error":{"code":"INVALID_INPUT"},"exit_confirmed":false}`, tc.instance)
				case q.Method == http.MethodDelete:
					cancels.Add(1)
					w.WriteHeader(404)
					fmt.Fprint(w, `{"instance_id":"data-fixture","error":{"code":"OPERATION_UNKNOWN"},"exit_confirmed":false}`)
				default:
					t.Error("unexpected source request")
					w.WriteHeader(500)
				}
			}))
			defer srv.Close()
			r.cfg.DataURL, r.cfg.DataToken = srv.URL, strings.Repeat("s", 32)
			if _, err := r.fetch(r.active, a); err == nil {
				t.Fatal("rejected POST was treated as successful fetch")
			}
			if posts.Load() != 1 {
				t.Fatal("source POST was repeated")
			}
			pending, err := r.tasks.PendingOperations(ctx, a.ID)
			if err != nil {
				t.Fatal(err)
			}
			var status, ref string
			var exited bool
			if err = r.pool.QueryRow(ctx, `SELECT status,result_ref,execution_exited FROM app.operations WHERE attempt_id=$1`, a.ID).Scan(&status, &ref, &exited); err != nil {
				t.Fatal(err)
			}
			if tc.proven {
				if len(pending) != 0 || cancels.Load() != 0 || status != "failed" || !exited || ref == "" {
					t.Fatal("pre-create rejection lost its no-dispatch proof")
				}
				raw, err := r.load(ctx, a, ref)
				if err != nil {
					t.Fatal(err)
				}
				obj, err := snapshot.DecodeObject(raw)
				if err != nil || obj["execution_dispatched"] != false {
					t.Fatal("rejection artifact missing")
				}
			} else if len(pending) != 1 || cancels.Load() != 1 || status != "unknown" || exited {
				t.Fatal("ambiguous execution was incorrectly released")
			}
		})
	}
}
