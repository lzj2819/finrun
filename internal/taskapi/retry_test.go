package taskapi

import (
	"context"
	"testing"
)

type retryFixture struct{ *fakeStore }

func (f *retryFixture) Retry(c context.Context, o, id, k string) (Run, bool, error) {
	v, e := f.Get(c, o, id)
	if e != nil {
		return v, false, e
	}
	v.ID = "child"
	v.RetryOf = id
	return v, false, nil
}
func TestRetryOwnerExactInputOriginAndCSRF(t *testing.T) {
	f := fixture(t)
	var e error
	f.handler, e = New(f.cfg, &retryFixture{f.store}, f.sessions)
	if e != nil {
		t.Fatal(e)
	}
	a, csrf := localSession(t, f)
	for _, x := range []struct {
		path, body, csrf, origin string
		want                     int
	}{
		{"run-a", `{"request_key":"k"}`, csrf, origin, 201}, {"run-b", `{"request_key":"k"}`, csrf, origin, 404},
		{"run-a", `{"request_key":"k"}`, "", origin, 403}, {"run-a", `{"request_key":"k"}`, csrf, "http://attacker.invalid", 403},
		{"run-a", `{}`, csrf, origin, 400}, {"run-a", `{"request_key":"k","owner":"bob"}`, csrf, origin, 400},
	} {
		w := req(t, f.handler, "POST", "/v1/runs/"+x.path+"/retry", x.body, a, x.csrf, x.origin)
		if w.Code != x.want {
			t.Fatalf("got %d want %d", w.Code, x.want)
		}
	}
}
