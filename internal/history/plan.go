package history

// The calculation plan is built only from a replay-validated source envelope.
// Current fiscalYearEnd alone cannot establish historical YTD boundaries.
import (
	"encoding/json"
	"errors"
	"fmt"
	"net/url"
	"reflect"
	"sort"
	"strconv"
	"strings"
	"time"

	"finrun/internal/snapshot"
)

const AnalysisVersion = "history-analysis.1.0"

type FactPlan struct {
	EvidenceID  string   `json:"evidence_id"`
	State       string   `json:"state"`
	Reason      string   `json:"reason,omitempty"`
	FiscalYear  int      `json:"fiscal_year"`
	Stage       string   `json:"stage"`
	FiscalStart string   `json:"fiscal_start"`
	FiscalEnd   string   `json:"fiscal_end"`
	Calendar    string   `json:"calendar"`
	Basis       string   `json:"basis"`
	Definition  string   `json:"definition"`
	Scope       string   `json:"scope"`
	Standard    string   `json:"standard"`
	Proof       []string `json:"proof"`
}
type AnalysisPeriod struct {
	Period
	Plans map[string]FactPlan `json:"plans"`
}
type SourceRecord struct {
	SHA256     string         `json:"sha256"`
	Provider   string         `json:"provider"`
	Kind       string         `json:"kind"`
	Request    map[string]any `json:"request"`
	StartedAt  string         `json:"started_at,omitempty"`
	FinishedAt string         `json:"finished_at,omitempty"`
	HTTPStatus int            `json:"http_status,omitempty"`
	Bytes      int            `json:"bytes"`
}
type AnalysisInput struct {
	Version        string                  `json:"schema_version"`
	MappingVersion string                  `json:"mapping_version"`
	PlanVersion    string                  `json:"plan_version"`
	Company        Security                `json:"company"`
	ObservedAt     string                  `json:"observed_at"`
	HistoryHash    string                  `json:"history_input_hash"`
	MetadataHash   string                  `json:"metadata_hash"`
	Eligibility    Eligibility             `json:"eligibility"`
	SourceQuality  string                  `json:"source_quality"`
	DisplayPeriods []string                `json:"display_periods"`
	Periods        []AnalysisPeriod        `json:"periods"`
	SourceRegistry map[string]SourceRecord `json:"source_registry"`
}

func day(s string) time.Time { t, _ := time.Parse("2006-01-02", s); return t }
func dateText(v any) string {
	s, _ := v.(string)
	if len(s) >= 10 && ValidDate(s[:10]) {
		return s[:10]
	}
	return ""
}
func number(v any) int                       { s := fmt.Sprint(v); n, _ := strconv.Atoi(s); return n }
func textValue(v any) string                 { s, _ := v.(string); return s }
func decodeSource(raw []byte) map[string]any { v, _ := snapshot.DecodeObject(raw); return v }
func dict(v any) map[string]any              { m, _ := v.(map[string]any); return m }
func list(v any) []any                       { a, _ := v.([]any); return a }
func stringPtr(p *string) string {
	if p == nil {
		return ""
	}
	return *p
}

