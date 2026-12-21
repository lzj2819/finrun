package history

import (
	"bytes"
	"encoding/base64"
	"encoding/json"
	"maps"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"testing"

	"finrun/internal/snapshot"
)

var duplicateKeyRe = regexp.MustCompile(`"schema_version":\s*"history-envelope\.1\.0"`)

// Exercise inclusive limits using source-valid JSON, rather than accepting a
// truncated response or testing constants without parsing the envelope.
func TestHistoryEnvelopeRawAndRequestBoundaries(t *testing.T) {
	raw := fixture(t, "history-cn-controlled.json")
	obj, _ := snapshot.DecodeObject(raw)
	obj["request_count"] = 32
	encoded, _ := Canonical(obj)
	if _, err := Validate(encoded); err != nil {
		t.Fatal("32 requests rejected", err)
	}
	obj["request_count"] = 33
	encoded, _ = Canonical(obj)
	if _, err := Validate(encoded); err == nil {
		t.Fatal("33 requests accepted")
	}
	obj["request_count"] = 32
	records := obj["raw_responses"].([]any)
	total := 0
	for _, item := range records {
		r := item.(map[string]any)
		body, err := base64.StdEncoding.DecodeString(r["body_base64"].(string))
		if err != nil {
			t.Fatal(err)
		}
		total += len(body)
	}
	r := map[string]any{"id": "boundary.raw", "provider": "controlled", "kind": "boundary", "request": map[string]any{"url": "https://example.invalid"}}
	obj["raw_responses"] = append(records, r)
	body := append([]byte("{}"), bytes.Repeat([]byte{' '}, MaxRawBytes-total-2)...)
	setBody := func(body []byte) {
		r["body_base64"] = base64.StdEncoding.EncodeToString(body)
		r["bytes"] = len(body)
		r["sha256"] = snapshot.Digest(body)
	}
	setBody(body)
	encoded, _ = Canonical(obj)
	if _, err := Validate(encoded); err != nil {
		t.Fatal("12MiB aggregate rejected", err)
	}
	setBody(append(body, ' '))
	encoded, _ = Canonical(obj)
	if _, err := Validate(encoded); err == nil {
		t.Fatal("raw aggregate over 12MiB accepted")
	}
	// Whitespace is valid outside JSON and must still count toward the HTTP result limit.
	padded := append(raw, bytes.Repeat([]byte{' '}, MaxEnvelopeBytes-len(raw))...)
	if _, err := Validate(padded); err != nil {
		t.Fatal("24MiB envelope rejected", err)
	}
	if _, err := Validate(append(padded, ' ')); err == nil {
		t.Fatal("envelope over 24MiB accepted")
	}
}

func fixture(t *testing.T, name string) []byte {
	t.Helper()
	raw, err := os.ReadFile(filepath.Join("..", "..", "contracts", "fixtures", name))
	if err != nil {
		t.Fatal(err)
	}
	return raw
}
func TestPythonCanonicalVectors(t *testing.T) {
	var vectors []struct {
		Value     json.RawMessage `json:"value"`
		Canonical string          `json:"canonical"`
		Hash      string          `json:"sha256"`
	}
	if err := json.Unmarshal(fixture(t, "history-canonical.json"), &vectors); err != nil {
		t.Fatal(err)
	}
	for _, v := range vectors {
		obj, err := snapshot.DecodeObject(v.Value)
		if err != nil {
			t.Fatal(err)
		}
		raw, err := Canonical(obj)
		if err != nil || string(raw) != v.Canonical || snapshot.Digest(raw) != v.Hash {
			t.Fatalf("canonical mismatch: %s %v", raw, err)
		}
	}
	if _, err := Canonical(map[string]any{"amount": 1.2}); err == nil {
		t.Fatal("accepted lossy floating point")
	}
}
func TestControlledThreeMarkets(t *testing.T) {
	for _, market := range []string{"cn", "hk", "us"} {
		t.Run(market, func(t *testing.T) {
			env, err := Validate(fixture(t, "history-"+market+"-controlled.json"))
			if err != nil {
				t.Fatal(err)
			}
			if env.Dataset.Company.Market != strings.ToUpper(market) {
				t.Fatal("wrong identity")
			}
		})
	}
}

