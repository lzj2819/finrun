package runtimeapp

import (
	"context"
	"encoding/json"
	"os"
	"path/filepath"
	"regexp"
	"time"

	"finrun/internal/history"
	"finrun/internal/snapshot"
	"finrun/internal/taskapi"
	"finrun/internal/taskstore"
)

// Excerpts are a reversible display overlay from the trusted preparation
// directory. They never modify a published report, model claim or monitor.
type disclosureGap struct {
	Topic       string `json:"topic"`
	Reason      string `json:"reason"`
	Page        int    `json:"page,omitempty"`
	Label       string `json:"label"`
	Explanation string `json:"explanation"`
}

type disclosureNotes struct {
	ReadPages []int            `json:"read_pages,omitempty"`
	Gaps      []disclosureGap  `json:"gaps,omitempty"`
	Coverage  string           `json:"coverage"`
	Schema    string           `json:"schema"`
	Analysis  string           `json:"analysis"`
	Code      string           `json:"code"`
	Company   string           `json:"company"`
	Period    string           `json:"period"`
	URL       string           `json:"url"`
	Disclosed string           `json:"disclosed"`
	PDF       string           `json:"pdf"`
	Total     int              `json:"total"`
	Pages     []int            `json:"pages"`
	Items     []disclosureItem `json:"items"`
	Checksum  string           `json:"checksum"`
}
type disclosureItem struct {
	AmountPage  int    `json:"amount_page,omitempty"`
	AmountQuote string `json:"amount_quote,omitempty"`
	Topic       string `json:"topic"`
	Page        int    `json:"page"`
	Section     string `json:"section"`
	Quote       string `json:"quote"`
	Note        string `json:"note"`
	Label       string `json:"label"`
}

var officialPDF = regexp.MustCompile(`^https://static\.cninfo\.com\.cn/finalpage/[0-9]{4}-[0-9]{2}-[0-9]{2}/[0-9]+\.[Pp][Dd][Ff]$`)

func (r *Runtime) addDisclosures(run taskstore.Run, b *financialBrief) {
	if r.cfg.InvestigationEnabled && !r.cfg.HistoryLiveValidation {
		attachNotes(r.cfg.InvestigationPreparationDir, run, b)
	}
}

func attachNotes(dir string, run taskstore.Run, b *financialBrief) {
	if dir == "" || run.SourceMode != "online" || run.Market != "CN" || !investigationDigest.MatchString(run.AnalysisRef) {
		return
	}
	base := filepath.Join(dir, run.AnalysisRef)
	path := base + ".disclosures-v2.json"
	schema := "finrun-disclosure.2"
	// Never cover up a corrupt current record by silently falling back.
	if _, e := os.Lstat(path); os.IsNotExist(e) {
		path = base + ".disclosures-v1.json"
		schema = "finrun-disclosure.1"
	}
	info, err := os.Lstat(path)
	if err != nil || !info.Mode().IsRegular() || info.Size() > 65536 {
		return
	}
	raw, err := os.ReadFile(path)
	if err != nil {
		return
	}
	obj, err := snapshot.DecodeObject(raw)
	if err != nil {
		return
	}
	delete(obj, "checksum")
	checksum, err := agentHash(obj)
	var d disclosureNotes
	if err != nil || json.Unmarshal(raw, &d) != nil || d.Checksum != checksum || d.Schema != schema || d.Analysis != run.AnalysisRef || d.Code != run.CompanyCode || d.Company+" · CN · "+d.Code != b.Company || d.Period != b.Period || !officialPDF.MatchString(d.URL) || !investigationDigest.MatchString(d.PDF) || d.Items == nil || len(d.Items) > 4 || len(d.Pages) < 1 || len(d.Pages) > 40 || d.Total < 1 || d.Total > 800 {
		return
	}
	if _, err = time.Parse(time.RFC3339Nano, d.Disclosed); err != nil {
		return
	}
	prev := 0
	pages := map[int]bool{}
	for _, page := range d.Pages {
		if page <= prev || page > d.Total {
			return
		}
		pages[page] = true
		prev = page
	}
	if !d.validateCoverage(pages) {
		return
	}
	copy := *b
	copy.Disclosures = &d
	copy.Digest = ""
	if _, err = sealBrief(&copy); err == nil {
		*b = copy
	}
}

func (s controlStore) disclosureStatus(run taskstore.Run, b *financialBrief) string {
	cfg := s.runtime.cfg
	dir := cfg.InvestigationPreparationDir
	if !cfg.InvestigationEnabled || cfg.HistoryLiveValidation || dir == "" || run.Market != "CN" || run.SourceMode != "online" || !investigationDigest.MatchString(run.AnalysisRef) {
		return ""
	}
	if b.Disclosures != nil && b.Disclosures.Schema == "finrun-disclosure.2" {
		return "ready"
	}
	if info, e := os.Stat(dir); e != nil || !info.IsDir() {
		return ""
	}
	base := filepath.Join(dir, run.AnalysisRef)
	if _, e := os.Lstat(base + ".disclosures-v2.json"); e == nil {
		return "no_verified_notes"
	}
	if _, e := os.Lstat(base + ".notes-v2.failed"); e == nil {
		return "failed"
	}
	if info, e := os.Lstat(base + ".notes-v2.request"); e == nil {
		if time.Since(info.ModTime()) > 2*time.Minute {
			return "delayed"
		}
		return "preparing"
	}
	if b.Disclosures != nil {
		return "legacy"
	}
	return "available"
}

func (s controlStore) PrepareDisclosures(ctx context.Context, owner, id string) (string, error) {
	query, err := s.GetHistoryQuery(ctx, owner, id)
	if err != nil {
		return "", err
	}
	data, ok := query.Data.(publicHistory)
	if !ok || data.Quick == nil || data.DisclosureStatus == "" {
		return "", taskapi.ErrConflict
	}
	if data.DisclosureStatus != "available" && data.DisclosureStatus != "legacy" {
		return data.DisclosureStatus, nil
	}
	run, err := s.historyRun(ctx, owner, id)
	if err != nil {
		return "", err
	}
	if !run.Quick() || run.Status != "succeeded" || !investigationDigest.MatchString(run.AnalysisRef) {
		return "", taskapi.ErrConflict
	}
	raw, err := s.runtime.load(ctx, taskstore.Attempt{Run: run, RunID: id}, run.AnalysisRef)
	if err != nil || len(raw) > history.MaxEnvelopeBytes || snapshot.Digest(raw) != run.AnalysisRef {
		return "", taskapi.ErrInvalidInput
	}
	if err = writePreparationFile(s.runtime.cfg.InvestigationPreparationDir, run.AnalysisRef+".notes-v2.request", raw); err != nil {
		return "", err
	}
	return "preparing", nil
}
