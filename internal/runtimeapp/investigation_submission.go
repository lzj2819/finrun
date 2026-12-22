package runtimeapp

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"net/url"
	"os"
	"path/filepath"
	"reflect"
	"regexp"
	"strings"
	"time"

	"finrun/internal/artifacts"
	"finrun/internal/history"
	"finrun/internal/snapshot"
	"finrun/internal/taskapi"
	"finrun/internal/taskstore"
)

// The fixed effects accept at most 16 MiB, including the request envelope.
const maxRegisteredEvidence = 15 << 20

var (
	investigationDigest = regexp.MustCompile(`^[a-f0-9]{64}$`)
	investigationAmount = regexp.MustCompile(`^-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?$`)
)

type investigationParent struct {
	identity   map[string]any
	metrics    map[string]any
	comparison map[string]any
	permission taskapi.InvestigationAvailability
}

func (s controlStore) InvestigationAvailability(ctx context.Context, owner, id string) (taskapi.InvestigationAvailability, error) {
	run, err := s.researchRun(ctx, owner, id)
	if err != nil {
		return taskapi.InvestigationAvailability{}, err
	}
	availability, raw, err := s.prepareReportInvestigation(ctx, run)
	if err != nil || (availability.Status != "ready" && availability.Reason != "evidence_unavailable" && availability.Reason != "evidence_incompatible") {
		return availability, err
	}
	link := taskstore.InvestigationParent{RunID: run.ID, ReportHash: run.ReportRef, SnapshotHash: run.SnapshotRef,
		QuestionID: taskapi.CashflowInvestigationQuestion, ModelMode: s.runtime.modelMode()}
	inputRef := ""
	if len(raw) != 0 {
		inputRef = snapshot.Digest(raw)
	}
	existing, err := s.tasks.LatestReportInvestigation(ctx, owner, link, inputRef)
	if err == nil {
		availability.Existing = &taskapi.InvestigationExisting{RunID: existing.ID, Status: existing.Status}
	} else if !errors.Is(err, taskstore.ErrNotFound) {
		return availability, apiError(err)
	}
	if availability.Reason == "evidence_unavailable" && availability.Existing == nil {
		if dir, request, enabled := s.preparationFor(run); enabled {
			availability = preparationAvailability(dir, request, availability)
		}
	}
	return availability, nil
}

func (s controlStore) StartInvestigation(ctx context.Context, owner, id string, request taskapi.InvestigationSubmit) (taskapi.InvestigationStart, taskapi.InvestigationAvailability, error) {
	var start taskapi.InvestigationStart
	var availability taskapi.InvestigationAvailability
	if request.QuestionID != taskapi.CashflowInvestigationQuestion {
		return start, availability, taskapi.ErrInvalidInput
	}
	parent, err := s.researchRun(ctx, owner, id)
	if err != nil {
		return start, availability, err
	}
	if s.runtime.cfg.HistoryLiveValidation && s.runtime.modelMode() == "live" {
		availability = unavailableInvestigation("investigation_disabled")
		return start, availability, nil
	}
	if s.runtime.historyFiles == nil {
		availability = unavailableInvestigation("runtime_not_ready")
		return start, availability, nil
	}
	// Treat the request key as the client's operation identity even if the
	// registry file was rotated after a prior successful submission.
	existing, err := s.tasks.HistoryByRequestKey(ctx, owner, request.RequestKey)
	if err == nil {
		stored, ok := investigationRequest(existing)
		if !ok {
			return start, availability, taskapi.ErrConflict
		}
		// A queued input lives in content-addressed storage before it is
		// associated with a running attempt. Read only the owner-scoped ref.
		raw, readErr := s.runtime.historyFiles.Get(*stored.InvestigationInputRef)
		if readErr != nil {
			return start, availability, readErr
		}
		body, decodeErr := snapshot.DecodeObject(raw)
		anchor, _ := body["report_anchor"].(map[string]any)
		if decodeErr != nil || str(anchor, "parent_run_id") != id ||
			str(anchor, "parent_report_hash") != parent.ReportRef ||
			str(anchor, "parent_snapshot_hash") != parent.SnapshotRef ||
			str(anchor, "question_id") != request.QuestionID {
			return start, availability, taskapi.ErrConflict
		}
		return taskapi.InvestigationStart{RunID: existing.ID}, availability, nil
	}
	if !errors.Is(err, taskstore.ErrNotFound) {
		return start, availability, apiError(err)
	}
	availability, raw, err := s.prepareReportInvestigation(ctx, parent)
	if err != nil || availability.Status != "ready" {
		return start, availability, err
	}
	run, created, err := s.runtime.submitInvestigationCanary(ctx, owner, request.RequestKey, raw)
	if err != nil {
		return start, availability, apiError(err)
	}
	return taskapi.InvestigationStart{RunID: run.ID, Created: created}, availability, nil
}

