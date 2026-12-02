package history

import (
	"encoding/base64"
	"encoding/json"
	"errors"
	"finrun/internal/snapshot"
	"strconv"
	"strings"
)

// ComposeAnalysis binds a separately acquired current profile to the exact
// original financial hash. It never re-queries or rewrites those amounts.
func ComposeAnalysis(e *Envelope, identity []byte) ([]byte, error) {
	obj, err := decodeIdentity(identity, e)
	if err != nil {
		return nil, err
	}
	c := e.Dataset.Company
	policy := MetadataPolicy
	if c.Market == "CN" && c.IndustryPolicy == "cn-industry-policy.2" {
		policy = CNMetadataPolicy
	}
	elig := Eligibility{State: "unconfirmed"}
	fiscal := FiscalProfile{Policy: "current_profile_not_historical_proof"}
	ref, field, fiscalField, label := "", "", "", ""
	var classification any
	records := list(obj["raw_responses"])
	if c.Market == "CN" {
		if len(records) != 0 {
			return nil, errors.New("unexpected CN profile")
		}
		for _, r := range e.RawResponses {
			if r.Kind == "company_type" {
				ref = r.SHA256
				values := hiddenValues(e.RawBodies[ref], "hidctype")
				if len(values) != 1 {
					return nil, errors.New("CN type ambiguous")
				}
				label = values[0]
			}
		}
		field = "companyType"
		fiscalField = field
		classification = label
		fiscal.YearEnd = yearEnd("12-31")
		fiscal.Policy = "verified_cn_calendar_report_contract"
		if label == "4" {
			elig.State = "nonfinancial"
		} else if contains([]string{"1", "2", "3"}, label) {
			elig.State = "financial"
		}
		if policy == CNMetadataPolicy {
			elig.State, err = cnEligibility(e)
			if err != nil {
				return nil, err
			}
		}
	} else {
		if len(records) != 1 {
			return nil, errors.New("unique profile required")
		}
		var raw RawResponse
		encoded, _ := json.Marshal(records[0])
		if json.Unmarshal(encoded, &raw) != nil {
			return nil, errors.New("invalid profile")
		}
		body, err := rawBody(raw)
		if err != nil {
			return nil, err
		}
		source := decodeSource(body)
		ref = raw.SHA256
		if c.Market == "HK" {
			rows := list(dict(source["result"])["data"])
			if len(rows) != 1 {
				return nil, errors.New("unique HK profile required")
			}
			row := dict(rows[0])
			classification = row["BELONG_INDUSTRY"]
			label, _ = classification.(string)
			elig.State = ClassifyHK(label)
			field = "BELONG_INDUSTRY"
			fiscalField = "YEAR_SETTLE_DAY"
			fiscal.YearEnd = yearEnd(textValue(row[fiscalField]))
		} else {
			classification = source["sic"]
			label, _ = classification.(string)
			elig.State = ClassifyUS(label)
			field = "sic"
			fiscalField = "fiscalYearEnd"
			fiscal.YearEnd = yearEnd(textValue(source[fiscalField]))
		}
	}
	if ref == "" {
		return nil, errors.New("profile source absent")
	}
	elig.SourceRef = &ref
	elig.SourceField = &field
	if classification != nil {
		elig.Classification = &label
	}
	fiscal.SourceRef = &ref
	fiscal.SourceField = &fiscalField
	meta := map[string]any{"schema_version": "history-metadata.1.0", "policy_version": policy, "history_input_hash": e.InputHash, "observed_at": obj["observed_at"], "company": map[string]any{"market": c.Market, "code": c.Code, "exchange": c.Exchange, "source_company_id": c.SourceID}, "eligibility": elig, "fiscal_profile": fiscal}
	// Preserve a missing classification as null rather than inventing an empty label.
	if classification == nil {
		meta["eligibility"] = map[string]any{"state": elig.State, "classification": nil, "source_ref": ref, "source_field": field}
	}
	metadataRaw, err := json.Marshal(meta)
	if err != nil {
		return nil, err
	}
	meta, err = snapshot.DecodeObject(metadataRaw)
	if err != nil {
		return nil, err
	}
	mh, err := Hash(meta)
	if err != nil {
		return nil, err
	}
	ah, _ := Hash(map[string]any{"history_input_hash": e.InputHash, "metadata_hash": mh, "policy_version": policy})
	result := map[string]any{"schema_version": "history-analysis-envelope.1.0", "history": e.Object, "metadata": meta, "metadata_hash": mh, "analysis_input_hash": ah, "raw_responses": records, "request_count": e.RequestCount + number(obj["request_count"])}
	raw, err := Canonical(result)
	if err != nil {
		return nil, err
	}
	if _, err = ValidateAnalysis(raw); err != nil {
		return nil, err
	}
	return raw, nil
}
func decodeIdentity(raw []byte, e *Envelope) (map[string]any, error) {
	obj, err := decodeObjectIdentity(raw)
	if err != nil {
		return nil, err
	}
	c := e.Dataset.Company
	if obj["schema_version"] != "history-identity-response.1.0" || obj["history_input_hash"] != e.InputHash || obj["market"] != c.Market || obj["code"] != c.Code || obj["source_company_id"] != c.SourceID {
		return nil, errors.New("identity response is not bound to frozen view")
	}
	count, ok := obj["request_count"].(json.Number)
	n, parseErr := strconv.Atoi(string(count))
	if !ok || parseErr != nil || n < 0 || n+e.RequestCount > 32 {
		return nil, errors.New("invalid identity source budget")
	}
	return obj, nil
}
func rawBody(r RawResponse) ([]byte, error) {
	b, err := base64.StdEncoding.Strict().DecodeString(r.Base64)
	if err != nil || len(b) != r.Bytes || len(b) > MaxRawBytes || snapshot.Digest(b) != r.SHA256 {
		return nil, errors.New("metadata raw mismatch")
	}
	return b, nil
}
func decodeObjectIdentity(raw []byte) (map[string]any, error) {
	if len(raw) > MaxEnvelopeBytes {
		return nil, errors.New("identity result too large")
	}
	obj := decodeSource(raw)
	if obj == nil || !keys(obj, "schema_version history_input_hash market code source_company_id observed_at raw_responses request_count", "") {
		return nil, errors.New("invalid identity result keys")
	}
	if !strings.HasPrefix(textValue(obj["observed_at"]), "20") {
		return nil, errors.New("invalid observation time")
	}
	return obj, nil
}
