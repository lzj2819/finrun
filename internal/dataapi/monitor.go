package dataapi

import (
	"context"
	"errors"
	"net/http"
)

// These exact same-instance responses occur before a new record/task is
// created. Existing-ID conflicts and ACK tombstones never prove non-dispatch.
func (e *ServiceError) MonitorNotDispatched(instance string) bool {
	if e.ValidationRejected(instance) {
		return true
	}
	return instance != "" && e.InstanceID == instance && e.Status == http.StatusTooManyRequests && (e.Code == "OPERATION_CAPACITY" || e.Code == "ID_CAPACITY_EXHAUSTED")
}

// BeginCheck reuses the bounded, authenticated operation lifecycle. The result
// is a monitor availability wrapper; it never weakens ordinary bundle input.
func (c *Client) BeginCheck(ctx context.Context, id, code, snapshotID string) (View, error) {
	return c.beginTyped(ctx, id, code, snapshotID, "check_version")
}
func (c *Client) beginTyped(ctx context.Context, id, code, snapshotID, kind string) (View, error) {
	if c.instance == "" || !validID(id) || !validID(snapshotID) || kind != "check_version" {
		return View{}, errors.New("invalid monitor operation parameters")
	}
	raw, _, err := c.request(ctx, http.MethodPost, "/v1/operations", map[string]any{"operation_id": id, "kind": kind, "payload": map[string]string{"code": code, "snapshot_id": snapshotID}, "timeout_seconds": 120})
	if err != nil {
		return View{}, err
	}
	return c.view(raw, id)
}
