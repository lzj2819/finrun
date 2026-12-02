package dataapi

import (
	"context"
	"errors"
	"net/http"

	"finrun/internal/history"
	"finrun/internal/snapshot"
)

type HistoryInput struct {
	Market  string `json:"market"`
	Code    string `json:"code"`
	Refresh bool   `json:"refresh,omitempty"`
	Version string `json:"version,omitempty"`
}

type HistoryIdentityInput struct {
	RemainingSeconds int    `json:"remaining_seconds"`
	Market           string `json:"market"`
	Code             string `json:"code"`
	SourceID         string `json:"source_company_id"`
	HistoryHash      string `json:"history_input_hash"`
	PreviousRequests int    `json:"previous_requests"`
	PreviousRawBytes int    `json:"previous_raw_bytes"`
}

func (c *Client) BeginHistoryIdentity(ctx context.Context, id string, input HistoryIdentityInput) (View, error) {
	raw, _, err := c.request(ctx, http.MethodPost, "/v1/operations", map[string]any{"operation_id": id, "kind": "history_identity", "payload": input, "timeout_seconds": input.RemainingSeconds})
	if err != nil {
		return View{}, err
	}
	return c.identityView(raw, id, input)
}
func (c *Client) GetHistoryIdentity(ctx context.Context, id string, input HistoryIdentityInput) (View, error) {
	return c.identityRequest(ctx, http.MethodGet, id, input)
}
func (c *Client) CancelHistoryIdentity(ctx context.Context, id string, input HistoryIdentityInput) (View, error) {
	return c.identityRequest(ctx, http.MethodDelete, id, input)
}
func (c *Client) identityRequest(ctx context.Context, method, id string, input HistoryIdentityInput) (View, error) {
	if !validID(id) {
		return View{}, errors.New("invalid identity operation id")
	}
	raw, _, err := c.request(ctx, method, "/v1/operations/"+id, nil)
	if err != nil {
		return View{}, err
	}
	return c.identityView(raw, id, input)
}
func (c *Client) identityView(raw []byte, id string, input HistoryIdentityInput) (View, error) {
	v, err := c.view(raw, id)
	if err != nil {
		return View{}, err
	}
	if v.Kind != "history_identity" || len(v.Result) > history.MaxEnvelopeBytes {
		return View{}, errors.New("invalid identity operation result")
	}
	if Terminal(v) {
		obj, err := snapshot.DecodeObject(raw)
		if err != nil {
			return View{}, err
		}
		delete(obj, "receipt_sha256")
		hash, err := history.Hash(obj)
		if err != nil || hash != v.ReceiptSHA256 {
			return View{}, errors.New("identity receipt mismatch")
		}
	}
	if v.Status == "completed" {
		obj, err := snapshot.DecodeObject(v.Result)
		if err != nil {
			return View{}, err
		}
		if !v.ExitConfirmed || obj["schema_version"] != "history-identity-response.1.0" || obj["market"] != input.Market || obj["code"] != input.Code || obj["source_company_id"] != input.SourceID || obj["history_input_hash"] != input.HistoryHash {
			return View{}, errors.New("identity response not bound to original view")
		}
	}
	return v, nil
}

