package taskapi

import (
	"context"
	"errors"
	"net/http"
	"strconv"
	"strings"
	"time"
)

var (
	ErrMonitorLimit       = errors.New("monitor limit reached")
	ErrMonitorCooldown    = errors.New("monitor cooldown")
	ErrMonitorPaused      = errors.New("monitor paused")
	ErrMonitorRemoved     = errors.New("monitor removed")
	ErrMonitorConflict    = errors.New("monitor conflict")
	ErrMonitorUnavailable = errors.New("monitor unavailable")
)

type MonitorCooldownError struct {
	RetryAfterSeconds int
	NextManualCheckAt time.Time
}

func (e *MonitorCooldownError) Error() string { return "monitor cooldown" }
func (e *MonitorCooldownError) Unwrap() error { return ErrMonitorCooldown }

type MonitorCreateInput struct {
	Code         string `json:"code"`
	SourceMode   string `json:"source_mode"`
	RequestKey   string `json:"request_key"`
	ExchangeHint string `json:"-"`
}

// LatestSuccessfulVersion is exclusively the complete comparison baseline.
// Partial and late reports remain visible in the version history instead.
type MonitorVersion struct {
	ID                         string    `json:"id"`
	PeriodEnd                  string    `json:"period_end"`
	PeriodSeq                  int64     `json:"period_seq"`
	InputHash                  string    `json:"input_hash,omitempty"`
	AnnouncementID             string    `json:"announcement_id,omitempty"`
	RevisionID                 string    `json:"revision_id,omitempty"`
	DataStatus                 string    `json:"data_status"`
	AnalysisStatus             string    `json:"analysis_status"`
	RunID                      string    `json:"run_id,omitempty"`
	ReportRef                  string    `json:"report_ref,omitempty"`
	ReportQuality              string    `json:"report_quality,omitempty"`
	ComparisonBaselineReportID string    `json:"comparison_baseline_report_id,omitempty"`
	DiscoveredAt               time.Time `json:"discovered_at"`
}

type Monitor struct {
	ID                      string          `json:"id"`
	Code                    string          `json:"code"`
	ExchangeHint            string          `json:"exchange_hint,omitempty"`
	CompanyName             string          `json:"company_name,omitempty"`
	SourceMode              string          `json:"source_mode"`
	Enabled                 bool            `json:"enabled"`
	RemovedAt               *time.Time      `json:"removed_at,omitempty"`
	Status                  string          `json:"status"`
	CreatedAt               time.Time       `json:"created_at"`
	UpdatedAt               time.Time       `json:"updated_at"`
	LastCheckedAt           *time.Time      `json:"last_checked_at,omitempty"`
	LastSuccessfulCheckAt   *time.Time      `json:"last_successful_check_at,omitempty"`
	LastErrorCode           string          `json:"last_error_code,omitempty"`
	LastErrorAt             *time.Time      `json:"last_error_at,omitempty"`
	Checking                bool            `json:"checking"`
	CurrentCheckID          string          `json:"current_check_id,omitempty"`
	CurrentCheckErrorCode   string          `json:"current_check_error_code,omitempty"`
	NextManualCheckAt       *time.Time      `json:"next_manual_check_at,omitempty"`
	LatestDiscoveredVersion *MonitorVersion `json:"latest_discovered_version"`
	LatestSuccessfulVersion *MonitorVersion `json:"latest_successful_version"`
	BaselineReportID        string          `json:"baseline_report_id,omitempty"`
	BaselineRunID           string          `json:"baseline_run_id,omitempty"`
	LatestRun               *Run            `json:"latest_run,omitempty"`
}

type MonitorList struct {
	Monitors      []Monitor `json:"monitors"`
	CapacityUsed  int       `json:"capacity_used"`
	CapacityLimit int       `json:"capacity_limit"`
}

type MonitorDetail struct {
	Monitor  Monitor          `json:"monitor"`
	Versions []MonitorVersion `json:"versions"`
}

type MonitorCheck struct {
	ID        string    `json:"id"`
	MonitorID string    `json:"monitor_id"`
	Status    string    `json:"status"`
	CreatedAt time.Time `json:"created_at"`
}

