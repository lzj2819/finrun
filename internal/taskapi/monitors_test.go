package taskapi

import (
	"context"
	"encoding/json"
	"errors"
	"net/http"
	"strings"
	"testing"
	"time"
)

type monitorFake struct {
	*fakeStore
	rows       map[string]Monitor
	owners     map[string]string
	created    []MonitorCreateInput
	mutations  int
	eventCalls int
	after      int64
	limit      int
	replay     bool
	err        error
	versions   []MonitorVersion
	listRows   []Monitor
}

func monitorFixture(t *testing.T) (*apiFixture, *monitorFake) {
	t.Helper()
	f := fixture(t)
	m := &monitorFake{fakeStore: f.store, rows: map[string]Monitor{"mon-a": {ID: "mon-a", Code: "600519", SourceMode: "online", Enabled: true}, "mon-b": {ID: "mon-b", Code: "000000", SourceMode: "sample", Enabled: true}}, owners: map[string]string{"mon-a": "local-a", "mon-b": "local-b"}}
	var err error
	f.handler, err = New(f.cfg, m, f.sessions)
	if err != nil {
		t.Fatal(err)
	}
	return f, m
}
func (m *monitorFake) owned(owner, id string) (Monitor, error) {
	if m.owners[id] != owner {
		return Monitor{}, ErrNotFound
	}
	return m.rows[id], nil
}
func (m *monitorFake) CreateMonitor(_ context.Context, owner string, in MonitorCreateInput) (Monitor, bool, error) {
	m.created = append(m.created, in)
	if m.err != nil {
		return Monitor{}, false, m.err
	}
	return m.rows["mon-a"], m.replay, nil
}
func (m *monitorFake) ListMonitors(_ context.Context, owner string, removed bool) (MonitorList, error) {
	rows := m.listRows
	if rows == nil {
		for id, item := range m.rows {
			if m.owners[id] == owner && (removed || item.RemovedAt == nil) {
				rows = append(rows, item)
			}
		}
	}
	return MonitorList{Monitors: rows, CapacityUsed: 1}, m.err
}
func (m *monitorFake) GetMonitor(_ context.Context, owner, id string) (MonitorDetail, error) {
	item, err := m.owned(owner, id)
	return MonitorDetail{Monitor: item, Versions: m.versions}, err
}
func (m *monitorFake) MonitorEvents(_ context.Context, owner, id string, after int64, limit int) ([]Event, error) {
	m.eventCalls++
	m.after, m.limit = after, limit
	return nil, m.err
}
func (m *monitorFake) CheckMonitor(_ context.Context, owner, id string) (Monitor, MonitorCheck, error) {
	item, err := m.owned(owner, id)
	if err != nil {
		return item, MonitorCheck{}, err
	}
	m.mutations++
	return item, MonitorCheck{ID: "check-a", MonitorID: id, Status: "queued"}, m.err
}
func (m *monitorFake) SetMonitorEnabled(_ context.Context, owner, id string, enabled bool) (Monitor, error) {
	item, err := m.owned(owner, id)
	if err != nil {
		return item, err
	}
	m.mutations++
	item.Enabled = enabled
	m.rows[id] = item
	return item, m.err
}
func (m *monitorFake) RemoveMonitor(_ context.Context, owner, id string) (Monitor, error) {
	item, err := m.owned(owner, id)
	if err != nil {
		return item, err
	}
	m.mutations++
	now := time.Date(2026, 10, 16, 1, 0, 0, 0, time.UTC)
	item.RemovedAt, item.Enabled = &now, false
	m.rows[id] = item
	return item, m.err
}