func TestHKTotalMappingIsVersionedAndCannotRelabelTurnover(t *testing.T) {
	for _, name := range []string{"total-v2", "turnover-v1"} {
		a, err := ValidateAnalysis(fixture(t, "history-analysis-hk-"+name+"-controlled.json"))
		if err != nil {
			t.Fatal(err)
		}
		plan, err := BuildAnalysis(a)
		if err != nil {
			t.Fatal(err)
		}
		f := plan.Periods[0].Fields["revenue"]
		p := plan.Periods[0].Plans["revenue"]
		if name == "total-v2" {
			if plan.MappingVersion != HKMappingVersion || p.State != "verified" || stringPtr(f.Value) != "751766000000" || stringPtr(f.SourceField) != "004001999" {
				t.Fatal(f, p)
			}
		} else if stringPtr(f.Value) != "743689000000" || p.State != "unknown" || p.Reason != "legacy_HK_revenue_total_unconfirmed" {
			t.Fatal("legacy amount changed or total was guessed", f, p)
		}
	}
	obj, _ := snapshot.DecodeObject(fixture(t, "history-hk-turnover-v1-controlled.json"))
	d := obj["dataset"].(map[string]any)
	d["mapping_version"] = HKMappingVersion
	obj["input_hash"], _ = Hash(d)
	encoded, _ := Canonical(d)
	effective, _ := snapshot.DecodeObject(encoded)
	delete(effective, "observed_at")
	for _, p := range effective["periods"].([]any) {
		for _, f := range p.(map[string]any)["fields"].(map[string]any) {
			delete(f.(map[string]any), "source_ref")
		}
	}
	obj["effective_hash"], _ = Hash(effective)
	raw, _ := Canonical(obj)
	if _, err := Validate(raw); err == nil {
		t.Fatal("legacy turnover relabelled as verified total")
	}
}
func TestBuildAnalysisBindsSourceRegistry(t *testing.T) {
	a, err := ValidateAnalysis(fixture(t, "history-analysis-hk-total-v2-controlled.json"))
	if err != nil {
		t.Fatal(err)
	}
	plan, err := BuildAnalysis(a)
	if err != nil {
		t.Fatal(err)
	}
	raw, err := json.Marshal(plan)
	if err != nil {
		t.Fatal(err)
	}
	obj, err := snapshot.DecodeObject(raw)
	if err != nil {
		t.Fatal(err)
	}
	registry, ok := obj["source_registry"].(map[string]any)
	if !ok {
		t.Fatal("source registry is missing")
	}
	for _, period := range plan.Periods {
		for _, field := range period.Fields {
			if field.Value == nil {
				continue
			}
			if field.SourceRef == nil || registry[*field.SourceRef] == nil {
				t.Fatal("available fact is not bound to its source record")
			}
		}
	}
	ref := plan.Periods[0].Fields["revenue"].SourceRef
	record := registry[*ref].(map[string]any)
	if record["provider"] != "controlled" || record["sha256"] != *ref || record["kind"] == "" {
		t.Fatal(record)
	}
	request := record["request"].(map[string]any)
	if request["url"] == "" {
		t.Fatal(request)
	}
	for _, forbidden := range []string{"body_base64", "headers", "Cookie", "Authorization"} {
		if strings.Contains(string(raw), forbidden) {
			t.Fatalf("source registry leaked %s", forbidden)
		}
	}
}

func TestBuildAnalysisRejectsConflictingSourceMetadata(t *testing.T) {
	a, err := ValidateAnalysis(fixture(t, "history-analysis-hk-total-v2-controlled.json"))
	if err != nil {
		t.Fatal(err)
	}
	records := a.History.Object["raw_responses"].([]any)
	duplicate := maps.Clone(records[0].(map[string]any))
	duplicate["provider"] = "conflicting_provider"
	a.Object["raw_responses"] = append(a.Object["raw_responses"].([]any), duplicate)
	if _, err = BuildAnalysis(a); err == nil {
		t.Fatal("conflicting metadata for the same content hash accepted")
	}
}

