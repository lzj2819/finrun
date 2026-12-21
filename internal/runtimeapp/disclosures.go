package runtimeapp

import (
	"context"
	"encoding/json"
	"finrun/internal/history"
	"finrun/internal/taskapi"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"time"

	"finrun/internal/snapshot"
	"finrun/internal/taskstore"
)

// Excerpts are a reversible display overlay from the trusted preparation
// directory. They never modify a published report, model claim or monitor.
type disclosureNotes struct {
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
	Topic   string `json:"topic"`
	Page    int    `json:"page"`
	Section string `json:"section"`
	Quote   string `json:"quote"`
	Note    string `json:"note"`
	Label   string `json:"label"`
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
	path := filepath.Join(dir, run.AnalysisRef+".disclosures-v1.json")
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
	if err != nil || json.Unmarshal(raw, &d) != nil || d.Checksum != checksum || d.Schema != "finrun-disclosure.1" || d.Analysis != run.AnalysisRef || d.Code != run.CompanyCode || d.Company+" · CN · "+d.Code != b.Company || d.Period != b.Period || !officialPDF.MatchString(d.URL) || !investigationDigest.MatchString(d.PDF) || len(d.Items) == 0 || len(d.Items) > 4 || len(d.Pages) > 40 || d.Total > 800 {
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
	topics := map[string]string{"revenue": "营业收入", "profit": "归母净利润", "cash": "经营现金流变化", "bridge": "净利润与经营现金流差额"}
	for i, v := range d.Items {
		label := topics[v.Topic]
		if label == "" || !pages[v.Page] || strings.TrimSpace(v.Quote) == "" || len(v.Quote) > 8192 || v.Section == "" || v.Note == "" {
			return
		}
		d.Items[i].Label = label
		delete(topics, v.Topic)
	}
	d.Coverage = "本次选页未提取到经营现金流变动说明。"
	if topics["cash"] == "" {
		d.Coverage = "已找到经营现金流变动说明。"
	}
	if topics["bridge"] == "" {
		d.Coverage += "利润与经营现金流的同期差额可由调节表核对。"
	} else {
		d.Coverage += "未取得可勾稽的调节表，尚不能解释同期利润与现金流差额。"
	}
	d.Coverage += "本期披露不直接解释滚动期变化。"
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
	if b.Disclosures != nil {
		return "ready"
	}
	if info, e := os.Stat(dir); e != nil || !info.IsDir() {
		return ""
	}
	base := filepath.Join(dir, run.AnalysisRef)
	if _, e := os.Lstat(base + ".disclosures-v1.json"); e == nil {
		return "no_verified_notes"
	}
	if _, e := os.Lstat(base + ".notes.failed"); e == nil {
		return "failed"
	}
	if info, e := os.Lstat(base + ".notes.request"); e == nil {
		if time.Since(info.ModTime()) > 2*time.Minute {
			return "delayed"
		}
		return "preparing"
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
	if data.DisclosureStatus != "available" {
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
	if err = writePreparationFile(s.runtime.cfg.InvestigationPreparationDir, run.AnalysisRef+".notes.request", raw); err != nil {
		return "", err
	}
	return "preparing", nil
}
