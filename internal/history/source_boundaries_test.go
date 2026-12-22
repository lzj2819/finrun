package history

import (
	"bytes"
	"compress/gzip"
	"encoding/base64"
	"encoding/json"
	"strings"
	"testing"

	"finrun/internal/snapshot"
)

func gzipBody(t *testing.T, body []byte) []byte {
	t.Helper()
	var buf bytes.Buffer
	w := gzip.NewWriter(&buf)
	if _, err := w.Write(body); err != nil {
		t.Fatal(err)
	}
	if err := w.Close(); err != nil {
		t.Fatal(err)
	}
	return buf.Bytes()
}

func TestCompressedProfileSurvivesComposeValidateAndPlanning(t *testing.T) {
	a, err := ValidateAnalysis(fixture(t, "history-analysis-us-controlled.json"))
	if err != nil {
		t.Fatal(err)
	}
	r := dict(list(a.Object["raw_responses"])[0])
	body := a.RawBodies[textValue(r["sha256"])]
	wire := gzipBody(t, body)
	r["body_encoding"] = "gzip"
	r["decoded_sha256"] = snapshot.Digest(body)
	r["bytes"] = len(wire)
	r["body_base64"] = base64.StdEncoding.EncodeToString(wire)
	r["sha256"] = snapshot.Digest(wire)
	c := a.History.Dataset.Company
	identity, err := Canonical(map[string]any{"schema_version": "history-identity-response.1.0", "market": c.Market,
		"code": c.Code, "source_company_id": c.SourceID, "history_input_hash": a.History.InputHash,
		"observed_at": a.Metadata.ObservedAt, "raw_responses": []any{r}, "request_count": 1})
	if err != nil {
		t.Fatal(err)
	}
	composed, err := ComposeAnalysis(a.History, identity)
	if err != nil {
		t.Fatal(err)
	}
	result, err := ValidateAnalysis(composed)
	if err != nil {
		t.Fatal(err)
	}
	if result.Metadata.Eligibility.State != "nonfinancial" || !bytes.Equal(result.RawBodies[snapshot.Digest(wire)], wire) {
		t.Fatal("lost SEC identity or wire evidence")
	}
	if _, err = BuildAnalysis(result); err != nil {
		t.Fatal(err)
	}
	profile := result.RawResponses[0]
	for _, bad := range [][]byte{wire[:len(wire)-1], append(bytes.Clone(wire), wire...), []byte("invalid")} {
		if _, err = profileObject(profile, bad); err == nil {
			t.Fatal("invalid gzip accepted")
		}
	}
	bad := profile
	bad.Kind = "hk_profile"
	if _, err = profileObject(bad, wire); err == nil {
		t.Fatal("HK compression accepted")
	}
	bad = profile
	bad.DecodedSHA256 = strings.Repeat("0", 64)
	if _, err = profileObject(bad, wire); err == nil {
		t.Fatal("false digest accepted")
	}
	large := append([]byte("{}"), bytes.Repeat([]byte(" "), maxProfileBytes-1)...)
	bad.DecodedSHA256 = snapshot.Digest(large)
	if _, err = profileObject(bad, gzipBody(t, large)); err == nil {
		t.Fatal("decompression budget exceeded")
	}
}

func TestNonCalendarHKRequiresBothFiscalAndSourceDates(t *testing.T) {
	for _, tc := range []struct{ start, end, close, fy, stage, label, std string }{
		{"2025-04-01", "2025-06-30", "2026-03-31", "3-31", "003", "一季报", "2025-03-31"},
		{"2025-04-01", "2025-09-30", "2026-03-31", "3-31", "002", "中报", "2025-06-30"},
		{"2025-04-01", "2025-12-31", "2026-03-31", "03-31", "004", "三季报", "2025-09-30"},
		{"2025-07-01", "2026-06-30", "2026-06-30", "6-30", "001", "年报", "2025-12-31"},
	} {
		row := map[string]any{"SECUCODE": "00123.HK", "SECURITY_CODE": "00123", "FISCAL_YEAR": tc.fy,
			"ORIG_FISCAL_YEAR": tc.close, "DATE_TYPE_CODE": tc.stage, "REPORT_TYPE": tc.label,
			"ACCOUNT_STANDARD": "IFRS", "STD_REPORT_DATE": tc.std, "START_DATE": tc.start}
		meta := map[string]any{"SECUCODE": "00123.HK", "SECURITY_CODE": "00123", "FISCAL_YEAR": tc.fy,
			"REPORT_TYPE": tc.label, "ACCOUNT_STANDARD": "IFRS", "START_DATE": tc.start}
		f := Fact{End: tc.end, Start: &tc.start, Basis: "duration"}
		if !hkPeriodMatches(row, meta, f, tc.label, "IFRS") {
			t.Fatal(tc)
		}
		if hkPeriodMatches(row, nil, f, tc.label, "IFRS") {
			t.Fatal("missing report list accepted")
		}
		for key, value := range map[string]string{"STD_REPORT_DATE": "2023-09-30", "ORIG_FISCAL_YEAR": "2027-03-31", "FISCAL_YEAR": "12-31", "DATE_TYPE_CODE": "009", "SECURITY_CODE": "wrong"} {
			original := row[key]
			row[key] = value
			if hkPeriodMatches(row, meta, f, tc.label, "IFRS") {
				t.Fatal("conflicting " + key + " accepted")
			}
			row[key] = original
		}
	}
}

func TestCNVerifiedIndustryPaths(t *testing.T) {
	for _, industry := range []string{"交运设备-轨道交通设备-轨道交通设备", "医药生物-化学制药-化学制剂", "公用事业-电力-水电", "食品饮料-食品-乳制品", "食品饮料-饮料-啤酒"} {
		leaf := industry[strings.LastIndex(industry, "-")+1:]
		for _, tc := range []struct{ version, path, template, want string }{
			{"cn-industry-policy.3", industry, "4", "unconfirmed"},
			{"cn-industry-policy.4", industry, "4", "nonfinancial"},
			{"cn-industry-policy.4", leaf, "4", "unconfirmed"},
			{"cn-industry-policy.4", "银行-" + industry, "4", "financial"},
			{"cn-industry-policy.4", industry, "3", "unconfirmed"},
		} {
			raw, _ := json.Marshal(map[string]any{"jbzl": []any{map[string]any{"SECURITY_CODE": "601668", "SECUCODE": "601668.SH", "EM2016": tc.path}}})
			ref := snapshot.Digest(raw)
			e := &Envelope{Dataset: Dataset{Company: Security{Code: "601668", Exchange: "SH", Industry: leaf, IndustryPolicy: tc.version, SectorTemplate: tc.template}},
				RawResponses: []RawResponse{{Kind: "company_info", SHA256: ref}}, RawBodies: map[string][]byte{ref: raw}}
			if got, err := cnEligibility(e); err != nil || got != tc.want {
				t.Fatalf("%+v got %q %v", tc, got, err)
			}
		}
	}
}
