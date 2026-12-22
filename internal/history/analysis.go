package history

import (
	"encoding/base64"
	"encoding/json"
	"errors"
	"html"
	"regexp"
	"strconv"
	"strings"
	"time"

	"finrun/contracts/reference"
	"finrun/internal/snapshot"
)

const MetadataPolicy = "history-identity-fiscal.1"
const CNMetadataPolicy = "history-identity-fiscal.2"
const CNMetadataPolicyV3 = "history-identity-fiscal.3"
const CNMetadataPolicyV4 = "history-identity-fiscal.4"

func metadataPolicy(company Security) (string, error) {
	if company.Market != "CN" {
		return MetadataPolicy, nil
	}
	switch company.IndustryPolicy {
	case "":
		return MetadataPolicy, nil
	case "cn-industry-policy.2":
		return CNMetadataPolicy, nil
	case "cn-industry-policy.3":
		return CNMetadataPolicyV3, nil
	case "cn-industry-policy.4":
		return CNMetadataPolicyV4, nil
	default:
		return "", errors.New("unsupported CN industry policy")
	}
}

func cnEligibility(e *Envelope) (string, error) {
	c := e.Dataset.Company
	var profile []byte
	for _, r := range e.RawResponses {
		if r.Kind == "company_info" {
			if profile != nil {
				return "", errors.New("ambiguous CN company profile")
			}
			profile = e.RawBodies[r.SHA256]
		}
	}
	obj, err := snapshot.DecodeObject(profile)
	if err != nil {
		return "", errors.New("missing CN company profile")
	}
	rows, ok := obj["jbzl"].([]any)
	if !ok || len(rows) != 1 {
		return "", errors.New("invalid CN company profile")
	}
	row, ok := rows[0].(map[string]any)
	if !ok || row["SECURITY_CODE"] != c.Code || row["SECUCODE"] != c.Code+"."+c.Exchange {
		return "", errors.New("CN company profile identity mismatch")
	}
	industry := ""
	if row["EM2016"] != nil {
		var valid bool
		industry, valid = row["EM2016"].(string)
		if !valid || len([]rune(industry)) > 256 {
			return "", errors.New("invalid CN industry")
		}
	}
	parts := strings.Split(industry, "-")
	leaf := strings.TrimSpace(parts[len(parts)-1])
	if leaf != c.Industry {
		return "", errors.New("CN industry does not match frozen dataset")
	}
	var catalog struct {
		Nonfinancial      []string `json:"nonfinancial"`
		FinancialKeywords []string `json:"financial_keywords"`
	}
	if json.Unmarshal(reference.CNIndustryPolicy, &catalog) != nil {
		return "", errors.New("invalid CN industry policy")
	}
	for _, word := range catalog.FinancialKeywords {
		if strings.Contains(industry, word) && contains([]string{"1", "2", "3", "4"}, c.SectorTemplate) {
			return "financial", nil
		}
	}
	if c.SectorTemplate == "4" {
		if contains(catalog.Nonfinancial, leaf) {
			return "nonfinancial", nil
		}
		if c.IndustryPolicy == "cn-industry-policy.3" || c.IndustryPolicy == "cn-industry-policy.4" {
			var extension struct {
				Additions []string `json:"nonfinancial_additions"`
			}
			if json.Unmarshal(reference.CNIndustryPolicyV3, &extension) != nil {
				return "", errors.New("invalid CN industry policy extension")
			}
			if contains(extension.Additions, leaf) {
				return "nonfinancial", nil
			}
		}
		if c.IndustryPolicy == "cn-industry-policy.4" {
			var extension struct {
				Paths []string `json:"nonfinancial_paths"`
			}
			if json.Unmarshal(reference.CNIndustryPolicyV4, &extension) != nil {
				return "", errors.New("invalid CN industry paths")
			}
			if contains(extension.Paths, industry) {
				return "nonfinancial", nil
			}
		}
	}
	return "unconfirmed", nil
}