// MonitorStore is optional so existing task-only deployments retain their
// contract. Each query/mutation must scope ownership in the repository itself.
// List is bounded to 100 rows, detail versions to the latest 20. Create's bool
// means replay/existing subscription, matching the task Submit convention.
type MonitorStore interface {
	CreateMonitor(context.Context, string, MonitorCreateInput) (Monitor, bool, error)
	ListMonitors(context.Context, string, bool) (MonitorList, error)
	GetMonitor(context.Context, string, string) (MonitorDetail, error)
	MonitorEvents(context.Context, string, string, int64, int) ([]Event, error)
	CheckMonitor(context.Context, string, string) (Monitor, MonitorCheck, error)
	SetMonitorEnabled(context.Context, string, string, bool) (Monitor, error)
	RemoveMonitor(context.Context, string, string) (Monitor, error)
}

func monitorError(w http.ResponseWriter, err error) {
	switch {
	case errors.Is(err, ErrMonitorCooldown):
		seconds := 60
		var next time.Time
		var cooldown *MonitorCooldownError
		if errors.As(err, &cooldown) {
			if cooldown.RetryAfterSeconds > 0 && cooldown.RetryAfterSeconds <= 60 {
				seconds = cooldown.RetryAfterSeconds
			}
			next = cooldown.NextManualCheckAt
		}
		w.Header().Set("Retry-After", strconv.Itoa(seconds))
		body := map[string]any{"error": "monitor_cooldown", "retry_after_seconds": seconds}
		if !next.IsZero() {
			body["next_manual_check_at"] = next
		}
		writeJSON(w, 429, body)
	case errors.Is(err, ErrMonitorLimit):
		fail(w, 409, "monitor_limit_reached")
	case errors.Is(err, ErrMonitorPaused):
		fail(w, 409, "monitor_paused")
	case errors.Is(err, ErrMonitorRemoved):
		fail(w, 409, "monitor_removed")
	case errors.Is(err, ErrMonitorConflict):
		fail(w, 409, "monitor_conflict")
	case errors.Is(err, ErrMonitorUnavailable):
		fail(w, 503, "monitor_unavailable")
	default:
		storeError(w, err)
	}
}

func (s *server) monitorProvider(w http.ResponseWriter) (MonitorStore, bool) {
	provider, ok := s.store.(MonitorStore)
	if !ok {
		fail(w, 404, "not_found")
	}
	return provider, ok
}

func (s *server) createMonitor(w http.ResponseWriter, r *http.Request, sess Session) {
	var in MonitorCreateInput
	if decode(r, &in) != nil || r.URL.RawQuery != "" {
		fail(w, 400, "invalid_json")
		return
	}
	matched := codeInputPattern.FindStringSubmatch(strings.ToUpper(strings.TrimSpace(in.Code)))
	if matched == nil || matched[1] != "" && matched[3] != "" && matched[1] != matched[3] {
		fail(w, 400, "invalid_input")
		return
	}
	in.Code, in.ExchangeHint = matched[2], matched[1]
	if in.ExchangeHint == "" {
		in.ExchangeHint = matched[3]
	}
	if in.SourceMode != "online" && in.SourceMode != "sample" || !idPattern.MatchString(in.RequestKey) || in.SourceMode == "sample" && (in.Code != "000000" || in.ExchangeHint != "") {
		fail(w, 400, "invalid_input")
		return
	}
	provider, ok := s.monitorProvider(w)
	if !ok {
		return
	}
	monitor, replay, err := provider.CreateMonitor(r.Context(), sess.OwnerID, in)
	if err != nil {
		monitorError(w, err)
		return
	}
	status := http.StatusCreated
	if replay {
		status = http.StatusOK
	}
	w.Header().Set("Location", "/v1/monitors/"+monitor.ID)
	writeJSON(w, status, map[string]any{"monitor": monitor, "replayed": replay})
}