func TestMonitorCreateNormalizesOnlySupportedPublicInputs(t *testing.T) {
	f, m := monitorFixture(t)
	a, csrf := localSession(t, f)
	for _, body := range []string{`{"code":" sz000858.SZ ","source_mode":"online","request_key":"create-a"}`, `{"code":"000000","source_mode":"sample","request_key":"sample-a"}`} {
		if w := req(t, f.handler, "POST", "/v1/monitors", body, a, csrf, origin); w.Code != 201 || w.Header().Get("Location") != "/v1/monitors/mon-a" {
			t.Fatalf("create status %d", w.Code)
		}
	}
	if len(m.created) != 2 || m.created[0].Code != "000858" || m.created[0].ExchangeHint != "SZ" || m.created[1].SourceMode != "sample" {
		t.Fatal("normalization lost company/mode identity")
	}
	m.replay = true
	if w := req(t, f.handler, "POST", "/v1/monitors", `{"code":"600519","source_mode":"online","request_key":"replay-a"}`, a, csrf, origin); w.Code != 200 || !strings.Contains(w.Body.String(), `"replayed":true`) {
		t.Fatal("existing subscription is not idempotent")
	}
	before := len(m.created)
	for _, body := range []string{`{"code":"SH000858.SZ","source_mode":"online","request_key":"x"}`, `{"code":"600519","source_mode":"sample","request_key":"x"}`, `{"code":"SZ000000","source_mode":"sample","request_key":"x"}`, `{"code":"600519","source_mode":"online","request_key":"x","owner":"local-b"}`, `{"code":"600519","source_mode":"online","request_key":"x","baseline_report_id":"r_b"}`, `{"code":"600519","source_mode":"online","request_key":"x","fixture_cursor":2}`, `{"code":"600519","source_mode":"online","request_key":"x","url":"http://private"}`, `{"Code":"600519","source_mode":"online","request_key":"x"}`, `{"code":"600519","code":"000000","source_mode":"online","request_key":"x"}`, `null`, `[]`} {
		if w := req(t, f.handler, "POST", "/v1/monitors", body, a, csrf, origin); w.Code != 400 {
			t.Fatalf("invalid creation accepted: %d", w.Code)
		}
	}
	if len(m.created) != before {
		t.Fatal("invalid input reached monitor provider")
	}
}

func TestMonitorMutationsEnforceOwnershipCSRFAndExactBodies(t *testing.T) {
	f, m := monitorFixture(t)
	a, csrf := localSession(t, f)
	for _, item := range []struct {
		method, path, body, csrf, origin string
		status                           int
	}{
		{"POST", "/v1/monitors/mon-a/check", "{}", csrf, origin, 202},
		{"PATCH", "/v1/monitors/mon-a", `{"enabled":false}`, csrf, origin, 200},
		{"PATCH", "/v1/monitors/mon-a", `{"enabled":true}`, csrf, origin, 200},
		{"DELETE", "/v1/monitors/mon-a", "{}", csrf, origin, 200},
		{"POST", "/v1/monitors/mon-b/check", "{}", csrf, origin, 404},
		{"PATCH", "/v1/monitors/mon-b", `{"enabled":false}`, csrf, origin, 404},
		{"DELETE", "/v1/monitors/mon-b", "{}", csrf, origin, 404},
		{"POST", "/v1/monitors/mon-a/check", "{}", "", origin, 403},
		{"PATCH", "/v1/monitors/mon-a", `{"enabled":false}`, csrf, "http://foreign.invalid", 403},
		{"PATCH", "/v1/monitors/mon-a", `{}`, csrf, origin, 400},
		{"PATCH", "/v1/monitors/mon-a", `{"enabled":null}`, csrf, origin, 400},
		{"PATCH", "/v1/monitors/mon-a", `{"enabled":"true"}`, csrf, origin, 400},
		{"PATCH", "/v1/monitors/mon-a", `{"enabled":true,"enabled":false}`, csrf, origin, 400},
		{"POST", "/v1/monitors/mon-a/check", `{"force":true}`, csrf, origin, 400},
		{"DELETE", "/v1/monitors/mon-a", `{} {}`, csrf, origin, 400},
		{"POST", "/v1/monitors/mon-a/check?force=true", `{}`, csrf, origin, 400},
	} {
		w := req(t, f.handler, item.method, item.path, item.body, a, item.csrf, item.origin)
		if w.Code != item.status {
			t.Fatalf("%s %s: status %d want %d", item.method, item.path, w.Code, item.status)
		}
	}
	if m.mutations != 4 {
		t.Fatal("rejected mutation reached provider")
	}
	if w := req(t, f.handler, "GET", "/v1/monitors/mon-a", "", a, "", ""); w.Code != 200 || !strings.Contains(w.Body.String(), "removed_at") {
		t.Fatal("soft removal hid owned history")
	}
}