func TestBuildAnalysisDeduplicatesSDKMetadata(t *testing.T) {
	a, err := ValidateAnalysis(fixture(t, "history-analysis-hk-total-v2-controlled.json"))
	if err != nil {
		t.Fatal(err)
	}
	records := a.History.Object["raw_responses"].([]any)
	duplicate := maps.Clone(records[0].(map[string]any))
	duplicate["provider"] = "akshare"
	duplicate["kind"] = "sdk_metadata"
	a.Object["raw_responses"] = append(a.Object["raw_responses"].([]any), duplicate)
	plan, err := BuildAnalysis(a)
	if err != nil {
		t.Fatal(err)
	}
	ref := plan.Periods[0].Fields["revenue"].SourceRef
	if plan.SourceRegistry[*ref].Provider != "controlled" {
		t.Fatal("SDK transport metadata replaced the direct source")
	}
}

func TestBuildAnalysisDeduplicatesUncitedSDKDateLists(t *testing.T) {
	raw := fixture(t, "history-analysis-hk-total-v2-controlled.json")
	a, err := ValidateAnalysis(raw)
	if err != nil {
		t.Fatal(err)
	}
	listBody := []byte(`{"data":[{"REPORT_DATE":"2026-09-30"},{"REPORT_DATE":"2026-06-30"}]}`)
	ref := snapshot.Digest(listBody)
	makeMetadata := func(id, endpoint, observed string) map[string]any {
		return map[string]any{"id": id, "kind": "sdk_metadata", "provider": "akshare", "sha256": ref,
			"bytes": len(listBody), "body_base64": base64.StdEncoding.EncodeToString(listBody),
			"started_at": observed, "finished_at": observed,
			"request": map[string]any{"method": "GET", "url": "https://emweb.securities.eastmoney.com/PC_HSF10/NewFinanceAnalysis/" + endpoint + "?companyType=4&reportDateType=0&code=SH601668"}}
	}
	income := makeMetadata("sdk.007", "lrbDateAjaxNew", "2026-12-02T20:52:58.732545+08:00")
	cashflow := makeMetadata("sdk.012", "xjllbDateAjaxNew", "2026-12-02T20:53:03.486314+08:00")
	a.Object["raw_responses"] = append(a.Object["raw_responses"].([]any), income, cashflow)
	recordsBefore, err := json.Marshal(a.Object["raw_responses"])
	if err != nil {
		t.Fatal(err)
	}
	plan, err := BuildAnalysis(a)
	if err != nil {
		t.Fatal(err)
	}
	record := plan.SourceRegistry[ref]
	if record.Request["url"] != income["request"].(map[string]any)["url"] || record.StartedAt != income["started_at"] {
		t.Fatalf("unexpected representative metadata: %+v", record)
	}
	recordsAfter, err := json.Marshal(a.Object["raw_responses"])
	if err != nil || !bytes.Equal(recordsBefore, recordsAfter) {
		t.Fatal("date-list selection mutated the verified raw request records", err)
	}
	first := a.History.Dataset.Periods[0]
	fact := first.Fields["revenue"]
	fact.SourceRef = &ref
	first.Fields["revenue"] = fact
	if _, err = BuildAnalysis(a); err == nil || err.Error() != "conflicting source registry metadata" {
		t.Fatal("ambiguous field source was accepted", err)
	}
}