// sourceRegistry joins field source_ref values to validated public-source
// metadata. It deliberately copies no response bodies or request headers.
func sourceRegistry(a *AnalysisEnvelope) (map[string]SourceRecord, error) {
	out := map[string]SourceRecord{}
	cited := map[string]bool{stringPtr(a.Metadata.Eligibility.SourceRef): true, stringPtr(a.Metadata.Fiscal.SourceRef): true}
	for _, period := range a.History.Dataset.Periods {
		for _, fact := range period.Fields {
			if fact.SourceRef != nil {
				cited[*fact.SourceRef] = true
			}
		}
	}
	for _, object := range []map[string]any{a.History.Object, a.Object} {
		for _, item := range list(object["raw_responses"]) {
			raw := dict(item)
			sha, provider, kind := textValue(raw["sha256"]), textValue(raw["provider"]), textValue(raw["kind"])
			request := dict(raw["request"])
			method, sourceURL := textValue(request["method"]), textValue(request["url"])
			parsed, err := url.Parse(sourceURL)
			started, finished := textValue(raw["started_at"]), textValue(raw["finished_at"])
			var startErr, finishErr error
			if started != "" {
				_, startErr = time.Parse(time.RFC3339Nano, started)
			}
			if finished != "" {
				_, finishErr = time.Parse(time.RFC3339Nano, finished)
			}
			status, bytes := number(raw["http_status"]), number(raw["bytes"])
			if !digestRE.MatchString(sha) || provider == "" || len(provider) > 64 || kind == "" || len(kind) > 64 ||
				(method != "" && method != "GET" && method != "POST") || err != nil || parsed.Scheme != "https" || parsed.Host == "" ||
				startErr != nil || finishErr != nil || status != 0 && (status < 100 || status > 599) || bytes < 0 {
				return nil, errors.New("invalid source registry metadata")
			}
			cleanRequest := map[string]any{"url": sourceURL}
			if method != "" {
				cleanRequest["method"] = method
			}
			for _, key := range []string{"params", "form"} {
				if value, ok := request[key]; ok && value != nil {
					cleanRequest[key] = value
				}
			}
			record := SourceRecord{SHA256: sha, Provider: provider, Kind: kind, Request: cleanRequest,
				StartedAt: started, FinishedAt: finished, HTTPStatus: status, Bytes: bytes}
			if previous, exists := out[sha]; exists && !reflect.DeepEqual(previous, record) {
				// SDK metadata can repeat a direct response with a different
				// provider/kind. Keep the direct source record; never allow two
				// distinct non-SDK provenance claims for one content hash.
				if kind == "sdk_metadata" && previous.Kind != "sdk_metadata" {
					continue
				}
				if previous.Kind == "sdk_metadata" && kind != "sdk_metadata" {
					out[sha] = record
					continue
				}
				// An SDK can retrieve the same date list from different
				// endpoints. Both requests remain in the frozen envelope.
				// The content-keyed projection can use the first occurrence
				// only when nothing cites this otherwise ambiguous source.
				if kind == "sdk_metadata" && previous.Kind == "sdk_metadata" &&
					provider == previous.Provider && bytes == previous.Bytes && !cited[sha] {
					continue
				}
				return nil, errors.New("conflicting source registry metadata")
			}
			out[sha] = record
		}
	}
	if len(out) == 0 {
		return nil, errors.New("source registry is empty")
	}
	return out, nil
}

