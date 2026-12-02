package taskstore

import (
	"encoding/json"
	"errors"
	"time"
)

const MonitorLimit = 10
const MonitorAnalysisVersion = "monitor-analysis-0.1.0"

var (
	ErrMonitorLimit    = errors.New("monitor subscription limit reached")
	ErrCheckCooldown   = errors.New("manual monitor check is cooling down")
	ErrMonitorDisabled = errors.New("monitor is paused or removed")
)

// MonitorConfig defines analysis-slot identity, independently of full run pins.
type MonitorConfig struct {
	WorkflowVersion string `json:"workflow_version"`
	RulesVersion    string `json:"rules_version"`
	AnalysisVersion string `json:"analysis_version"`
}

type MonitorInput struct {
	RequestKey   string        `json:"request_key,omitempty"`
	CompanyCode  string        `json:"company_code"`
	ExchangeHint string        `json:"exchange_hint"`
	SourceMode   string        `json:"source_mode"`
	Config       MonitorConfig `json:"config"`
}

type Monitor struct {
	ID                        string        `json:"id"`
	OwnerID                   string        `json:"-"`
	CompanyCode               string        `json:"company_code"`
	ExchangeHint              string        `json:"exchange_hint"`
	SourceMode                string        `json:"source_mode"`
	Enabled                   bool          `json:"enabled"`
	RemovedAt                 *time.Time    `json:"removed_at,omitempty"`
	Config                    MonitorConfig `json:"config"`
	LatestDiscoveredVersionID string        `json:"latest_discovered_version_id"`
	LatestSuccessfulVersionID string        `json:"latest_successful_version_id"`
	BaselineReportID          string        `json:"baseline_report_id"`
	BaselineVersionID         string        `json:"baseline_version_id"`
	LastCheckedAt             *time.Time    `json:"last_checked_at,omitempty"`
	LastSuccessAt             *time.Time    `json:"last_success_at,omitempty"`
	LastCheckState            string        `json:"last_check_state"`
	LastCheckVersionID        string        `json:"last_check_version_id,omitempty"`
	LastErrorCode             string        `json:"last_error_code"`
	LastErrorAt               *time.Time    `json:"last_error_at,omitempty"`
	NextManualCheckAt         *time.Time    `json:"next_manual_check_at,omitempty"`
	CurrentCheckID            string        `json:"current_check_id,omitempty"`
	CreatedAt                 time.Time     `json:"created_at"`
	UpdatedAt                 time.Time     `json:"updated_at"`
}

// Ready observations carry the immutable checked bundle, not a run-bound
// snapshot. Waiting observations have no effective hash or sequence number.
type MonitorObservation struct {
	PeriodEnd            string `json:"period_end"`
	AnnouncementIdentity string `json:"announcement_identity"`
	AnnouncementRevision string `json:"announcement_revision"`
	EffectiveHash        string `json:"effective_hash"`
	FrozenInputRef       string `json:"frozen_input_ref"`
	FrozenInputSize      int    `json:"frozen_input_size"`
	State                string `json:"state"` // ready, waiting_data, revision_unconfirmed
}

type MonitorVersion struct {
	ID        string `json:"id"`
	MonitorID string `json:"monitor_id"`
	MonitorObservation
	PeriodSeq                  int64     `json:"period_seq"`
	DiscoveredAt               time.Time `json:"discovered_at"`
	LatestRunID                string    `json:"latest_run_id,omitempty"`
	ReportRef                  string    `json:"report_ref,omitempty"`
	ReportQuality              string    `json:"report_quality,omitempty"`
	AnalysisStatus             string    `json:"analysis_status,omitempty"`
	ComparisonBaselineReportID string    `json:"comparison_baseline_report_id,omitempty"`
}

type MonitorSeed struct {
	ReportRunID     string
	ReportRef       string
	Version         MonitorObservation
	RuleStates      map[string]string
	ComparisonScope string
}

type MonitorCheck struct {
	ID                    string     `json:"id"`
	MonitorID             string     `json:"monitor_id"`
	Trigger               string     `json:"trigger"`
	Status                string     `json:"status"` // running, succeeded, failed
	StartedAt             time.Time  `json:"started_at"`
	FinishedAt            *time.Time `json:"finished_at,omitempty"`
	DataOperationID       string     `json:"data_operation_id"`
	DataServiceInstanceID string     `json:"data_service_instance_id"`
	ResultRef             string     `json:"result_ref"`
	ResultSize            int        `json:"result_size"`
	ExecutionExited       bool       `json:"execution_exited"`
	ACKed                 bool       `json:"acked"`
	ServiceExited         bool       `json:"service_exited"`
	NotDispatched         bool       `json:"not_dispatched"`
	VersionID             string     `json:"version_id"`
	ErrorCode             string     `json:"error_code"`
	Monitor               Monitor    `json:"monitor"`
}

// These methods are trusted-controller journal writes, never public/worker
// endpoints. A timeout/404 cannot manufacture ExecutionExited or ServiceExited.
type MonitorCheckReceipt struct {
	ResultRef       string
	ResultSize      int
	ErrorCode       string
	ExecutionExited bool
	ACKed           bool
	ServiceExited   bool
	NotDispatched   bool
}

type MonitorCheckResult struct {
	Observation *MonitorObservation
	ErrorCode   string
}

type MonitorRunInput struct {
	Pins       VersionPins
	Config     MonitorConfig
	ForceRetry bool // explicit user retry may replace a successful partial slot
}

type MonitorEvent struct {
	ID               int64           `json:"id"`
	MonitorID        string          `json:"monitor_id"`
	Kind             string          `json:"kind"`
	VersionID        string          `json:"version_id"`
	RunID            string          `json:"run_id"`
	BaselineReportID string          `json:"baseline_report_id"`
	RuleID           string          `json:"rule_id"`
	Payload          json.RawMessage `json:"payload"`
	CreatedAt        time.Time       `json:"created_at"`
}
