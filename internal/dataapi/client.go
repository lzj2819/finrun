// Package dataapi handles the trusted finance service protocol. It does not
// treat a missing operation or an expired deadline as evidence of termination.
package dataapi

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"strings"
	"time"

	"finrun/internal/snapshot"
)

type Client struct {
	base, token, instance string
	http                  *http.Client
}

// ServiceError preserves a stable protocol error code without reflecting an
// upstream body or token. Only explicit admission rejection excludes a POST's
// side effect; transport failures leave acceptance UNKNOWN.
type ServiceError struct {
	Status     int
	Code       string
	InstanceID string
}

func (e *ServiceError) Error() string {
	return fmt.Sprintf("data service HTTP %d / %s (operation exit UNKNOWN)", e.Status, e.Code)
}
func (e *ServiceError) AdmissionRejected() bool {
	switch e.Code {
	case "IDEMPOTENCY_CONFLICT", "INVALID_INPUT", "INVALID_JSON", "REQUEST_TOO_LARGE", "OPERATION_ACKED", "OPERATION_CAPACITY", "ID_CAPACITY_EXHAUSTED", "UNAUTHORIZED", "INSTANCE_MISMATCH", "SERVICE_STOPPING":
		return true
	}
	return false
}

// ValidationRejected is narrower than AdmissionRejected: a conflict or an ACK
// tombstone can refer to an existing physical execution. Only these same-instance
// input-boundary responses prove this first POST never reached submit/create.
func (e *ServiceError) ValidationRejected(instance string) bool {
	if instance == "" || e.InstanceID != instance {
		return false
	}
	return (e.Status == 422 && (e.Code == "INVALID_INPUT" || e.Code == "INVALID_JSON")) || (e.Status == 413 && e.Code == "REQUEST_TOO_LARGE")
}

type View struct {
	SchemaVersion   string          `json:"schema_version"`
	InstanceID      string          `json:"instance_id"`
	OperationID     string          `json:"operation_id"`
	Kind            string          `json:"kind"`
	Status          string          `json:"status"`
	InputHash       string          `json:"input_hash"`
	ExitConfirmed   bool            `json:"exit_confirmed"`
	CancelRequested bool            `json:"cancel_requested"`
	Result          json.RawMessage `json:"result"`
	Error           json.RawMessage `json:"error"`
	ReceiptSHA256   string          `json:"receipt_sha256"`
	Raw             json.RawMessage `json:"-"`
}

func New(base, token string) (*Client, error) {
	u, err := url.Parse(base)
	if err != nil || u.User != nil || u.RawQuery != "" || u.Fragment != "" || u.Path != "" && u.Path != "/" || u.Scheme != "http" && u.Scheme != "https" {
		return nil, errors.New("invalid trusted data service base URL")
	}
	if u.Hostname() != "127.0.0.1" && u.Hostname() != "localhost" && u.Hostname() != "finance-data" {
		return nil, errors.New("data service must be the configured local/internal endpoint")
	}
	if len(token) < 24 || len(token) > 512 || strings.ContainsAny(token, "\r\n") {
		return nil, errors.New("missing or invalid service token")
	}
	return &Client{base: strings.TrimRight(base, "/"), token: token, http: &http.Client{Timeout: 20 * time.Second, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}}, nil
}

func (c *Client) request(ctx context.Context, method, path string, body any) ([]byte, int, error) {
	var raw []byte
	var err error
	if body != nil {
		raw, err = json.Marshal(body)
		if err != nil {
			return nil, 0, err
		}
	}
	r, err := http.NewRequestWithContext(ctx, method, c.base+path, bytes.NewReader(raw))
	if err != nil {
		return nil, 0, err
	}
	if path != "/healthz" {
		r.Header.Set("X-FinRun-Token", c.token)
		r.Header.Set("X-FinRun-Instance", c.instance)
	}
	r.Header.Set("Content-Type", "application/json")
	resp, err := c.http.Do(r)
	if err != nil {
		return nil, 0, err
	}
	defer resp.Body.Close()
	result, err := io.ReadAll(io.LimitReader(resp.Body, snapshot.MaxEnvelopeBytes+1))
	if err != nil {
		return nil, resp.StatusCode, err
	}
	if len(result) > snapshot.MaxEnvelopeBytes {
		return nil, resp.StatusCode, errors.New("data service response exceeds limit")
	}
	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		code := "UNCLASSIFIED_HTTP_ERROR"
		var failure struct {
			InstanceID string `json:"instance_id"`
			Error      struct {
				Code string `json:"code"`
			} `json:"error"`
		}
		if _, parseErr := snapshot.DecodeObject(result); parseErr == nil && json.Unmarshal(result, &failure) == nil && len(failure.Error.Code) > 0 && len(failure.Error.Code) <= 64 {
			code = failure.Error.Code
		}
		return result, resp.StatusCode, &ServiceError{Status: resp.StatusCode, Code: code, InstanceID: failure.InstanceID}
	}
	if _, err = snapshot.DecodeObject(result); err != nil {
		return nil, resp.StatusCode, err
	}
	return result, resp.StatusCode, nil
}

