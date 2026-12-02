package taskapi

import (
	"context"
	"testing"
)

type controlledStore struct {
	*fakeStore
	controlErr error
	calls      int
}

func (f *controlledStore) Control(ctx context.Context, owner, id, action string) (Run, error) {
	run, e := f.Get(ctx, owner, id)
	if e != nil {
		return run, e
	}
	if f.controlErr != nil {
		return run, f.controlErr
	}
	f.calls++
	run.Status = "running"
	run.ControlIntent = "pause"
	return run, nil
}
func (f *controlledStore) Checkpoint(ctx context.Context, owner, id string) (map[string]any, error) {
	if _, e := f.Get(ctx, owner, id); e != nil {
		return nil, e
	}
	return map[string]any{"run_id": id, "exists": true, "can_resume": false}, nil
}
func TestControlsRequireOwnerCSRFAndEmptyInput(t *testing.T) {
	f := fixture(t)
	s := &controlledStore{fakeStore: f.store}
	var e error
	f.handler, e = New(f.cfg, s, f.sessions)
	if e != nil {
		t.Fatal(e)
	}
	a, csrf := localSession(t, f)
	for _, item := range []struct {
		path, body, csrf, origin string
		want                     int
	}{
		{"/v1/runs/run-a/pause", "{}", csrf, origin, 202},
		{"/v1/runs/run-b/cancel", "{}", csrf, origin, 404},
		{"/v1/runs/run-a/resume", "{}", "", origin, 403},
		{"/v1/runs/run-a/pause", "{}", csrf, "http://attacker.invalid", 403},
		{"/v1/runs/run-a/pause", `{"owner":"local-b"}`, csrf, origin, 400},
		{"/v1/runs/run-a/cancel", "{}{}", csrf, origin, 400},
	} {
		w := req(t, f.handler, "POST", item.path, item.body, a, item.csrf, item.origin)
		if w.Code != item.want {
			t.Fatalf("%s got %d want %d", item.path, w.Code, item.want)
		}
	}
	if s.calls != 1 {
		t.Fatal("rejected control reached repository")
	}
	for _, item := range []struct {
		path string
		want int
	}{{"/v1/runs/run-a/checkpoint", 200}, {"/v1/runs/run-b/checkpoint", 404}, {"/v1/runs/run-a/checkpoint?dsn=ignored", 400}} {
		if w := req(t, f.handler, "GET", item.path, "", a, "", ""); w.Code != item.want {
			t.Fatalf("checkpoint %s status %d", item.path, w.Code)
		}
	}
}
func TestControlErrorsHaveStablePublicClassification(t *testing.T) {
	f := fixture(t)
	s := &controlledStore{fakeStore: f.store}
	var e error
	f.handler, e = New(f.cfg, s, f.sessions)
	if e != nil {
		t.Fatal(e)
	}
	a, csrf := localSession(t, f)
	for _, err := range []error{ErrControlConflict, ErrRecoveryNotReady, ErrBudget} {
		s.controlErr = err
		w := req(t, f.handler, "POST", "/v1/runs/run-a/resume", "{}", a, csrf, origin)
		if w.Code != 409 {
			t.Fatalf("%v got %d", err, w.Code)
		}
	}
}
