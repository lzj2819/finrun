// Package taskapi exposes the owner-scoped S3 HTTP task API. It deliberately
// cannot start a worker or publish a research report.
package taskapi

import (
	"context"
	"encoding/json"
	"errors"
	"time"
)

var (
	ErrNotFound     = errors.New("not found")
	ErrConflict     = errors.New("idempotency conflict")
	ErrQueueFull    = errors.New("queue full")
	ErrInvalidInput = errors.New("invalid input")
)

type SubmitInput struct {
	Code       string `json:"code"`
	SourceMode string `json:"source_mode"`
	RequestKey string `json:"request_key"`
	// Derived from code syntax by the API; never accepted as a body field.
	ExchangeHint string `json:"-"`
}

type Run struct {
	RetryOf            string     `json:"retry_of,omitempty"`
	ID                 string     `json:"id"`
	Code               string     `json:"code"`
	ExchangeHint       string     `json:"exchange_hint,omitempty"`
	SourceMode         string     `json:"source_mode"`
	Status             string     `json:"status"`
	DisplayStatus      string     `json:"display_status"`
	ControlIntent      string     `json:"control_intent,omitempty"`
	ControlRequestedAt *time.Time `json:"control_requested_at,omitempty"`
	AllowedActions     []string   `json:"allowed_actions"`
	Retryable          bool       `json:"retryable"`
	CreatedAt          time.Time  `json:"created_at"`
	UpdatedAt          time.Time  `json:"updated_at"`
	SnapshotRef        string     `json:"snapshot_ref,omitempty"`
	CandidateRef       string     `json:"candidate_ref,omitempty"`
	Epoch              int64      `json:"epoch"`
	ActiveElapsedUS    int64      `json:"active_elapsed_us"`
	ModelBudgetUsed    int        `json:"model_budget_used"`
	ModelBudgetLimit   int        `json:"model_budget_limit,omitempty"`
	ReportRef          string     `json:"report_ref,omitempty"`
	ReportQuality      string     `json:"report_quality,omitempty"`
}

type Event struct {
	Seq       int64           `json:"seq"`
	Kind      string          `json:"kind"`
	CreatedAt time.Time       `json:"created_at"`
	Payload   json.RawMessage `json:"payload"`
}

type Artifact struct {
	ContentType string
	Data        []byte
}

// Every lookup includes owner and must check it inside the repository query.
// Artifact must additionally require a digest registered to this specific run.
type Store interface {
	Submit(context.Context, string, SubmitInput) (Run, bool, error)
	List(context.Context, string, int, string) ([]Run, error)
	Get(context.Context, string, string) (Run, error)
	Events(context.Context, string, string, int64, int) ([]Event, error)
	Artifact(context.Context, string, string, string) (Artifact, error)
}
type ReportStore interface {
	Report(context.Context, string, string, string) (Artifact, error)
}

// Session contains hashes only. Raw authentication material never enters a
// run/event record or a JSON response.
type Session struct {
	TokenHash string
	OwnerID   string
	CSRFHash  string
	ExpiresAt time.Time
}

type SessionRepository interface {
	Save(context.Context, Session) error
	Get(context.Context, string) (Session, error)
	Delete(context.Context, string) error
}

type Config struct {
	// HistoryPrimary makes the public research/monitor routes use the verified
	// multi-market contract. Legacy records remain available under /v1/archive.
	HistoryPrimary bool
	AllowedOrigin  string
	SecureCookies  bool
	// TTL may be shortened by tests; production defaults to 24 hours.
	SessionTTL time.Duration
	Now        func() time.Time
}