func (c *Client) BeginHistory(ctx context.Context, id string, input HistoryInput, timeout int) (View, error) {
	return c.beginHistoryKind(ctx, id, input, timeout, "history_bundle")
}
func (c *Client) BeginHistoryAnalysis(ctx context.Context, id string, input HistoryInput, timeout int) (View, error) {
	return c.beginHistoryKind(ctx, id, input, timeout, "history_analysis_bundle")
}
func (c *Client) beginHistoryKind(ctx context.Context, id string, input HistoryInput, timeout int, kind string) (View, error) {
	if c.instance == "" || !validID(id) || timeout < 1 || timeout > 120 {
		return View{}, errors.New("invalid history operation parameters")
	}
	code, err := history.Normalize(input.Market, input.Code)
	if err != nil {
		return View{}, err
	}
	input.Code = code
	if input.Version != "" {
		if input.Refresh || len(input.Version) != 64 {
			return View{}, errors.New("invalid explicit history version")
		}
		for _, r := range input.Version {
			if !(r >= 'a' && r <= 'f' || r >= '0' && r <= '9') {
				return View{}, errors.New("invalid explicit history version")
			}
		}
	}
	raw, _, err := c.request(ctx, http.MethodPost, "/v1/operations", map[string]any{"operation_id": id, "kind": kind, "payload": input, "timeout_seconds": timeout})
	if err != nil {
		return View{}, err
	}
	return c.historyView(raw, id, input, kind)
}

func (c *Client) historyView(raw []byte, id string, input HistoryInput, kind string) (View, error) {
	v, err := c.view(raw, id)
	if err != nil {
		return View{}, err
	}
	if v.Kind != kind {
		return View{}, errors.New("history operation kind mismatch (exit UNKNOWN)")
	}
	if len(v.Result) > history.MaxEnvelopeBytes {
		return View{}, errors.New("history result exceeds 24MiB (exit UNKNOWN)")
	}
	if Terminal(v) {
		obj, err := snapshot.DecodeObject(raw)
		if err != nil {
			return View{}, err
		}
		delete(obj, "receipt_sha256")
		digest, err := history.Hash(obj)
		if err != nil || digest != v.ReceiptSHA256 {
			return View{}, errors.New("history operation receipt hash mismatch (exit UNKNOWN)")
		}
	}
	if v.Status == "completed" {
		if !v.ExitConfirmed {
			return View{}, errors.New("completed history operation has no exit proof")
		}
		var env *history.Envelope
		if kind == "history_analysis_bundle" {
			var analysis *history.AnalysisEnvelope
			analysis, err = history.ValidateAnalysis(v.Result)
			if err == nil {
				env = analysis.History
			}
		} else {
			env, err = history.Validate(v.Result)
		}
		if err != nil {
			return View{}, err
		}
		if !env.Matches(input.Market, input.Code) {
			return View{}, errors.New("history result does not match requested security")
		}
	}
	return v, nil
}

// GetHistory/CancelHistory retain typed validation after the initial POST.
func (c *Client) GetHistory(ctx context.Context, id string, input HistoryInput) (View, error) {
	if !validID(id) {
		return View{}, errors.New("invalid history operation id")
	}
	raw, _, err := c.request(ctx, http.MethodGet, "/v1/operations/"+id, nil)
	if err != nil {
		return View{}, err
	}
	return c.historyView(raw, id, input, "history_bundle")
}
func (c *Client) CancelHistory(ctx context.Context, id string, input HistoryInput) (View, error) {
	if !validID(id) {
		return View{}, errors.New("invalid history operation id")
	}
	raw, _, err := c.request(ctx, http.MethodDelete, "/v1/operations/"+id, nil)
	if err != nil {
		return View{}, err
	}
	return c.historyView(raw, id, input, "history_bundle")
}

func (c *Client) GetHistoryAnalysis(ctx context.Context, id string, input HistoryInput) (View, error) {
	return c.analysisRequest(ctx, http.MethodGet, id, input)
}
func (c *Client) CancelHistoryAnalysis(ctx context.Context, id string, input HistoryInput) (View, error) {
	return c.analysisRequest(ctx, http.MethodDelete, id, input)
}
func (c *Client) analysisRequest(ctx context.Context, method, id string, input HistoryInput) (View, error) {
	if !validID(id) {
		return View{}, errors.New("invalid analysis operation id")
	}
	raw, _, err := c.request(ctx, method, "/v1/operations/"+id, nil)
	if err != nil {
		return View{}, err
	}
	return c.historyView(raw, id, input, "history_analysis_bundle")
}
