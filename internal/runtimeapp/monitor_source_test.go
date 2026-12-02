package runtimeapp

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"

	"finrun/internal/taskstore"
)

func TestPGMonitorCapacityRejectionJournalsNoDispatchWithoutFakeACK(t *testing.T) {
	ctx, r, _ := regressionRuntime(t)
	var posts, stops atomic.Int32
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, q *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		if q.URL.Path == "/healthz" {
			_ = json.NewEncoder(w).Encode(map[string]string{"instance_id": "monitor-source-instance"})
			return
		}
		if q.Method == "POST" {
			posts.Add(1)
			w.WriteHeader(429)
			_ = json.NewEncoder(w).Encode(map[string]any{"instance_id": "monitor-source-instance", "error": map[string]string{"code": "OPERATION_CAPACITY"}})
			return
		}
		stops.Add(1)
		w.WriteHeader(404)
	}))
	defer server.Close()
	r.cfg.DataURL = server.URL
	r.cfg.DataToken = strings.Repeat("x", 32)
	m, _, e := r.tasks.CreateMonitor(ctx, "regression-owner", taskstore.MonitorInput{CompanyCode: "600519", SourceMode: "online", Config: monitorConfig()}, nil)
	if e != nil {
		t.Fatal(e)
	}
	c, _, e := r.tasks.BeginMonitorCheck(ctx, m.OwnerID, m.ID, "create")
	if e != nil {
		t.Fatal(e)
	}
	if e = r.processMonitorCheck(ctx, c); e != nil {
		t.Fatal(e)
	}
	var exited, notDispatched, acked bool
	var status, code string
	e = r.pool.QueryRow(ctx, `SELECT execution_exited,not_dispatched,acked,status,error_code FROM app.monitor_checks WHERE id=$1`, c.ID).Scan(&exited, &notDispatched, &acked, &status, &code)
	if e != nil || !exited || !notDispatched || acked || status != "failed" || code != "OPERATION_CAPACITY" || posts.Load() != 1 || stops.Load() != 0 {
		t.Fatal("known rejection became UNKNOWN or claimed a remote ACK", e)
	}
}

func TestPGMonitorUnknownSourceNeverRedispatchesOrFinishes(t *testing.T) {
	ctx, r, _ := regressionRuntime(t)
	var posts atomic.Int32
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, q *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		if q.URL.Path == "/healthz" {
			_ = json.NewEncoder(w).Encode(map[string]string{"instance_id": "monitor-source-instance"})
			return
		}
		if q.Method == "POST" {
			posts.Add(1)
			w.WriteHeader(503)
		} else {
			w.WriteHeader(404)
		}
		_ = json.NewEncoder(w).Encode(map[string]any{"instance_id": "monitor-source-instance", "error": map[string]string{"code": "OPERATION_NOT_FOUND"}})
	}))
	defer server.Close()
	r.cfg.DataURL = server.URL
	r.cfg.DataToken = strings.Repeat("x", 32)
	m, _, e := r.tasks.CreateMonitor(ctx, "regression-owner", taskstore.MonitorInput{CompanyCode: "600519", SourceMode: "online", Config: monitorConfig()}, nil)
	if e != nil {
		t.Fatal(e)
	}
	c, _, e := r.tasks.BeginMonitorCheck(ctx, m.OwnerID, m.ID, "create")
	if e != nil {
		t.Fatal(e)
	}
	if e = r.processMonitorCheck(ctx, c); e == nil {
		t.Fatal("ambiguous POST + 404 treated as exit")
	}
	open, e := r.tasks.ListOpenChecks(ctx)
	if e != nil || len(open) != 1 || open[0].ExecutionExited {
		t.Fatal("unknown source released subscription check", e)
	}
	restarted := &Runtime{cfg: r.cfg, pool: r.pool, tasks: r.tasks, files: r.files}
	if e = restarted.processMonitorCheck(ctx, open[0]); e == nil {
		t.Fatal("restart invented a known exit")
	}
	same, created, e := r.tasks.BeginMonitorCheck(ctx, m.OwnerID, m.ID, "manual")
	if e != nil || created || same.ID != c.ID || posts.Load() != 1 {
		t.Fatal("unknown source check was blindly dispatched again", e)
	}
}

func TestPGMonitorSavedTerminalRetriesOnlyACKAfterControllerRestart(t *testing.T) {
	ctx, r, _ := regressionRuntime(t)
	var posts, acks, gets atomic.Int32
	instance := "monitor-source-instance"
	var terminal map[string]any
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, q *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		if q.URL.Path == "/healthz" {
			_ = json.NewEncoder(w).Encode(map[string]string{"instance_id": instance})
			return
		}
		if strings.HasSuffix(q.URL.Path, "/ack") {
			if acks.Add(1) == 1 {
				w.WriteHeader(503)
				_ = json.NewEncoder(w).Encode(map[string]any{"instance_id": instance, "error": map[string]string{"code": "TEMPORARY_ACK_FAILURE"}})
				return
			}
			_ = json.NewEncoder(w).Encode(map[string]any{"instance_id": instance, "operation_id": terminal["operation_id"], "acked": true})
			return
		}
		if q.Method == "POST" {
			posts.Add(1)
			var body map[string]any
			_ = json.NewDecoder(q.Body).Decode(&body)
			ann := monitorFixtureCase(t, "waiting")["announcement"]
			terminal = map[string]any{"schema_version": "0.2.0", "instance_id": instance, "operation_id": body["operation_id"], "kind": "check_version", "status": "completed", "exit_confirmed": true, "receipt_sha256": strings.Repeat("d", 64), "result": map[string]any{"schema_version": "0.3.0", "availability": "waiting_data", "announcement": ann, "error_code": "LATEST_DATA_PENDING"}}
			_ = json.NewEncoder(w).Encode(terminal)
			return
		}
		gets.Add(1)
		w.WriteHeader(404)
	}))
	defer server.Close()
	r.cfg.DataURL = server.URL
	r.cfg.DataToken = strings.Repeat("x", 32)
	m, _, e := r.tasks.CreateMonitor(ctx, "regression-owner", taskstore.MonitorInput{CompanyCode: "600519", SourceMode: "online", Config: monitorConfig()}, nil)
	if e != nil {
		t.Fatal(e)
	}
	c, _, e := r.tasks.BeginMonitorCheck(ctx, m.OwnerID, m.ID, "create")
	if e != nil {
		t.Fatal(e)
	}
	if e = r.processMonitorCheck(ctx, c); e == nil {
		t.Fatal("failed ACK was hidden")
	}
	open, e := r.tasks.ListOpenChecks(ctx)
	if e != nil || len(open) != 1 || !open[0].ExecutionExited || open[0].ACKed || open[0].ResultRef == "" {
		t.Fatal("terminal not journaled before ACK", e)
	}
	savedRef := open[0].ResultRef
	restarted := &Runtime{cfg: r.cfg, pool: r.pool, tasks: r.tasks, files: r.files}
	if e = restarted.processMonitorCheck(ctx, open[0]); e != nil {
		t.Fatal(e)
	}
	if posts.Load() != 1 || acks.Load() != 2 || gets.Load() != 0 {
		t.Fatal("saved terminal recovery queried source again")
	}
	var resultRef string
	var status string
	var acked bool
	if e = r.pool.QueryRow(ctx, `SELECT result_ref,status,acked FROM app.monitor_checks WHERE id=$1`, c.ID).Scan(&resultRef, &status, &acked); e != nil || resultRef != savedRef || status != "succeeded" || !acked {
		t.Fatal("saved terminal or ACK state was replaced", e)
	}
}
