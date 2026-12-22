package history

import (
	"encoding/json"
	"finrun/internal/snapshot"
	"testing"
)

func TestAnalysisMetadataReplayedInThreeMarkets(t *testing.T) {
	for _, market := range []string{"cn", "hk", "us"} {
		t.Run(market, func(t *testing.T) {
			value, err := ValidateAnalysis(fixture(t, "history-analysis-"+market+"-controlled.json"))
			if err != nil {
				t.Fatal(err)
			}
			expected := "nonfinancial"
			if market == "cn" {
				expected = "financial"
			}
			if value.Metadata.Eligibility.State != expected {
				t.Fatal("wrong classification")
			}
		})
	}
}

func TestCNIndustryPolicyCases(t *testing.T) {
	for _, tc := range []struct{ template, industry, expected string }{
		{"4", "白酒Ⅱ", "nonfinancial"}, {"4", "未来新增分类", "unconfirmed"},
		{"4", "", "unconfirmed"}, {"4", "多元金融", "financial"},
		{"3", "银行", "financial"}, {"3", "白酒Ⅱ", "unconfirmed"}, {"9", "银行", "unconfirmed"},
	} {
		body, _ := json.Marshal(map[string]any{"jbzl": []any{map[string]any{"SECURITY_CODE": "600036", "SECUCODE": "600036.SH", "EM2016": tc.industry}}})
		sha := snapshot.Digest(body)
		e := &Envelope{Dataset: Dataset{Company: Security{Code: "600036", Exchange: "SH", SectorTemplate: tc.template, Industry: tc.industry}}, RawResponses: []RawResponse{{Kind: "company_info", SHA256: sha}}, RawBodies: map[string][]byte{sha: body}}
		got, err := cnEligibility(e)
		if err != nil || got != tc.expected {
			t.Fatalf("%+v got %s: %v", tc, got, err)
		}
	}
}

func TestCNHouseConstructionRequiresPolicyV3(t *testing.T) {
	body, _ := json.Marshal(map[string]any{"jbzl": []any{map[string]any{
		"SECURITY_CODE": "601668", "SECUCODE": "601668.SH", "EM2016": "建筑-建筑施工-房屋建筑",
	}}})
	sha := snapshot.Digest(body)
	for _, tc := range []struct{ version, policy, state string }{
		{"cn-industry-policy.2", CNMetadataPolicy, "unconfirmed"},
		{"cn-industry-policy.3", CNMetadataPolicyV3, "nonfinancial"},
		{"cn-industry-policy.4", CNMetadataPolicyV4, "nonfinancial"},
	} {
		t.Run(tc.version, func(t *testing.T) {
			company := Security{Market: "CN", Code: "601668", Exchange: "SH", SectorTemplate: "4",
				Industry: "房屋建筑", IndustryPolicy: tc.version}
			policy, err := metadataPolicy(company)
			if err != nil || policy != tc.policy {
				t.Fatalf("metadata policy = %q, %v", policy, err)
			}
			envelope := &Envelope{Dataset: Dataset{Company: company},
				RawResponses: []RawResponse{{Kind: "company_info", SHA256: sha}}, RawBodies: map[string][]byte{sha: body}}
			state, err := cnEligibility(envelope)
			if err != nil || state != tc.state {
				t.Fatalf("eligibility = %q, %v", state, err)
			}
		})
	}
}

func TestSecurityReceiptEncodingPreservesOriginalShape(t *testing.T) {
	s := Security{Market: "CN", Code: "600036", Exchange: "SH", Name: "A", SourceID: "company", SectorTemplate: "4", Industry: "未知", IndustryPolicy: "cn-industry-policy.2"}
	raw, err := json.Marshal(s)
	if err != nil {
		t.Fatal(err)
	}
	var got map[string]any
	if err := json.Unmarshal(raw, &got); err != nil {
		t.Fatal(err)
	}
	if len(got) != 6 || got["source_company_id"] != "company" {
		t.Fatalf("receipt projection changed: %s", raw)
	}
}
func TestAnalysisRejectsRehashedEligibilityAndSourceForgery(t *testing.T) {
	obj, err := snapshot.DecodeObject(fixture(t, "history-analysis-cn-controlled.json"))
	if err != nil {
		t.Fatal(err)
	}
	meta := obj["metadata"].(map[string]any)
	meta["eligibility"].(map[string]any)["state"] = "nonfinancial"
	obj["metadata_hash"], _ = Hash(meta)
	obj["analysis_input_hash"], _ = Hash(map[string]any{"history_input_hash": meta["history_input_hash"], "metadata_hash": obj["metadata_hash"], "policy_version": MetadataPolicy})
	raw, _ := Canonical(obj)
	if _, err = ValidateAnalysis(raw); err == nil {
		t.Fatal("rehashed false eligibility accepted")
	}
}
func TestClassificationUsesOfficialIdentifiersAndRejectsUnknown(t *testing.T) {
	for _, c := range []struct{ Code, Want string }{{"3571", "nonfinancial"}, {"6021", "financial"}, {"6311", "financial"}, {"6798", "unconfirmed"}, {"6770", "unconfirmed"}, {"9999", "unconfirmed"}} {
		if got := ClassifyUS(c.Code); got != c.Want {
			t.Fatal(c, got)
		}
	}
	if ClassifyHK("软件服务") != "nonfinancial" || ClassifyHK("银行") != "financial" || ClassifyHK("房地产投资信托") != "unconfirmed" {
		t.Fatal("wrong HK mapping")
	}
}

func TestCNUnknownIndustryPolicyV2AndTampering(t *testing.T) {
	raw := fixture(t, "history-analysis-cn-unknown-v2-controlled.json")
	analysis, err := ValidateAnalysis(raw)
	if err != nil || analysis.Metadata.Policy != CNMetadataPolicy || analysis.Metadata.Eligibility.State != "unconfirmed" {
		t.Fatalf("unexpected eligibility: %v", err)
	}
	c := analysis.History.Dataset.Company
	identity, _ := Canonical(map[string]any{"schema_version": "history-identity-response.1.0", "market": c.Market, "code": c.Code, "source_company_id": c.SourceID, "history_input_hash": analysis.History.InputHash, "observed_at": analysis.Metadata.ObservedAt, "raw_responses": []any{}, "request_count": 0})
	composed, err := ComposeAnalysis(analysis.History, identity)
	if err != nil {
		t.Fatal(err)
	}
	value, err := ValidateAnalysis(composed)
	if err != nil || value.Metadata.Eligibility.State != "unconfirmed" {
		t.Fatalf("compose: %v", err)
	}
	obj, _ := snapshot.DecodeObject(raw)
	meta := obj["metadata"].(map[string]any)
	meta["eligibility"].(map[string]any)["state"] = "nonfinancial"
	obj["metadata_hash"], _ = Hash(meta)
	obj["analysis_input_hash"], _ = Hash(map[string]any{"history_input_hash": meta["history_input_hash"], "metadata_hash": obj["metadata_hash"], "policy_version": CNMetadataPolicy})
	forged, _ := Canonical(obj)
	if _, err := ValidateAnalysis(forged); err == nil {
		t.Fatal("forged CN research eligibility accepted")
	}
}