type Eligibility struct {
	State          string  `json:"state"`
	Classification *string `json:"classification"`
	SourceRef      *string `json:"source_ref"`
	SourceField    *string `json:"source_field"`
}
type FiscalProfile struct {
	YearEnd     *string `json:"year_end"`
	SourceRef   *string `json:"source_ref"`
	SourceField *string `json:"source_field"`
	Policy      string  `json:"policy"`
}
type Metadata struct {
	Version          string        `json:"schema_version"`
	Policy           string        `json:"policy_version"`
	HistoryInputHash string        `json:"history_input_hash"`
	ObservedAt       string        `json:"observed_at"`
	Eligibility      Eligibility   `json:"eligibility"`
	Fiscal           FiscalProfile `json:"fiscal_profile"`
}
type AnalysisEnvelope struct {
	Version      string            `json:"schema_version"`
	HistoryRaw   json.RawMessage   `json:"history"`
	Metadata     Metadata          `json:"metadata"`
	MetadataHash string            `json:"metadata_hash"`
	InputHash    string            `json:"analysis_input_hash"`
	RawResponses []RawResponse     `json:"raw_responses"`
	RequestCount int               `json:"request_count"`
	History      *Envelope         `json:"-"`
	Object       map[string]any    `json:"-"`
	RawBodies    map[string][]byte `json:"-"`
}

func ClassifyUS(sic string) string {
	if !regexp.MustCompile(`^[0-9]{3,4}$`).MatchString(sic) {
		return "unconfirmed"
	}
	code, err := strconv.Atoi(sic)
	if err != nil {
		return "unconfirmed"
	}
	var catalog struct {
		Codes []int `json:"codes"`
	}
	if json.Unmarshal(reference.SECSIC, &catalog) != nil {
		return "unconfirmed"
	}
	known := false
	for _, v := range catalog.Codes {
		if v == code {
			known = true
			break
		}
	}
	if !known {
		return "unconfirmed"
	}
	if code >= 6000 && code <= 6499 {
		return "financial"
	}
	if code < 6000 || code >= 6500 && code <= 6599 || code >= 7000 && code <= 8999 {
		return "nonfinancial"
	}
	return "unconfirmed"
}
func ClassifyHK(label string) string {
	var catalog struct {
		Financial    []string `json:"financial"`
		Nonfinancial []string `json:"nonfinancial"`
	}
	if json.Unmarshal(reference.HKCategories, &catalog) != nil {
		return "unconfirmed"
	}
	if contains(catalog.Financial, label) {
		return "financial"
	}
	if contains(catalog.Nonfinancial, label) {
		return "nonfinancial"
	}
	return "unconfirmed"
}

var inputTag = regexp.MustCompile(`(?is)<input\b[^>]*>`)
var htmlAttribute = regexp.MustCompile(`([a-zA-Z][a-zA-Z0-9_-]*)\s*=\s*(?:"([^"]*)"|'([^']*)')`)

func hiddenValues(body []byte, id string) []string {
	out := []string{}
	for _, tag := range inputTag.FindAllString(string(body), -1) {
		attrs := map[string]string{}
		for _, match := range htmlAttribute.FindAllStringSubmatch(tag, -1) {
			value := match[2]
			if value == "" {
				value = match[3]
			}
			attrs[strings.ToLower(match[1])] = html.UnescapeString(value)
		}
		if attrs["id"] == id {
			out = append(out, attrs["value"])
		}
	}
	return out
}
func yearEnd(s string) *string {
	s = strings.TrimSpace(s)
	s = strings.ReplaceAll(s, "月", "-")
	s = strings.TrimSuffix(s, "日")
	s = strings.ReplaceAll(s, "/", "-")
	if regexp.MustCompile(`^[0-9]{4}$`).MatchString(s) {
		s = s[:2] + "-" + s[2:]
	}
	parts := strings.Split(s, "-")
	if len(parts) != 2 {
		return nil
	}
	month, e := strconv.Atoi(parts[0])
	day, e2 := strconv.Atoi(parts[1])
	if e != nil || e2 != nil {
		return nil
	}
	t := time.Date(2000, time.Month(month), day, 0, 0, 0, 0, time.UTC)
	if int(t.Month()) != month || t.Day() != day {
		return nil
	}
	result := t.Format("01-02")
	return &result
}
func ptrEqual(a, b *string) bool { return a == nil && b == nil || a != nil && b != nil && *a == *b }