func unavailableInvestigation(reason string) taskapi.InvestigationAvailability {
	return taskapi.InvestigationAvailability{Status: "unavailable", Reason: reason, QuestionID: taskapi.CashflowInvestigationQuestion}
}

func (s controlStore) prepareReportInvestigation(ctx context.Context, run taskstore.Run) (taskapi.InvestigationAvailability, []byte, error) {
	runtime := s.runtime
	if !runtime.cfg.InvestigationEnabled || (runtime.cfg.HistoryLiveValidation && runtime.modelMode() == "live") {
		return unavailableInvestigation("investigation_disabled"), nil, nil
	}
	runtime.mu.Lock()
	ready := runtime.ready
	runtime.mu.Unlock()
	if !ready || runtime.historyFiles == nil {
		return unavailableInvestigation("runtime_not_ready"), nil, nil
	}
	if run.Status != "succeeded" || !research28Run(run) || (run.VersionPins.PromptVersion != research28Prompt && run.VersionPins.PromptVersion != "research-nodes.3.2") || run.ReportRef == "" {
		return unavailableInvestigation("parent_not_eligible"), nil, nil
	}
	published, err := s.tasks.GetReport(ctx, run.OwnerID, run.ID)
	if err != nil {
		return taskapi.InvestigationAvailability{}, nil, apiError(err)
	}
	ref, err := s.tasks.Artifact(ctx, run.OwnerID, run.ID, published.JSONRef)
	if err != nil {
		return taskapi.InvestigationAvailability{}, nil, apiError(err)
	}
	raw, err := runtime.historyFiles.Get(artifacts.Ref{SHA256: ref.SHA256, Size: ref.Size})
	if err != nil {
		return taskapi.InvestigationAvailability{}, nil, err
	}
	body, err := snapshot.DecodeObject(raw)
	if err != nil || !boundResearchReport(body, run) {
		return unavailableInvestigation("parent_not_eligible"), nil, nil
	}
	parent := investigationParentFacts(run, published, body)
	if parent.permission.Status != "ready" {
		return parent.permission, nil, nil
	}
	snapshotRef, err := s.tasks.Artifact(ctx, run.OwnerID, run.ID, published.SnapshotRef)
	if err != nil {
		return taskapi.InvestigationAvailability{}, nil, apiError(err)
	}
	if _, err = runtime.historyFiles.Get(artifacts.Ref{SHA256: snapshotRef.SHA256, Size: snapshotRef.Size}); err != nil {
		return taskapi.InvestigationAvailability{}, nil, err
	}
	return loadRegisteredInvestigation(runtime.cfg.InvestigationEvidenceDir, run, parent)
}

func investigationParentFacts(run taskstore.Run, published taskstore.Report, body map[string]any) investigationParent {
	invalid := investigationParent{permission: unavailableInvestigation("parent_not_eligible")}
	reading, _ := body["reading"].(map[string]any)
	company, _ := body["company"].(map[string]any)
	identity := map[string]any{"market": str(company, "market"), "code": str(company, "code"), "company": str(company, "name"),
		"exchange": str(company, "exchange"), "source_company_id": str(company, "source_company_id")}
	code, err := history.Normalize(run.Market, run.CompanyCode)
	if err != nil || code != run.CompanyCode || identity["market"] != run.Market || identity["code"] != code ||
		identity["company"] == "" || identity["source_company_id"] == "" || str(reading, "schema_version") != "research-reading.5.0" ||
		str(reading, "snapshot_hash") != run.SnapshotRef || published.PublishedAt.IsZero() || published.RunID != run.ID ||
		published.JSONRef != run.ReportRef || published.SnapshotRef != run.SnapshotRef ||
		str(body, "source_mode") != run.SourceMode || (run.SourceMode != "online" && run.SourceMode != "sample") {
		return invalid
	}
	// Use the projection stored in the publication transaction and require it
	// to be identical to the immutable report's rule set.
	ruleBytes, err := json.Marshal(map[string]any{"schema_version": "history-rule-projection.1.0",
		"rules": body["rules"], "effective_hash": body["effective_hash"], "signal_hash": body["signal_hash"],
		"analysis_quality": body["analysis_quality"]})
	projection, parseErr := taskstore.ParseHistoryRules(ruleBytes)
	stored, storedErr := taskstore.ParseHistoryRules(published.HistoryRules)
	if err != nil || parseErr != nil || storedErr != nil || !reflect.DeepEqual(projection, stored) {
		return invalid
	}
	for _, rule := range stored.Rules {
		if rule.ID != "R-03" {
			continue
		}
		invalid.permission.ReportPeriod = rule.PeriodEnd
		if rule.PeriodEnd != str(reading, "latest_period_end") {
			return invalid
		}
		if rule.State != "triggered" {
			invalid.permission.Reason = "r03_not_triggered"
			return invalid
		}
		metrics := investigationRuleMetrics(rule, body)
		if metrics == nil {
			return invalid
		}
		return investigationParent{
			identity: identity, metrics: metrics, comparison: investigationCashflowComparison(body, metrics["operating_cash_flow"].(map[string]any)),
			permission: taskapi.InvestigationAvailability{
				Status: "ready", QuestionID: taskapi.CashflowInvestigationQuestion, ReportPeriod: rule.PeriodEnd},
		}
	}
	return invalid
}

