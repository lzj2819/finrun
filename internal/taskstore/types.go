// Package taskstore owns the durable task ledger. All public-user reads are
// owner-scoped; controller writes require the current attempt's bearer token.
package taskstore

import (
	"crypto/rand"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"regexp"
	"time"
)

var (
	ErrNotFound        = errors.New("task not found")
	ErrConflict        = errors.New("task state or idempotency conflict")
	ErrQueueFull       = errors.New("task queue is full")
	ErrUnauthorized    = errors.New("attempt is not authorized")
	ErrNoWork          = errors.New("no available execution slot or queued work")
	ErrBudget          = errors.New("task active execution budget exhausted")
	ErrInvalid         = errors.New("invalid task request")
	ErrControl         = errors.New("task stop intent prevents new work")
	ErrPauseRequested  = fmt.Errorf("%w: pause requested", ErrControl)
	ErrCancelRequested = fmt.Errorf("%w: cancel requested", ErrControl)
	ErrIncompatible    = errors.New("task execution versions are incompatible")
	ErrUnsafeRecovery  = errors.New("model outcome is unrecorded; recovery cannot resend safely")
	idPattern          = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$`)
	codePattern        = regexp.MustCompile(`^[0-9]{6}$`)
	hashPattern        = regexp.MustCompile(`^[0-9a-f]{64}$`)
)

const QueueCapacity = 20
const ActiveBudget = 10 * time.Minute

func controlError(intent string) error {
	if intent == "pause" {
		return ErrPauseRequested
	}
	if intent == "cancel" {
		return ErrCancelRequested
	}
	return ErrControl
}

type Run struct {
	InputContract              string          `json:"input_contract"`
	PipelineKind               string          `json:"pipeline_kind"`
	Market                     string          `json:"market"`
	SecurityID                 string          `json:"security_id,omitempty"`
	HistoryRequest             json.RawMessage `json:"history_request,omitempty"`
	HistoryReceiptRef          string          `json:"history_receipt_ref,omitempty"`
	AnalysisRef                string          `json:"analysis_ref,omitempty"`
	GenerationRuleBaselines    json.RawMessage `json:"generation_rule_baselines,omitempty"`
	RetryOf                    string          `json:"retry_of,omitempty"`
	ID                         string          `json:"id"`
	OwnerID                    string          `json:"-"`
	RequestKey                 string          `json:"request_key"`
	CompanyCode                string          `json:"company_code"`
	ExchangeHint               string          `json:"exchange_hint"`
	SourceMode                 string          `json:"source_mode"`
	Status                     string          `json:"status"`
	ControlIntent              string          `json:"control_intent"`
	ControlRequestedAt         *time.Time      `json:"control_requested_at,omitempty"`
	ForcedStopAt               *time.Time      `json:"forced_stop_at,omitempty"`
	VersionPins                VersionPins     `json:"version_pins"`
	RecoveryBlockReason        string          `json:"recovery_block_reason"`
	QueuedAt                   time.Time       `json:"queued_at"`
	CreatedAt                  time.Time       `json:"created_at"`
	UpdatedAt                  time.Time       `json:"updated_at"`
	Epoch                      int64           `json:"epoch"`
	EventSeq                   int64           `json:"event_seq"`
	SnapshotRef                string          `json:"snapshot_ref"`
	CandidateRef               string          `json:"candidate_ref"`
	ReportRef                  string          `json:"report_ref"`
	ReportQuality              string          `json:"report_quality"`
	ActiveElapsedUS            int64           `json:"active_elapsed_us"`
	ActiveBudgetUS             int64           `json:"active_budget_us"`
	ModelBudgetUsed            int             `json:"model_budget_used"`
	ModelBudgetLimit           int             `json:"model_budget_limit"`
	Origin                     string          `json:"origin"`
	MonitorID                  string          `json:"monitor_id,omitempty"`
	MonitorVersionID           string          `json:"monitor_version_id,omitempty"`
	FrozenInputRef             string          `json:"frozen_input_ref,omitempty"`
	FrozenInputSize            int             `json:"frozen_input_size,omitempty"`
	ComparisonBaselineReportID string          `json:"comparison_baseline_report_id,omitempty"`
}

type Attempt struct {
	ID               string     `json:"id"`
	RunID            string     `json:"run_id"`
	Epoch            int64      `json:"epoch"`
	Status           string     `json:"status"`
	Token            string     `json:"-"` // generated once by Claim; never persisted in cleartext
	WorkerName       string     `json:"worker_name"`
	WorkerImage      string     `json:"worker_image"`
	WorkerID         string     `json:"worker_id"`
	CreateIntentAt   *time.Time `json:"create_intent_at"`
	CreatedAt        time.Time  `json:"created_at"`
	StartedAt        *time.Time `json:"started_at"`
	AccountedThrough *time.Time `json:"accounted_through"`
	ExitedAt         *time.Time `json:"exited_at"`
	Run              Run        `json:"run"`
}

type Event struct {
	RunID     string          `json:"run_id"`
	Seq       int64           `json:"seq"`
	Kind      string          `json:"kind"`
	CreatedAt time.Time       `json:"created_at"`
	Payload   json.RawMessage `json:"payload"`
}

type Operation struct {
	ID                  string     `json:"id"`
	RunID               string     `json:"run_id"`
	AttemptID           string     `json:"attempt_id"`
	LogicalKey          string     `json:"logical_key"`
	PhysicalID          string     `json:"physical_id"`
	Kind                string     `json:"kind"`
	InputHash           string     `json:"input_hash"`
	Status              string     `json:"status"`
	ResultRef           string     `json:"result_ref"`
	ServiceInstanceID   string     `json:"service_instance_id"`
	ExecutionExited     bool       `json:"execution_exited"`
	CreatedAt           time.Time  `json:"created_at"`
	CompletedAt         *time.Time `json:"completed_at"`
	RecoveryBlockReason string     `json:"recovery_block_reason"`
}

type VersionPins struct {
	InputContract   string `json:"input_contract,omitempty"`
	AnalysisVersion string `json:"analysis_version,omitempty"`
	MappingVersion  string `json:"mapping_version,omitempty"`
	WorkerImage     string `json:"worker_image,omitempty"`
	ToolImage       string `json:"tool_image,omitempty"`
	WorkflowVersion string `json:"workflow_version,omitempty"`
	PromptVersion   string `json:"prompt_version,omitempty"`
	RulesVersion    string `json:"rules_version,omitempty"`
	ModelName       string `json:"model_name,omitempty"`
	RuntimeVersion  string `json:"runtime_version,omitempty"`
}

type Artifact struct {
	SHA256 string `json:"sha256"`
	Size   int    `json:"size_bytes"`
	Kind   string `json:"kind"`
}

// StepPermit is returned to the driver only; its token must not enter a graph
// checkpoint, an event, or a persisted request payload.
type StepPermit struct {
	StepID string `json:"step_id"`
	Token  string `json:"token"`
}

type StepInfo struct {
	StepID    string `json:"step_id"`
	InputHash string `json:"input_hash"`
	Status    string `json:"status"`
}

type ReportInput struct {
	HistoryRules               json.RawMessage   `json:"history_rule_projection,omitempty"`
	JSONRef                    string            `json:"json_ref"`
	MarkdownRef                string            `json:"markdown_ref"`
	SnapshotRef                string            `json:"snapshot_ref"`
	Quality                    string            `json:"quality"`
	ModelRef                   string            `json:"model_ref"`
	RuleStates                 map[string]string `json:"rule_states,omitempty"`
	ComparisonScope            string            `json:"comparison_scope,omitempty"`
	ComparisonBaselineReportID string            `json:"comparison_baseline_report_id,omitempty"`
}

type Report struct {
	HistoryRules               json.RawMessage   `json:"history_rule_projection,omitempty"`
	RunID                      string            `json:"run_id"`
	AttemptID                  string            `json:"attempt_id"`
	Epoch                      int64             `json:"epoch"`
	JSONRef                    string            `json:"json_ref"`
	MarkdownRef                string            `json:"markdown_ref"`
	SnapshotRef                string            `json:"snapshot_ref"`
	Quality                    string            `json:"quality"`
	ModelRef                   string            `json:"model_ref"`
	PublishedAt                time.Time         `json:"published_at"`
	RuleStates                 map[string]string `json:"rule_states,omitempty"`
	ComparisonScope            string            `json:"comparison_scope,omitempty"`
	ComparisonBaselineReportID string            `json:"comparison_baseline_report_id,omitempty"`
}

// ExitProof is supplied only by the trusted Docker controller after inspect and
// removal. A request ending or a socket closing cannot supply this proof.
type ExitProof struct {
	ContainerID   string    `json:"container_id"`
	WorkerExited  bool      `json:"worker_exited"`
	WorkerRemoved bool      `json:"worker_removed"`
	ExitedAt      time.Time `json:"exited_at"`
	ExitCode      int       `json:"exit_code"`
	ErrorCode     string    `json:"error_code,omitempty"`
}

func newID(prefix string) (string, error) {
	b := make([]byte, 16)
	if _, err := rand.Read(b); err != nil {
		return "", err
	}
	return prefix + hex.EncodeToString(b), nil
}
func digest(s string) string { d := sha256.Sum256([]byte(s)); return hex.EncodeToString(d[:]) }
func validInput(owner, key, code, mode string) bool {
	return idPattern.MatchString(owner) && idPattern.MatchString(key) && codePattern.MatchString(code) && (mode == "online" || mode == "sample")
}