// BuildAnalysis preserves every input amount; plans add independently proven
// context and never silently transform a selected source value into YTD.
func BuildAnalysis(a *AnalysisEnvelope) (AnalysisInput, error) {
	if a == nil || a.History == nil {
		return AnalysisInput{}, errors.New("validated analysis envelope required")
	}
	e := a.History
	d := e.Dataset
	out := AnalysisInput{Version: AnalysisVersion, MappingVersion: d.MappingVersion, PlanVersion: "source-fiscal-plan.2", Company: d.Company, ObservedAt: d.ObservedAt, HistoryHash: e.InputHash, MetadataHash: a.MetadataHash, Eligibility: a.Metadata.Eligibility, SourceQuality: e.Quality, DisplayPeriods: d.DisplayPeriods, Periods: []AnalysisPeriod{}}
	registry, err := sourceRegistry(a)
	if err != nil {
		return AnalysisInput{}, err
	}
	out.SourceRegistry = registry
	var profile map[string]any
	var usFacts map[string]any
	for _, raw := range a.RawResponses {
		if raw.Kind == "sec_profile" {
			profile = decodeSource(a.RawBodies[raw.SHA256])
		}
	}
	for _, raw := range e.RawResponses {
		if raw.Kind == "companyfacts" {
			usFacts = dict(dict(decodeSource(e.RawBodies[raw.SHA256])["facts"])["us-gaap"])
		}
	}
	for _, p := range d.Periods {
		ap := AnalysisPeriod{Period: p, Plans: map[string]FactPlan{}}
		standard := ""
		for _, item := range list(dict(e.Object["dataset"])["periods"]) {
			m := dict(item)
			if m["period_end"] == p.End {
				standard = textValue(m["accounting_standard"])
			}
		}
		var usBase FactPlan
		if d.Company.Market == "US" {
			for _, f := range p.Fields {
				if f.SourceRef != nil {
					dummy := f
					dummy.Basis = "instant"
					usBase = usPlan(FactPlan{State: "unknown", Reason: "historical_fiscal_context_unconfirmed", Standard: standard, Proof: []string{}}, p, dummy, e, profile, a, usFacts)
					break
				}
			}
		}
		for field, f := range p.Fields {
			plan := FactPlan{EvidenceID: "field:" + e.InputHash + ":" + p.End + ":" + field, State: "unknown", Reason: "historical_fiscal_context_unconfirmed", Definition: field + ":" + stringPtr(f.SourceField), Standard: standard, Proof: []string{}}
			if f.SourceRef != nil {
				plan.Proof = append(plan.Proof, *f.SourceRef)
			}
			switch d.Company.Market {
			case "CN":
				plan = cnPlan(plan, p, f)
			case "HK":
				plan = hkPlan(plan, p, f, e)
			case "US":
				base := usBase
				base.EvidenceID = plan.EvidenceID
				base.Definition = plan.Definition
				base.Proof = append(append([]string{}, plan.Proof...), base.Proof...)
				plan = base
				if f.Basis == "duration" {
					plan.Basis = "year_to_date"
					if stringPtr(f.Start) != plan.FiscalStart {
						plan.State = "unknown"
						plan.Reason = "selected_flow_is_not_verified_YTD"
					}
				} else {
					plan.Basis = "instant"
				}
			}
			if f.Value == nil {
				plan.State = "unknown"
				plan.Reason = "missing_field:" + stringPtr(f.Missing)
			}
			if d.Company.Market == "HK" && d.MappingVersion == LegacyMappingVersion && field == "revenue" {
				plan.State = "unknown"
				plan.Reason = "legacy_HK_revenue_total_unconfirmed"
			}
			ap.Plans[field] = plan
		}
		out.Periods = append(out.Periods, ap)
	}
	raw, err := json.Marshal(out)
	if err != nil || len(raw) > 2<<20 {
		return AnalysisInput{}, errors.New("analysis input exceeds 2 MiB")
	}
	return out, nil
}
func cnPlan(pl FactPlan, p Period, f Fact) FactPlan {
	if pl.Standard != "source_consolidated_cn" {
		return pl
	}
	stage := map[string]string{"03-31": "Q1", "06-30": "H1", "09-30": "Q3", "12-31": "FY"}[p.End[5:]]
	if stage == "" || stage != p.ReportType || f.SourceRef == nil {
		return pl
	}
	pl.FiscalYear, _ = strconv.Atoi(p.End[:4])
	pl.Stage = stage
	pl.FiscalStart = p.End[:4] + "-01-01"
	pl.FiscalEnd = p.End[:4] + "-12-31"
	pl.Calendar = "calendar:12-31"
	pl.Scope = "consolidated"
	pl.Basis = "year_to_date"
	if f.Basis == "instant" {
		pl.Basis = "instant"
	} else if stringPtr(f.Start) != pl.FiscalStart {
		return pl
	}
	pl.State = "verified"
	pl.Reason = ""
	return pl
}
func hkRows(e *Envelope, f Fact, end string) []map[string]any {
	raw := e.RawBodies[stringPtr(f.SourceRef)]
	obj := decodeSource(raw)
	rows := list(dict(obj["result"])["data"])
	out := []map[string]any{}
	for _, v := range rows {
		row := dict(v)
		if dateText(row["REPORT_DATE"]) != end {
			continue
		}
		children := list(row["VALUE_LIST"])
		if children == nil {
			children = []any{row}
		}
		for _, child := range children {
			m := dict(child)
			if m["STD_ITEM_CODE"] == stringPtr(f.SourceField) && m["ITEM_NAME"] == stringPtr(f.SourceLabel) {
				out = append(out, m)
			}
		}
	}
	return out
}
func hkPlan(pl FactPlan, p Period, f Fact, e *Envelope) FactPlan {
	rows := hkRows(e, f, p.End)
	if len(rows) != 1 {
		return pl
	}
	row := rows[0]
	end := dateText(row["ORIG_FISCAL_YEAR"])
	if end == "" || textValue(row["FISCAL_YEAR"]) != end[5:] || end < p.End {
		return pl
	}
	fyEnd := day(end)
	start := fyEnd.AddDate(-1, 0, 0).AddDate(0, 0, 1).Format("2006-01-02")
	stage := map[string]string{"001": "FY", "002": "H1", "003": "Q1", "004": "Q3"}[textValue(row["DATE_TYPE_CODE"])]
	if stage == "" || (stage == "FY") != (end == p.End) {
		return pl
	}
	labels := map[string][]string{"FY": {"年报", "年度报告"}, "H1": {"中报", "中期报告"}, "Q1": {"一季报", "第一季度报告"}, "Q3": {"三季报", "第三季度报告"}}
	if !contains(labels[stage], p.ReportType) || textValue(row["REPORT_TYPE"]) != p.ReportType {
		return pl
	}
	pl.FiscalYear = fyEnd.Year()
	pl.Stage = stage
	pl.FiscalStart = start
	pl.FiscalEnd = end
	pl.Calendar = "calendar:" + end[5:]
	pl.Scope = "consolidated"
	pl.Basis = "year_to_date"
	if pl.Standard == "" || pl.Standard != textValue(row["ACCOUNT_STANDARD"]) {
		return pl
	}
	if f.Basis == "instant" {
		pl.Basis = "instant"
	} else if stringPtr(f.Start) != start || dateText(row["START_DATE"]) != start {
		return pl
	}
	pl.State = "verified"
	pl.Reason = ""
	return pl
}