func (c *Client) Connect(ctx context.Context) error {
	raw, _, err := c.request(ctx, http.MethodGet, "/healthz", nil)
	if err != nil {
		return err
	}
	var h struct {
		InstanceID string `json:"instance_id"`
	}
	if err = json.Unmarshal(raw, &h); err != nil {
		return err
	}
	if h.InstanceID == "" {
		return errors.New("data service has no instance identity")
	}
	c.instance = h.InstanceID
	return nil
}
func (c *Client) InstanceID() string { return c.instance }

func (c *Client) view(raw []byte, id string) (View, error) {
	var v View
	if err := json.Unmarshal(raw, &v); err != nil {
		return v, err
	}
	v.Raw = append([]byte{}, raw...)
	if v.InstanceID != c.instance || v.OperationID != id || v.SchemaVersion != "0.2.0" {
		return View{}, errors.New("operation identity mismatch (exit UNKNOWN)")
	}
	return v, nil
}
func Terminal(v View) bool {
	return v.ExitConfirmed && (v.Status == "completed" || v.Status == "failed" || v.Status == "cancelled")
}

func (c *Client) Begin(ctx context.Context, id, code, snapshotID string, timeout int) (View, error) {
	if c.instance == "" {
		return View{}, errors.New("connect to service before beginning operation")
	}
	if !validID(id) || !validID(snapshotID) || timeout < 1 || timeout > 120 {
		return View{}, errors.New("invalid operation parameters")
	}
	raw, _, err := c.request(ctx, http.MethodPost, "/v1/operations", map[string]any{"operation_id": id, "kind": "bundle", "payload": map[string]string{"code": code, "snapshot_id": snapshotID}, "timeout_seconds": timeout})
	if err != nil {
		return View{}, err
	}
	return c.view(raw, id)
}
func (c *Client) Get(ctx context.Context, id string) (View, error) {
	if !validID(id) {
		return View{}, errors.New("invalid operation id")
	}
	raw, _, err := c.request(ctx, http.MethodGet, "/v1/operations/"+id, nil)
	if err != nil {
		return View{}, err
	}
	return c.view(raw, id)
}
func (c *Client) Cancel(ctx context.Context, id string) (View, error) {
	if !validID(id) {
		return View{}, errors.New("invalid operation id")
	}
	raw, _, err := c.request(ctx, http.MethodDelete, "/v1/operations/"+id, nil)
	if err != nil {
		return View{}, err
	}
	return c.view(raw, id)
}
func (c *Client) Wait(ctx context.Context, id string) (View, error) {
	for {
		v, err := c.Get(ctx, id)
		if err != nil {
			return v, err
		}
		if Terminal(v) {
			return v, nil
		}
		select {
		case <-ctx.Done():
			return v, ctx.Err()
		case <-time.After(200 * time.Millisecond):
		}
	}
}
func (c *Client) Ack(ctx context.Context, v View) error {
	if !Terminal(v) || v.InstanceID != c.instance || !validID(v.OperationID) || len(v.ReceiptSHA256) != 64 {
		return errors.New("cannot ACK unconfirmed operation")
	}
	raw, _, err := c.request(ctx, http.MethodPost, "/v1/operations/"+v.OperationID+"/ack", map[string]string{"receipt_sha256": v.ReceiptSHA256})
	if err != nil {
		return err
	}
	var a struct {
		InstanceID  string `json:"instance_id"`
		OperationID string `json:"operation_id"`
		Acked       bool   `json:"acked"`
	}
	if json.Unmarshal(raw, &a) != nil || a.InstanceID != c.instance || a.OperationID != v.OperationID || !a.Acked {
		return errors.New("invalid ACK identity")
	}
	return nil
}
func validID(s string) bool {
	if len(s) < 1 || len(s) > 128 {
		return false
	}
	for i, r := range s {
		if r > 127 || !(r >= 'a' && r <= 'z' || r >= 'A' && r <= 'Z' || r >= '0' && r <= '9' || i > 0 && strings.ContainsRune("_.:-", r)) {
			return false
		}
	}
	return true
}