func TestRehashedAmountMustStillMatchSource(t *testing.T) {
	raw := fixture(t, "history-cn-controlled.json")
	obj, _ := snapshot.DecodeObject(raw)
	dataset := obj["dataset"].(map[string]any)
	p := dataset["periods"].([]any)[0].(map[string]any)
	p["fields"].(map[string]any)["total_assets"].(map[string]any)["value_decimal"] = "7"
	obj["input_hash"], _ = Hash(dataset)
	encoded, _ := Canonical(dataset)
	effective, _ := snapshot.DecodeObject(encoded)
	delete(effective, "observed_at")
	for _, row := range effective["periods"].([]any) {
		for _, fact := range row.(map[string]any)["fields"].(map[string]any) {
			delete(fact.(map[string]any), "source_ref")
		}
	}
	obj["effective_hash"], _ = Hash(effective)
	obj["signal_hash"], _ = SignalHash(dataset)
	tampered, _ := Canonical(obj)
	if _, err := Validate(tampered); err == nil || !strings.Contains(err.Error(), "bound to source") {
		t.Fatalf("accepted forged field: %v", err)
	}
}
func TestRejectDuplicateAndUnboundRaw(t *testing.T) {
	raw := fixture(t, "history-cn-controlled.json")
	// Whitespace-tolerant duplicate-key injection: the value may be pretty- or
	// compact-printed depending on how the fixture was regenerated.
	duplicate := duplicateKeyRe.ReplaceAllString(string(raw), `"schema_version":"bad",$0`)
	if duplicate == string(raw) {
		t.Fatal("fixture schema marker not found for duplication")
	}
	if _, err := Validate([]byte(duplicate)); err == nil {
		t.Fatal("duplicate accepted")
	}
	obj, _ := snapshot.DecodeObject(raw)
	r := obj["raw_responses"].([]any)[0].(map[string]any)
	r["body_base64"] = "e30="
	encoded, _ := Canonical(obj)
	if _, err := Validate(encoded); err == nil {
		t.Fatal("corrupt source accepted")
	}
}
func TestNormalizeAndExactSourceDecimal(t *testing.T) {
	for _, x := range []struct{ Market, Code, Want string }{{"CN", "SH600036", "600036.SH"}, {"HK", "700.HK", "00700"}, {"US", "aapl", "AAPL"}} {
		got, err := Normalize(x.Market, x.Code)
		if err != nil || got != x.Want {
			t.Fatal(x, got, err)
		}
	}
	for _, code := range []string{"../TEST", "https://example.com", "AAPL/US"} {
		if _, err := Normalize("US", code); err == nil {
			t.Fatal("unsafe code accepted")
		}
	}
	for _, x := range []struct{ Raw, Want string }{{"9007199254740993.0100", "9007199254740993.01"}, {"1.23e2", "123"}, {"-0.000", "0"}, {"1e-3", "0.001"}} {
		got, ok := decimalSource(json.Number(x.Raw))
		if !ok || got != x.Want {
			t.Fatal(x, got, ok)
		}
	}
}

// Optional historical artifacts are never rewritten, copied into fixtures or
// required on a clean checkout. The delivery script runs this over all D1 cases.
func TestHistoricalD1Envelopes(t *testing.T) {
	index := filepath.Join("..", "..", "docs", "evidence", "d1-history-20261020.json")
	data, err := os.ReadFile(index)
	if err != nil {
		t.Skip("historical evidence index unavailable")
	}
	var manifest struct {
		Datasets []struct {
			Market string `json:"market"`
			Code   string `json:"code"`
			Path   string `json:"envelope"`
			SHA    string `json:"envelope_sha256"`
		} `json:"datasets"`
	}
	if err = json.Unmarshal(data, &manifest); err != nil {
		t.Fatal(err)
	}
	for _, c := range manifest.Datasets {
		t.Run(c.Market+"-"+c.Code, func(t *testing.T) {
			path := filepath.Join("..", "..", filepath.FromSlash(strings.ReplaceAll(c.Path, `\`, "/")))
			raw, e := os.ReadFile(path)
			if os.IsNotExist(e) {
				t.Skip("historical artifact not shipped")
			}
			if e != nil {
				t.Fatal(e)
			}
			if snapshot.Digest(raw) != c.SHA {
				t.Fatal("historical source artifact hash changed")
			}
			if _, e = Validate(raw); e != nil {
				t.Fatal(e)
			}
		})
	}
}