func investigationRuleMetrics(rule taskstore.HistoryRule, body map[string]any) map[string]any {
	evidence, _ := body["field_evidence"].(map[string]any)
	if len(rule.Dependencies) != 2 || len(rule.Domain) != 2 {
		return nil
	}
	metrics := make(map[string]any, 2)
	for _, ref := range rule.Dependencies {
		fact, _ := evidence[ref].(map[string]any)
		field := str(fact, "field")
		value := str(fact, "value_decimal")
		if field != "net_profit" && field != "operating_cash_flow" || metrics[field] != nil ||
			str(fact, "evidence_id") != ref || str(fact, "period_end") != rule.PeriodEnd ||
			str(fact, "state") != "available" || !investigationAmount.MatchString(value) ||
			strings.Trim(value, "-0.") == "" || strings.HasPrefix(value, "-") != (field == "operating_cash_flow") ||
			!investigationDigest.MatchString(str(fact, "source_ref")) ||
			!history.ValidDate(str(fact, "period_start")) || str(fact, "period_start") > rule.PeriodEnd {
			return nil
		}
		metrics[field] = fact
	}
	netProfit := metrics["net_profit"].(map[string]any)
	cashFlow := metrics["operating_cash_flow"].(map[string]any)
	for _, key := range []string{"period_start", "basis", "scope", "currency", "unit"} {
		if str(netProfit, key) != str(cashFlow, key) {
			return nil
		}
	}
	for _, domain := range rule.Domain {
		fact, _ := metrics[str(domain, "field")].(map[string]any)
		for _, key := range []string{"currency", "unit", "basis", "scope"} {
			if str(fact, key) == "" || str(fact, key) != str(domain, key) {
				return nil
			}
		}
	}
	return metrics
}

func investigationCashflowComparison(report, current map[string]any) map[string]any {
	if str(current, "basis") != "year_to_date" || str(current, "scope") != "consolidated" {
		return nil
	}
	start, startErr := time.Parse(time.DateOnly, str(current, "period_start"))
	end, endErr := time.Parse(time.DateOnly, str(current, "period_end"))
	if startErr != nil || endErr != nil {
		return nil
	}
	priorStart, priorEnd := start.AddDate(-1, 0, 0), end.AddDate(-1, 0, 0)
	if !priorEnd.Before(start) || priorStart.Day() != start.Day() || priorEnd.Day() != end.Day() {
		return nil
	}
	evidence, _ := report["field_evidence"].(map[string]any)
	var previous map[string]any
	for ref, entry := range evidence {
		fact, _ := entry.(map[string]any)
		if str(fact, "field") != "operating_cash_flow" || str(fact, "state") != "available" ||
			str(fact, "period_start") != priorStart.Format(time.DateOnly) || str(fact, "period_end") != priorEnd.Format(time.DateOnly) ||
			str(fact, "basis") != str(current, "basis") || str(fact, "scope") != str(current, "scope") ||
			str(fact, "currency") != str(current, "currency") || str(fact, "unit") != str(current, "unit") ||
			str(fact, "evidence_id") != ref || !investigationDigest.MatchString(str(fact, "source_ref")) ||
			!investigationAmount.MatchString(str(fact, "value_decimal")) {
			continue
		}
		if previous != nil {
			return nil
		}
		previous = fact
	}
	if previous == nil {
		return nil
	}
	projection := func(fact map[string]any) map[string]any {
		result := make(map[string]any, 8)
		for _, key := range []string{"evidence_id", "value_decimal", "period_start", "period_end", "currency", "unit", "basis", "scope"} {
			result[key] = str(fact, key)
		}
		return result
	}
	return map[string]any{"current": projection(current), "previous": projection(previous)}
}