func ValidateAnalysis(raw []byte) (*AnalysisEnvelope, error) {
	if len(raw) > MaxEnvelopeBytes {
		return nil, errors.New("analysis source envelope exceeds 24MiB")
	}
	obj, err := snapshot.DecodeObject(raw)
	if err != nil {
		return nil, err
	}
	if !keys(obj, "schema_version history metadata metadata_hash analysis_input_hash raw_responses request_count", "cache") {
		return nil, errors.New("invalid analysis envelope keys")
	}
	var result AnalysisEnvelope
	if err = json.Unmarshal(raw, &result); err != nil {
		return nil, err
	}
	if result.Version != "history-analysis-envelope.1.0" || result.Metadata.Version != "history-metadata.1.0" ||
		!contains([]string{MetadataPolicy, CNMetadataPolicy, CNMetadataPolicyV3, CNMetadataPolicyV4}, result.Metadata.Policy) {
		return nil, errors.New("unsupported history analysis contract")
	}
	result.History, err = Validate(result.HistoryRaw)
	if err != nil {
		return nil, err
	}
	if result.Metadata.HistoryInputHash != result.History.InputHash || result.RequestCount < result.History.RequestCount+len(result.RawResponses) || result.RequestCount > 32 {
		return nil, errors.New("analysis history identity/request budget mismatch")
	}
	if _, err = time.Parse(time.RFC3339Nano, result.Metadata.ObservedAt); err != nil {
		return nil, errors.New("invalid metadata observation time")
	}
	metadata, ok := obj["metadata"].(map[string]any)
	if !ok || !keys(metadata, "schema_version policy_version history_input_hash observed_at company eligibility fiscal_profile", "") {
		return nil, errors.New("invalid metadata keys")
	}
	company, ok := metadata["company"].(map[string]any)
	c := result.History.Dataset.Company
	if !ok || !keys(company, "market code exchange source_company_id", "") || company["market"] != c.Market || company["code"] != c.Code || company["exchange"] != c.Exchange || company["source_company_id"] != c.SourceID {
		return nil, errors.New("metadata company identity mismatch")
	}
	elig, ok := metadata["eligibility"].(map[string]any)
	if !ok || !keys(elig, "state classification source_ref source_field", "") {
		return nil, errors.New("invalid eligibility keys")
	}
	fiscal, ok := metadata["fiscal_profile"].(map[string]any)
	if !ok || !keys(fiscal, "year_end source_ref source_field policy", "") {
		return nil, errors.New("invalid fiscal-profile keys")
	}
	hash, err := Hash(metadata)
	if err != nil || hash != result.MetadataHash {
		return nil, errors.New("metadata hash mismatch")
	}
	hash, err = Hash(map[string]any{"history_input_hash": result.History.InputHash, "metadata_hash": result.MetadataHash, "policy_version": result.Metadata.Policy})
	if err != nil || hash != result.InputHash {
		return nil, errors.New("analysis input hash mismatch")
	}
	if len(result.RawResponses)+len(result.History.RawResponses) > 32 {
		return nil, errors.New("analysis source count exceeds limit")
	}
	ids := map[string]bool{}
	total := 0
	for _, r := range result.History.RawResponses {
		ids[r.ID] = true
		total += r.Bytes
	}
	result.RawBodies = map[string][]byte{}
	for _, r := range result.RawResponses {
		if r.ID == "" || len(r.ID) > 128 || ids[r.ID] || r.Bytes < 0 || r.Bytes > MaxRawBytes || len(r.Base64) > base64.StdEncoding.EncodedLen(r.Bytes) {
			return nil, errors.New("invalid metadata raw source")
		}
		ids[r.ID] = true
		body, e := base64.StdEncoding.Strict().DecodeString(r.Base64)
		total += len(body)
		if e != nil || len(body) != r.Bytes || total > MaxRawBytes || snapshot.Digest(body) != r.SHA256 {
			return nil, errors.New("metadata raw hash/size mismatch")
		}
		result.RawBodies[r.SHA256] = body
	}
	if err = result.verifyMetadata(); err != nil {
		return nil, err
	}
	result.Object = obj
	return &result, nil
}