func TestMonitorReadsBoundHistoryAndCheckOwnershipBeforeEmptyEvents(t *testing.T) {
	f, m := monitorFixture(t)
	a, _ := localSession(t, f)
	m.versions = make([]MonitorVersion, 25)
	for i := range m.versions {
		m.versions[i].ID = "version"
	}
	w := req(t, f.handler, "GET", "/v1/monitors/mon-a", "", a, "", "")
	var detail MonitorDetail
	if json.Unmarshal(w.Body.Bytes(), &detail) != nil || len(detail.Versions) != 20 {
		t.Fatal("detail versions are not bounded")
	}
	for _, item := range []struct {
		path   string
		status int
	}{{"/v1/monitors?include_removed=true", 200}, {"/v1/monitors?include_removed=false", 200}, {"/v1/monitors?include_removed=1", 400}, {"/v1/monitors?include_removed=true&include_removed=false", 400}, {"/v1/monitors?owner=local-b", 400}, {"/v1/monitors/mon-b", 404}, {"/v1/monitors/mon-a?state=true", 400}, {"/v1/monitors/mon-b/events", 404}, {"/v1/monitors/mon-a/events?owner=b&after=1", 400}, {"/v1/monitors/mon-a/events?after=-1", 400}, {"/v1/monitors/mon-a/events?limit=101", 400}} {
		if w := req(t, f.handler, "GET", item.path, "", a, "", ""); w.Code != item.status {
			t.Fatalf("%s status %d", item.path, w.Code)
		}
	}
	if m.eventCalls != 0 {
		t.Fatal("hidden/invalid events reached provider")
	}
	w = req(t, f.handler, "GET", "/v1/monitors/mon-a/events?after=4&limit=3", "", a, "", "")
	if w.Code != 200 || !strings.Contains(w.Body.String(), `"events":[]`) || m.after != 4 || m.limit != 3 {
		t.Fatal("event pagination identity changed")
	}
	m.listRows = make([]Monitor, 101)
	w = req(t, f.handler, "GET", "/v1/monitors", "", a, "", "")
	var list MonitorList
	if json.Unmarshal(w.Body.Bytes(), &list) != nil || len(list.Monitors) != 100 || list.CapacityLimit != 10 {
		t.Fatal("list/capacity output is not bounded")
	}
}

func TestMonitorErrorsExposeStableCooldownAndCapacityWithoutRawDetails(t *testing.T) {
	f, m := monitorFixture(t)
	a, csrf := localSession(t, f)
	next := f.now.Add(37 * time.Second)
	for _, item := range []struct {
		err    error
		status int
		code   string
	}{{ErrMonitorLimit, 409, "monitor_limit_reached"}, {&MonitorCooldownError{RetryAfterSeconds: 37, NextManualCheckAt: next}, 429, "monitor_cooldown"}, {ErrMonitorPaused, 409, "monitor_paused"}, {ErrMonitorRemoved, 409, "monitor_removed"}, {ErrMonitorConflict, 409, "monitor_conflict"}, {ErrMonitorUnavailable, 503, "monitor_unavailable"}, {errors.New("private-db-error-secret"), 503, "store_unavailable"}} {
		m.err = item.err
		w := req(t, f.handler, "POST", "/v1/monitors/mon-a/check", "{}", a, csrf, origin)
		if w.Code != item.status || !strings.Contains(w.Body.String(), item.code) || strings.Contains(w.Body.String(), "private-db-error-secret") {
			t.Fatalf("unexpected error mapping %d", w.Code)
		}
		if item.status == 429 && (w.Header().Get("Retry-After") != "37" || !strings.Contains(w.Body.String(), "next_manual_check_at")) {
			t.Fatal("cooldown lacks server retry guidance")
		}
	}
}

func TestMonitorRoutesRemainOptionalForTaskOnlyStore(t *testing.T) {
	f := fixture(t)
	a, csrf := localSession(t, f)
	if w := req(t, f.handler, "GET", "/v1/monitors", "", a, "", ""); w.Code != 404 {
		t.Fatal("task-only store exposes monitoring")
	}
	if w := req(t, f.handler, "POST", "/v1/monitors", `{"code":"000000","source_mode":"sample","request_key":"x"}`, a, csrf, origin); w.Code != http.StatusNotFound {
		t.Fatal("optional provider missing should fail closed")
	}
}
