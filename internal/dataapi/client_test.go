package dataapi

import (
	"context"
	"io"
	"net/http"
	"strings"
	"testing"
)

type transportFunc func(*http.Request) (*http.Response, error)

func (f transportFunc) RoundTrip(r *http.Request) (*http.Response, error) { return f(r) }
func response(status int, raw string) *http.Response {
	return &http.Response{StatusCode: status, Body: io.NopCloser(strings.NewReader(raw)), Header: http.Header{}}
}
func testClient(t *testing.T) *Client {
	t.Helper()
	c, err := New("http://127.0.0.1:8090", strings.Repeat("x", 32))
	if err != nil {
		t.Fatal(err)
	}
	c.instance = "instance.test"
	return c
}
func TestUnknownDoesNotConfirmExit(t *testing.T) {
	c := testClient(t)
	c.http.Transport = transportFunc(func(r *http.Request) (*http.Response, error) {
		if r.Header.Get("X-FinRun-Instance") != "instance.test" {
			t.Error("missing generation")
		}
		return response(404, `{"instance_id":"instance.test","exit_confirmed":false,"error":{"code":"OPERATION_UNKNOWN"}}`), nil
	})
	v, err := c.Get(context.Background(), "op.1")
	if err == nil || v.ExitConfirmed {
		t.Fatal("404 interpreted as stopped")
	}
}
func TestRejectChangedInstanceAndDuplicateJSON(t *testing.T) {
	for _, raw := range []string{`{"schema_version":"0.2.0","instance_id":"new.instance","operation_id":"op.1","status":"completed","exit_confirmed":true}`, `{"schema_version":"0.2.0","instance_id":"instance.test","operation_id":"op.1","status":"running","status":"completed","exit_confirmed":true}`} {
		c := testClient(t)
		c.http.Transport = transportFunc(func(*http.Request) (*http.Response, error) { return response(200, raw), nil })
		if view, err := c.Get(context.Background(), "op.1"); err == nil || view.ExitConfirmed {
			t.Fatal("accepted ambiguous identity")
		}
	}
}
func TestAckRequiresTerminalIdentity(t *testing.T) {
	c := testClient(t)
	sent := 0
	c.http.Transport = transportFunc(func(r *http.Request) (*http.Response, error) {
		sent++
		if r.Header.Get("X-FinRun-Token") != strings.Repeat("x", 32) {
			t.Error("missing auth")
		}
		return response(200, `{"instance_id":"instance.test","operation_id":"op.1","acked":true}`), nil
	})
	v := View{InstanceID: "instance.test", OperationID: "op.1", Status: "running", ReceiptSHA256: strings.Repeat("a", 64)}
	if c.Ack(context.Background(), v) == nil || sent != 0 {
		t.Fatal("ACK before stop proof")
	}
	v.Status = "completed"
	v.ExitConfirmed = true
	if err := c.Ack(context.Background(), v); err != nil || sent != 1 {
		t.Fatal(err)
	}
}
func TestTrustedServiceURLBoundary(t *testing.T) {
	for _, base := range []string{"http://example.com", "http://user:password@localhost:8090", "http://localhost:8090/a", "http://localhost:8090?url=x"} {
		if _, err := New(base, strings.Repeat("x", 32)); err == nil {
			t.Fatal("accepted untrusted service URL")
		}
	}
}

func TestAdmissionConflictIsDistinguishedFromUnknownTransport(t *testing.T) {
	c := testClient(t)
	c.http.Transport = transportFunc(func(*http.Request) (*http.Response, error) {
		return response(409, `{"error":{"code":"IDEMPOTENCY_CONFLICT"},"exit_confirmed":false}`), nil
	})
	_, err := c.Begin(context.Background(), "op.1", "600519", "snapshot.1", 120)
	failure, ok := err.(*ServiceError)
	if !ok || !failure.AdmissionRejected() {
		t.Fatal("lost explicit admission rejection")
	}
	if (&ServiceError{Status: 502, Code: "UNCLASSIFIED_HTTP_ERROR"}).AdmissionRejected() {
		t.Fatal("unknown server result treated as rejected")
	}
}