func (e *AnalysisEnvelope) verifyMetadata() error {
	c := e.History.Dataset.Company
	m := e.Metadata
	expectedPolicy, err := metadataPolicy(c)
	if err != nil {
		return err
	}
	if m.Policy != expectedPolicy {
		return errors.New("metadata policy does not match frozen history")
	}
	if m.Eligibility.SourceRef == nil || m.Eligibility.SourceField == nil || m.Fiscal.SourceRef == nil || m.Fiscal.SourceField == nil || *m.Eligibility.SourceRef != *m.Fiscal.SourceRef {
		return errors.New("unbound metadata source")
	}
	classification := ""
	var expectedClassification any
	if m.Eligibility.Classification != nil {
		classification = *m.Eligibility.Classification
		expectedClassification = classification
	}
	state := "unconfirmed"
	var end *string
	if c.Market == "CN" {
		if len(e.RawResponses) != 0 {
			return errors.New("unexpected CN metadata acquisition")
		}
		var body []byte
		for _, r := range e.History.RawResponses {
			if r.Kind == "company_type" && r.SHA256 == *m.Eligibility.SourceRef {
				if body != nil {
					return errors.New("ambiguous CN type source")
				}
				body = e.History.RawBodies[r.SHA256]
			}
		}
		types, codes, markets := hiddenValues(body, "hidctype"), hiddenValues(body, "secuCode123"), hiddenValues(body, "sCode123")
		if len(types) != 1 || len(codes) != 1 || len(markets) != 1 || types[0] != c.SectorTemplate || codes[0] != c.Code+"."+c.Exchange || markets[0] != c.Exchange+c.Code || classification != types[0] || *m.Eligibility.SourceField != "companyType" || *m.Fiscal.SourceField != "companyType" || m.Fiscal.Policy != "verified_cn_calendar_report_contract" {
			return errors.New("CN template metadata does not match original HTML")
		}
		if types[0] == "4" {
			state = "nonfinancial"
		} else if contains([]string{"1", "2", "3"}, types[0]) {
			state = "financial"
		}
		if m.Policy != MetadataPolicy {
			var err error
			state, err = cnEligibility(e.History)
			if err != nil {
				return err
			}
		}
		value := "12-31"
		end = &value
	} else {
		if len(e.RawResponses) != 1 || e.RawResponses[0].SHA256 != *m.Eligibility.SourceRef || m.Fiscal.Policy != "current_profile_not_historical_proof" {
			return errors.New("metadata profile source mismatch")
		}
		r := e.RawResponses[0]
		obj, err := profileObject(r, e.RawBodies[r.SHA256])
		if err != nil {
			return err
		}
		if c.Market == "HK" {
			if r.Kind != "hk_profile" || *m.Eligibility.SourceField != "BELONG_INDUSTRY" || *m.Fiscal.SourceField != "YEAR_SETTLE_DAY" {
				return errors.New("invalid HK profile kind/field")
			}
			result, ok := obj["result"].(map[string]any)
			if !ok {
				return errors.New("invalid HK profile")
			}
			rows, ok := result["data"].([]any)
			if !ok || len(rows) != 1 {
				return errors.New("ambiguous HK profile")
			}
			row, ok := rows[0].(map[string]any)
			if !ok || row["SECUCODE"] != c.Code+".HK" || row["SECURITY_CODE"] != c.Code || row["BELONG_INDUSTRY"] != expectedClassification {
				return errors.New("HK profile security/classification mismatch")
			}
			state = ClassifyHK(classification)
			value, _ := row["YEAR_SETTLE_DAY"].(string)
			end = yearEnd(value)
		} else {
			if r.Kind != "sec_profile" || *m.Eligibility.SourceField != "sic" || *m.Fiscal.SourceField != "fiscalYearEnd" {
				return errors.New("invalid SEC profile kind/field")
			}
			cik := ""
			switch v := obj["cik"].(type) {
			case string:
				cik = v
			case json.Number:
				cik = string(v)
			}
			tickerMatch := false
			if tickers, ok := obj["tickers"].([]any); ok {
				for _, ticker := range tickers {
					if ticker == c.Code {
						tickerMatch = true
					}
				}
			}
			if strings.TrimLeft(cik, "0") != strings.TrimLeft(c.SourceID, "0") || !tickerMatch || obj["sic"] != expectedClassification {
				return errors.New("SEC profile CIK/ticker/classification mismatch")
			}
			state = ClassifyUS(classification)
			value, _ := obj["fiscalYearEnd"].(string)
			end = yearEnd(value)
		}
	}
	if m.Eligibility.State != state || !ptrEqual(m.Fiscal.YearEnd, end) {
		return errors.New("metadata classification/fiscal conclusion differs from source")
	}
	return nil
}