func loadRegisteredInvestigation(dir string, run taskstore.Run, parent investigationParent) (taskapi.InvestigationAvailability, []byte, error) {
	availability := parent.permission
	ineligible := func(reason string) taskapi.InvestigationAvailability {
		availability.Status = "unavailable"
		availability.Reason = reason
		return availability
	}
	if dir == "" {
		return ineligible("evidence_unavailable"), nil, nil
	}
	if !investigationDigest.MatchString(run.SnapshotRef) {
		return ineligible("parent_not_eligible"), nil, nil
	}
	name := run.Market + "-" + run.CompanyCode + "-" + availability.ReportPeriod + "-" + run.SnapshotRef + ".json"
	path := filepath.Join(dir, name)
	if !filepath.IsLocal(name) || filepath.Base(name) != name {
		return ineligible("parent_not_eligible"), nil, nil
	}
	info, err := os.Lstat(path)
	if errors.Is(err, os.ErrNotExist) {
		return ineligible("evidence_unavailable"), nil, nil
	}
	if err != nil || !info.Mode().IsRegular() || info.Size() == 0 || info.Size() > maxRegisteredEvidence {
		return ineligible("evidence_incompatible"), nil, nil
	}
	file, err := os.Open(path)
	if err != nil {
		return ineligible("evidence_incompatible"), nil, nil
	}
	defer file.Close()
	opened, err := file.Stat()
	if err != nil || !os.SameFile(info, opened) {
		return ineligible("evidence_incompatible"), nil, nil
	}
	raw, err := io.ReadAll(io.LimitReader(file, maxRegisteredEvidence+1))
	if err != nil || len(raw) > maxRegisteredEvidence {
		return ineligible("evidence_incompatible"), nil, nil
	}
	body, err := snapshot.DecodeObject(raw)
	if err != nil || !compatibleRegisteredEvidence(body, parent, run.SourceMode) {
		return ineligible("evidence_incompatible"), nil, nil
	}
	// The operator supplies document artifacts. The parent report alone
	// supplies financial inputs and the question anchor.
	financialSnapshot := map[string]any{"company": map[string]any{
		"name": parent.identity["company"], "market": parent.identity["market"], "code": parent.identity["code"],
		"exchange": parent.identity["exchange"], "source_company_id": parent.identity["source_company_id"]},
		"periods": []any{map[string]any{"period_end": availability.ReportPeriod, "metrics": parent.metrics}}}
	if parent.comparison != nil {
		financialSnapshot["cashflow_comparison"] = parent.comparison
	}
	body["snapshot"] = financialSnapshot
	body["report_anchor"] = map[string]any{"parent_run_id": run.ID, "parent_report_hash": run.ReportRef,
		"parent_snapshot_hash": run.SnapshotRef, "question_id": availability.QuestionID, "report_period": availability.ReportPeriod}
	frozen, err := agentCanonical(body)
	if err != nil || len(frozen) > maxRegisteredEvidence {
		return ineligible("evidence_incompatible"), nil, nil
	}
	return availability, frozen, nil
}

func compatibleRegisteredEvidence(body map[string]any, parent investigationParent, sourceMode string) bool {
	provenance, _ := body["provenance"].(map[string]any)
	documents, _ := body["documents"].([]any)
	manifests, _ := body["manifests"].([]any)
	registry, _ := provenance["source_registry"].([]any)
	period := parent.permission.ReportPeriod
	if !only(body, "schema_version", "snapshot", "documents", "manifests", "identity", "provenance") ||
		str(body, "schema_version") != "investigation-canary-input.1" || !reflect.DeepEqual(body["identity"], parent.identity) ||
		str(provenance, "source_mode") != sourceMode || len(registry) > 16 ||
		len(documents) < 1 || len(documents) > 2 || len(manifests) != len(documents) {
		return false
	}
	seen := map[string]bool{}
	var packParser string
	for i, value := range manifests {
		manifest, _ := value.(map[string]any)
		document, _ := documents[i].(map[string]any)
		source, _ := manifest["source"].(map[string]any)
		documentHash := str(manifest, "document_sha256")
		parser := str(manifest, "parser_version")
		profile := str(manifest, "retrieval_profile")
		official, err := url.Parse(str(source, "official_url"))
		parserMatches := (profile == "" || profile == "sec") && parser == "sec-html-evidence.4.structural" ||
			profile == "bilingual" && parser == "filing-pdf-evidence.2.bilingual"
		if !investigationDigest.MatchString(documentHash) || seen[documentHash] || documentHash != str(document, "document_sha256") ||
			str(manifest, "company") != parent.identity["company"] || str(manifest, "market") != parent.identity["market"] ||
			str(manifest, "code") != parent.identity["code"] || str(manifest, "source_company_id") != parent.identity["source_company_id"] ||
			str(manifest, "report_period") != period || !parserMatches || parser != str(document, "parser_version") ||
			(packParser != "" && packParser != parser) || err != nil || official.Scheme != "https" || official.Hostname() == "" || official.User != nil ||
			(str(source, "provenance") != "" && str(source, "provenance") != sourceMode) {
			return false
		}
		seen[documentHash] = true
		packParser = parser
	}
	return true
}
