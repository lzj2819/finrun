package runtimeapp

import (
	"encoding/json"
	"finrun/internal/snapshot"
	"finrun/internal/taskstore"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func fixtureDisclosure() disclosureNotes {
	return disclosureNotes{Schema: "finrun-disclosure.2", Analysis: strings.Repeat("a", 64),
		Code: "601668", Company: "甲", Period: "2026-09-30", Disclosed: "2026-10-31T00:00:00+08:00",
		URL: "https://static.cninfo.com.cn/finalpage/2026-10-31/123.PDF", PDF: strings.Repeat("b", 64),
		Total: 12, Pages: []int{1, 2, 4, 6}, ReadPages: []int{1, 2, 4},
		Items: []disclosureItem{{Topic: "cash", Page: 4, Section: "变动原因", Quote: "主要系本期回款减少。", Note: "仅同比", AmountPage: 2, AmountQuote: "经营活动产生的现金流量净额\n-123.00"}},
		Gaps:  []disclosureGap{{Topic: "revenue", Reason: "no_reason"}, {Topic: "profit", Reason: "quarter_only", Page: 4}, {Topic: "bridge", Reason: "no_bridge"}}}
}

func TestDisclosureVerificationPagesAndGaps(t *testing.T) {
	pages := map[int]bool{1: true, 2: true, 4: true, 6: true}
	for name, change := range map[string]func(*disclosureNotes){
		"missing amount":    func(d *disclosureNotes) { d.Items[0].AmountQuote = "" },
		"unread amount":     func(d *disclosureNotes) { d.Items[0].AmountPage = 6 },
		"unread quote":      func(d *disclosureNotes) { d.Items[0].Page = 6 },
		"unread limitation": func(d *disclosureNotes) { d.Gaps[1].Page = 6 },
		"unknown reason":    func(d *disclosureNotes) { d.Gaps[0].Reason = "unknown" },
		"wrong reason":      func(d *disclosureNotes) { d.Gaps[0].Reason = "no_bridge" },
		"missing topic":     func(d *disclosureNotes) { d.Gaps = d.Gaps[1:] },
		"duplicate topic":   func(d *disclosureNotes) { d.Gaps[0].Topic = "cash" },
		"out of selection":  func(d *disclosureNotes) { d.ReadPages = append(d.ReadPages, 8) },
		"duplicate page":    func(d *disclosureNotes) { d.ReadPages = append(d.ReadPages, 4) },
	} {
		t.Run(name, func(t *testing.T) {
			d := fixtureDisclosure()
			change(&d)
			if d.validateCoverage(pages) {
				t.Fatal("invalid disclosure accepted")
			}
		})
	}
	d := fixtureDisclosure()
	d.Items = []disclosureItem{}
	d.Gaps = append(d.Gaps, disclosureGap{Topic: "cash", Reason: "no_row"})
	if !d.validateCoverage(pages) || !strings.Contains(d.Coverage, "0 项") || !strings.Contains(d.Gaps[1].Explanation, "本季度") {
		t.Fatal(d)
	}
}

func TestVerifiedDisclosureReadAndExports(t *testing.T) {
	dir := t.TempDir()
	d := fixtureDisclosure()
	run := taskstore.Run{CompanyCode: d.Code, AnalysisRef: d.Analysis, SourceMode: "online", Market: "CN"}
	raw, _ := json.Marshal(d)
	obj, _ := snapshot.DecodeObject(raw)
	delete(obj, "checksum")
	d.Checksum, _ = agentHash(obj)
	raw, _ = json.Marshal(d)
	path := filepath.Join(dir, d.Analysis+".disclosures-v2.json")
	if err := os.WriteFile(path, raw, 0600); err != nil {
		t.Fatal(err)
	}
	b := financialBrief{Company: "甲 · CN · 601668", Period: d.Period, Title: "速读"}
	attachNotes(dir, run, &b)
	if b.Disclosures == nil || len(b.Disclosures.Gaps) != 3 {
		t.Fatal("lost overlay")
	}
	for _, format := range []string{"brief", "html"} {
		out, err := b.export(format)
		if err != nil {
			t.Fatal(err)
		}
		for _, fragment := range []string{"#page=2", "#page=4", "主要系本期回款减少", "仍待核实", "本季度", "-123.00"} {
			if !strings.Contains(string(out.Data), fragment) {
				t.Fatal(format, fragment)
			}
		}
	}
	if err := os.WriteFile(path, []byte(strings.ReplaceAll(string(raw), "减少", "增加")), 0600); err != nil {
		t.Fatal(err)
	}
	b.Disclosures = nil
	attachNotes(dir, run, &b)
	if b.Disclosures != nil {
		t.Fatal("tampered quote attached")
	}
}