func (s *server) listMonitors(w http.ResponseWriter, r *http.Request, sess Session) {
	if _, err := pagination(r, "include_removed"); err != nil {
		fail(w, 400, "invalid_pagination")
		return
	}
	text := r.URL.Query().Get("include_removed")
	if _, present := r.URL.Query()["include_removed"]; present && text != "true" && text != "false" {
		fail(w, 400, "invalid_pagination")
		return
	}
	provider, ok := s.monitorProvider(w)
	if !ok {
		return
	}
	list, err := provider.ListMonitors(r.Context(), sess.OwnerID, text == "true")
	if err != nil {
		monitorError(w, err)
		return
	}
	if list.Monitors == nil {
		list.Monitors = []Monitor{}
	}
	if len(list.Monitors) > 100 {
		list.Monitors = list.Monitors[:100]
	}
	list.CapacityLimit = 10
	writeJSON(w, 200, list)
}

func (s *server) getMonitor(w http.ResponseWriter, r *http.Request, sess Session) {
	id, ok := pathID(w, r)
	if !ok {
		return
	}
	if r.URL.RawQuery != "" {
		fail(w, 400, "invalid_input")
		return
	}
	provider, ok := s.monitorProvider(w)
	if !ok {
		return
	}
	detail, err := provider.GetMonitor(r.Context(), sess.OwnerID, id)
	if err != nil {
		monitorError(w, err)
		return
	}
	if detail.Versions == nil {
		detail.Versions = []MonitorVersion{}
	}
	if len(detail.Versions) > 20 {
		detail.Versions = detail.Versions[:20]
	}
	writeJSON(w, 200, detail)
}

func (s *server) monitorEvents(w http.ResponseWriter, r *http.Request, sess Session) {
	id, ok := pathID(w, r)
	if !ok {
		return
	}
	limit, err := pagination(r, "after", "limit")
	if err != nil {
		fail(w, 400, "invalid_pagination")
		return
	}
	var after int64
	if text := r.URL.Query().Get("after"); text != "" {
		after, err = strconv.ParseInt(text, 10, 64)
	}
	if err != nil || after < 0 {
		fail(w, 400, "invalid_pagination")
		return
	}
	provider, ok := s.monitorProvider(w)
	if !ok {
		return
	}
	if _, err = provider.GetMonitor(r.Context(), sess.OwnerID, id); err != nil {
		monitorError(w, err)
		return
	}
	events, err := provider.MonitorEvents(r.Context(), sess.OwnerID, id, after, limit)
	if err != nil {
		monitorError(w, err)
		return
	}
	if events == nil {
		events = []Event{}
	}
	writeJSON(w, 200, map[string]any{"events": events})
}

func (s *server) mutateMonitor(w http.ResponseWriter, r *http.Request, sess Session) {
	id, ok := pathID(w, r)
	if !ok {
		return
	}
	if r.URL.RawQuery != "" {
		fail(w, 400, "invalid_json")
		return
	}
	var enabled *bool
	if r.Method == http.MethodPatch {
		var in struct {
			Enabled *bool `json:"enabled"`
		}
		if decode(r, &in) != nil || in.Enabled == nil {
			fail(w, 400, "invalid_json")
			return
		}
		enabled = in.Enabled
	} else {
		var in struct{}
		if decode(r, &in) != nil {
			fail(w, 400, "invalid_json")
			return
		}
	}
	provider, ok := s.monitorProvider(w)
	if !ok {
		return
	}
	var monitor Monitor
	var err error
	if r.Method == http.MethodPatch {
		monitor, err = provider.SetMonitorEnabled(r.Context(), sess.OwnerID, id, *enabled)
	} else if r.Method == http.MethodDelete {
		monitor, err = provider.RemoveMonitor(r.Context(), sess.OwnerID, id)
	} else {
		var check MonitorCheck
		monitor, check, err = provider.CheckMonitor(r.Context(), sess.OwnerID, id)
		if err == nil {
			writeJSON(w, 202, map[string]any{"monitor": monitor, "check": check})
			return
		}
	}
	if err != nil {
		monitorError(w, err)
		return
	}
	writeJSON(w, 200, map[string]any{"monitor": monitor})
}
