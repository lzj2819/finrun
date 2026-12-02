package dataapi

import (
	"context"
	"encoding/json"
	"io"
	"net/http"
	"reflect"
	"strings"
	"testing"
)

func TestBeginCheckSendsOnlyFixedKindPayloadAndAuthenticatedGeneration(t *testing.T) {
	c := testClient(t)
	sent := 0
	c.http.Transport = transportFunc(func(req *http.Request) (*http.Response, error) {
		sent++
		if req.Method != http.MethodPost || req.URL.Path != "/v1/operations" || req.URL.RawQuery != "" {
			t.Error("monitor check did not use the fixed POST endpoint")
		}
		if req.Header.Get("X-FinRun-Token") != strings.Repeat("x", 32) || req.Header.Get("X-FinRun-Instance") != "instance.test" || req.Header.Get("Content-Type") != "application/json" {
			t.Error("monitor check lost its authentication or service generation")
		}
		raw, err := io.ReadAll(req.Body)
		if err != nil {
			t.Fatal(err)
		}
		var body map[string]any
		if err = json.Unmarshal(raw, &body); err != nil {
			t.Fatal(err)
		}
		want := map[string]any{"operation_id": "monitor-op", "kind": "check_version", "timeout_seconds": float64(120),
			"payload": map[string]any{"code": "600519.SH", "snapshot_id": "check-snapshot"}}
		if !reflect.DeepEqual(body, want) {
			t.Fatalf("check request differs from the fixed Python contract: %#v", body)
		}
		return response(http.StatusAccepted, `{"schema_version":"0.2.0","instance_id":"instance.test","operation_id":"monitor-op","kind":"check_version","status":"queued","exit_confirmed":false}`), nil
	})
	view, err := c.BeginCheck(context.Background(), "monitor-op", "600519.SH", "check-snapshot")
	if err != nil || sent != 1 || view.Kind != "check_version" || view.ExitConfirmed || view.Status != "queued" {
		t.Fatalf("check admission response was not preserved: %#v, %v", view, err)
	}
	// Invalid local identifiers do not reach the source service at all.
	if _, err = c.BeginCheck(context.Background(), "../outside", "600519", "check-snapshot"); err == nil || sent != 1 {
		t.Fatal("invalid check operation was dispatched")
	}
}

func TestMonitorNotDispatchedIsNarrowAndBoundToTheExpectedInstance(t *testing.T) {
	cases := []struct {
		name, code, instance, expected string
		status                         int
		want                           bool
	}{
		{"input boundary", "INVALID_INPUT", "instance.test", "instance.test", 422, true},
		{"JSON boundary", "INVALID_JSON", "instance.test", "instance.test", 422, true},
		{"size boundary", "REQUEST_TOO_LARGE", "instance.test", "instance.test", 413, true},
		{"unacked capacity", "OPERATION_CAPACITY", "instance.test", "instance.test", 429, true},
		{"lifetime capacity", "ID_CAPACITY_EXHAUSTED", "instance.test", "instance.test", 429, true},
		{"capacity wrong generation", "OPERATION_CAPACITY", "another.instance", "instance.test", 429, false},
		{"capacity no generation", "OPERATION_CAPACITY", "", "instance.test", 429, false},
		{"missing expected generation", "OPERATION_CAPACITY", "instance.test", "", 429, false},
		{"input wrong generation", "INVALID_INPUT", "another.instance", "instance.test", 422, false},
		{"conflict may be executing", "IDEMPOTENCY_CONFLICT", "instance.test", "instance.test", 409, false},
		{"ACK tombstone is old execution", "OPERATION_ACKED", "instance.test", "instance.test", 410, false},
		{"unknown is not stopped", "OPERATION_UNKNOWN", "instance.test", "instance.test", 404, false},
		{"capacity wrong status", "OPERATION_CAPACITY", "instance.test", "instance.test", 409, false},
		{"JSON wrong status", "INVALID_JSON", "instance.test", "instance.test", 500, false},
		{"unclassified rate limit", "SOURCE_RATE_LIMITED", "instance.test", "instance.test", 429, false},
		{"source HTTP failure", "SOURCE_HTTP_ERROR", "instance.test", "instance.test", 502, false},
		{"unauthenticated", "UNAUTHORIZED", "instance.test", "instance.test", 401, false},
		{"service stopping outside audited scope", "SERVICE_STOPPING", "instance.test", "instance.test", 503, false},
	}
	for _, item := range cases {
		t.Run(item.name, func(t *testing.T) {
			failure := &ServiceError{Status: item.status, Code: item.code, InstanceID: item.instance}
			if got := failure.MonitorNotDispatched(item.expected); got != item.want {
				t.Fatalf("classified non-dispatch=%t, want %t", got, item.want)
			}
		})
	}
}