type filingAnchor struct{ accn, form, end string }

func secAnchors(profile map[string]any) []filingAnchor {
	f := dict(dict(profile["filings"])["recent"])
	forms, ends, accns := list(f["form"]), list(f["reportDate"]), list(f["accessionNumber"])
	out := []filingAnchor{}
	for i, v := range forms {
		form := textValue(v)
		if i >= len(ends) || i >= len(accns) || (form != "10-K" && form != "10-Q" && form != "10-K/A" && form != "10-Q/A") {
			continue
		}
		end := dateText(ends[i])
		if end != "" {
			out = append(out, filingAnchor{textValue(accns[i]), form, end})
		}
	}
	return out
}
func usPlan(pl FactPlan, p Period, f Fact, e *Envelope, profile map[string]any, a *AnalysisEnvelope, facts map[string]any) FactPlan {
	if profile == nil || pl.Standard != "us-gaap" || f.SourceRef == nil {
		return pl
	}
	anchors := secAnchors(profile)
	var own []filingAnchor
	annualEnds := []string{}
	for _, anchor := range anchors {
		if anchor.end == p.End {
			own = append(own, anchor)
		}
		if strings.HasPrefix(anchor.form, "10-K") && anchor.end < p.End {
			annualEnds = append(annualEnds, anchor.end)
		}
	}
	if len(own) == 0 || len(annualEnds) == 0 {
		return pl
	}
	sort.Sort(sort.Reverse(sort.StringSlice(annualEnds)))
	priorEnd := annualEnds[0]
	start := day(priorEnd).AddDate(0, 0, 1).Format("2006-01-02")
	// A filing's fy/fp labels belong to that filing, so use only contexts whose
	// accession and end match its main-submissions reportDate. Comparative fy/fp
	// labels from a later filing are never treated as the historical fiscal year.
	years := map[string]int{}
	for _, concept := range facts {
		for _, unit := range dict(dict(concept)["units"]) {
			for _, v := range list(unit) {
				row := dict(v)
				if dateText(row["end"]) != p.End || dateText(row["start"]) != start {
					continue
				}
				for _, anchor := range own {
					if row["accn"] != anchor.accn {
						continue
					}
					fp := textValue(row["fp"])
					stage := map[string]string{"Q1": "Q1", "Q2": "H1", "Q3": "Q3", "FY": "FY"}[fp]
					if stage == "" || (stage == "FY") != strings.HasPrefix(anchor.form, "10-K") {
						continue
					}
					year := number(row["fy"])
					if year > 1900 && year < 2200 {
						years[stage] = year
					}
				}
			}
		}
	}
	if len(years) != 1 {
		return pl
	}
	for stage, year := range years {
		pl.Stage = stage
		pl.FiscalYear = year
	}
	pl.FiscalStart = start
	pl.FiscalEnd = ""
	if pl.Stage == "FY" {
		pl.FiscalEnd = p.End
	}
	if pl.Stage != "FY" { // For an unfinished FY, its actual end is not yet proven.
		// Its opening boundary and filing stage still prove the current YTD; TTM
		// needs the prior complete FY rather than an invented future year end.
		pl.FiscalEnd = "pending"
	}
	prior := day(priorEnd)
	priorStart := ""
	for _, end := range annualEnds[1:] {
		if end < priorEnd {
			priorStart = day(end).AddDate(0, 0, 1).Format("2006-01-02")
			break
		}
	}
	if priorStart == "" {
		return pl
	}
	days := int(prior.Sub(day(priorStart)).Hours()/24) + 1
	if days == 364 || days == 371 {
		pl.Calendar = fmt.Sprintf("weeks:%d", prior.Weekday())
	} else if days == 365 || days == 366 {
		pl.Calendar = "calendar:" + priorEnd[5:]
	} else {
		return pl
	}
	if pl.Stage == "FY" {
		fullDays := int(day(p.End).Sub(day(start)).Hours()/24) + 1
		if strings.HasPrefix(pl.Calendar, "weeks:") {
			if (fullDays != 364 && fullDays != 371) || day(p.End).Weekday() != prior.Weekday() {
				return pl
			}
		} else if p.End[5:] != priorEnd[5:] {
			return pl
		}
	}
	pl.Scope = "consolidated"
	pl.Basis = "year_to_date"
	if f.Basis == "instant" {
		pl.Basis = "instant"
	} else if stringPtr(f.Start) != start {
		return pl
	}
	for _, r := range a.RawResponses {
		if r.Kind == "sec_profile" {
			pl.Proof = append(pl.Proof, r.SHA256)
		}
	}
	pl.State = "verified"
	pl.Reason = ""
	return pl
}
