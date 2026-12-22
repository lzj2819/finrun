package history

import (
	"encoding/base64"
	"encoding/json"
	"errors"
	"fmt"
	"regexp"
	"strings"
	"time"

	"finrun/internal/snapshot"
)

const MaxRawBytes = 12 << 20
const MaxEnvelopeBytes = 24 << 20
const MaxOperationBytes = 32 << 20
const LegacyMappingVersion = "sdk-native-seventeen.1"
const HKMappingVersion = "hk-total-revenue.2"

// Execution pins describe the supported mapping set. Each frozen dataset
// independently retains its exact financial mapping version.
const MappingSetVersion = "history-mapping-set.2"

var digestRE = regexp.MustCompile(`^[a-f0-9]{64}$`)
var decimalRE = regexp.MustCompile(`^-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?$`)
var currencyRE = regexp.MustCompile(`^[A-Z]{3}$`)
var cnRE = regexp.MustCompile(`^(?:(SH|SZ))?([0-9]{6})(?:\.(SH|SZ))?$`)
var hkRE = regexp.MustCompile(`^[0-9]{1,5}$`)
var usRE = regexp.MustCompile(`^[A-Z][A-Z0-9.-]{0,14}$`)

// FieldTables is independent of the six-field snapshot contract.
var FieldTables = map[string]string{
	"revenue": "income_statement", "parent_net_profit": "income_statement", "net_profit": "income_statement",
	"operating_cash_flow": "cash_flow", "total_assets": "balance_sheet", "total_liabilities": "balance_sheet",
	"operating_cost": "income_statement", "monetary_funds": "balance_sheet", "short_term_borrowings": "balance_sheet",
	"long_term_borrowings": "balance_sheet", "noncurrent_liabilities_due_one_year": "balance_sheet",
	"current_assets": "balance_sheet", "current_liabilities": "balance_sheet", "accounts_receivable": "balance_sheet",
	"inventory": "balance_sheet", "capital_expenditure": "cash_flow", "total_equity": "balance_sheet",
}

type Security struct {
	Market         string `json:"market"`
	Code           string `json:"code"`
	Exchange       string `json:"exchange"`
	Name           string `json:"name"`
	SourceID       string `json:"source_company_id"`
	SectorTemplate string `json:"sector_template"`
	Industry       string `json:"industry"`
	IndustryPolicy string `json:"industry_policy"`
}

// MarshalJSON preserves the original public and frozen receipt projection.
// IndustryPolicy and Industry are decoded from the immutable dataset for
// verification, but were never part of history-freeze.1.0 company receipts.
func (s Security) MarshalJSON() ([]byte, error) {
	return json.Marshal(struct {
		Market         string `json:"market"`
		Code           string `json:"code"`
		Exchange       string `json:"exchange"`
		Name           string `json:"name"`
		SourceID       string `json:"source_company_id"`
		SectorTemplate string `json:"sector_template"`
	}{s.Market, s.Code, s.Exchange, s.Name, s.SourceID, s.SectorTemplate})
}

type Fact struct {
	Value       *string `json:"value_decimal"`
	Missing     *string `json:"missing_reason"`
	SourceRef   *string `json:"source_ref"`
	SourceField *string `json:"source_field"`
	SourceLabel *string `json:"source_label"`
	Currency    *string `json:"currency"`
	AmountUnit  string  `json:"amount_unit"`
	Basis       string  `json:"period_basis"`
	Start       *string `json:"period_start"`
	End         string  `json:"period_end"`
}
type Period struct {
	End        string          `json:"period_end"`
	ReportType string          `json:"report_type"`
	Fields     map[string]Fact `json:"fields"`
}
type Dataset struct {
	Version        string   `json:"schema_version"`
	MappingVersion string   `json:"mapping_version"`
	SourceMode     string   `json:"source_mode"`
	Company        Security `json:"company"`
	ObservedAt     string   `json:"observed_at"`
	DisplayPeriods []string `json:"display_periods"`
	Periods        []Period `json:"periods"`
}
type RawResponse struct {
	ID            string `json:"id"`
	Kind          string `json:"kind"`
	SHA256        string `json:"sha256"`
	Bytes         int    `json:"bytes"`
	Base64        string `json:"body_base64"`
	Encoding      string `json:"body_encoding,omitempty"`
	DecodedSHA256 string `json:"decoded_sha256,omitempty"`
}
type Envelope struct {
	Version       string            `json:"schema_version"`
	Dataset       Dataset           `json:"dataset"`
	InputHash     string            `json:"input_hash"`
	EffectiveHash string            `json:"effective_hash"`
	SignalHash    string            `json:"signal_hash,omitempty"`
	RawResponses  []RawResponse     `json:"raw_responses"`
	Quality       string            `json:"quality"`
	RequestCount  int               `json:"request_count"`
	Object        map[string]any    `json:"-"`
	RawBodies     map[string][]byte `json:"-"`
}

func (e *Envelope) Matches(market, code string) bool {
	code, err := Normalize(market, code)
	if err != nil || e.Dataset.Company.Market != market {
		return false
	}
	if market == "CN" {
		parts := strings.Split(code, ".")
		return e.Dataset.Company.Code == parts[0] && (len(parts) == 1 || e.Dataset.Company.Exchange == parts[1])
	}
	return e.Dataset.Company.Code == code
}

func Normalize(market, code string) (string, error) {
	code = strings.ToUpper(strings.TrimSpace(code))
	switch market {
	case "CN":
		m := cnRE.FindStringSubmatch(code)
		if m != nil && !(m[1] != "" && m[3] != "" && m[1] != m[3]) {
			hint := m[1]
			if hint == "" {
				hint = m[3]
			}
			if hint != "" {
				return m[2] + "." + hint, nil
			}
			return m[2], nil
		}
	case "HK":
		code = strings.TrimSuffix(code, ".HK")
		if hkRE.MatchString(code) {
			return strings.Repeat("0", 5-len(code)) + code, nil
		}
	case "US":
		code = strings.TrimSuffix(code, ".US")
		if usRE.MatchString(code) {
			return code, nil
		}
	}
	return "", errors.New("invalid history market/security code")
}

func ValidDate(s string) bool {
	t, e := time.Parse("2006-01-02", s)
	return e == nil && t.Format("2006-01-02") == s
}
func validDecimal(s string) bool {
	if len(s) > 100 || !decimalRE.MatchString(s) || s == "-0" {
		return false
	}
	if strings.Contains(s, ".") && strings.HasSuffix(s, "0") {
		return false
	}
	abs := strings.TrimPrefix(s, "-")
	whole, frac, _ := strings.Cut(abs, ".")
	if whole != "0" {
		return len(whole) <= 81
	}
	for i, r := range frac {
		if r != '0' {
			return i < 80
		}
	}
	return true
}
func keys(m map[string]any, required, optional string) bool {
	allowed := map[string]bool{}
	for _, k := range strings.Fields(required) {
		allowed[k] = true
		if _, ok := m[k]; !ok {
			return false
		}
	}
	for _, k := range strings.Fields(optional) {
		allowed[k] = true
	}
	for k := range m {
		if !allowed[k] {
			return false
		}
	}
	return true
}

// Validate verifies the immutable financial view, its hashes and every nonnull
// field's binding to a matching original source fact. It never publishes files.
func Validate(raw []byte) (*Envelope, error) {
	if len(raw) > MaxEnvelopeBytes {
		return nil, errors.New("history envelope exceeds 24MiB")
	}
	obj, err := snapshot.DecodeObject(raw)
	if err != nil {
		return nil, err
	}
	if !keys(obj, "schema_version dataset input_hash effective_hash raw_responses normalization_context request_count quality", "cache signal_hash") {
		return nil, errors.New("invalid history envelope fields")
	}
	var env Envelope
	if err = json.Unmarshal(raw, &env); err != nil {
		return nil, err
	}
	mappingOK := env.Dataset.MappingVersion == LegacyMappingVersion || env.Dataset.Company.Market == "HK" && env.Dataset.MappingVersion == HKMappingVersion
	if env.Version != "history-envelope.1.0" || env.Dataset.Version != "financial-history.1.0" || !mappingOK || env.Dataset.SourceMode != "online" {
		return nil, errors.New("unsupported history contract")
	}
	dataset, ok := obj["dataset"].(map[string]any)
	if !ok || !keys(dataset, "schema_version mapping_version source_mode company observed_at version_policy acquisition display_periods periods", "period_selection") {
		return nil, errors.New("invalid history dataset")
	}
	if dataset["version_policy"] != "observed_source_view" {
		return nil, errors.New("invalid historical observation policy")
	}
	if _, ok := dataset["acquisition"].(map[string]any); !ok {
		return nil, errors.New("invalid acquisition provenance")
	}
	if _, ok := obj["normalization_context"].(map[string]any); !ok {
		return nil, errors.New("missing normalization context")
	}
	if _, err = time.Parse(time.RFC3339Nano, env.Dataset.ObservedAt); err != nil {
		return nil, errors.New("invalid observation time")
	}
	company := env.Dataset.Company
	normalized, err := Normalize(company.Market, company.Code)
	if err != nil || normalized != company.Code || len(company.Name) == 0 || len([]rune(company.Name)) > 256 || company.SourceID == "" || company.SectorTemplate == "" {
		return nil, errors.New("invalid history company identity")
	}
	if (company.Market == "CN" && company.Exchange != "SH" && company.Exchange != "SZ") || (company.Market == "HK" && company.Exchange != "HK") || len(company.Exchange) == 0 || len(company.Exchange) > 128 {
		return nil, errors.New("invalid history exchange")
	}
	if env.RequestCount < len(env.RawResponses) || env.RequestCount > 32 || len(env.RawResponses) < 1 || len(env.RawResponses) > 32 {
		return nil, errors.New("invalid history request/raw count")
	}
	actual, err := Hash(dataset)
	if err != nil || !digestRE.MatchString(env.InputHash) || actual != env.InputHash {
		return nil, errors.New("history input hash mismatch")
	}
	copyBytes, _ := Canonical(dataset)
	effective, _ := snapshot.DecodeObject(copyBytes)
	delete(effective, "observed_at")
	rows, ok := effective["periods"].([]any)
	if !ok {
		return nil, errors.New("invalid history periods")
	}
	for _, row := range rows {
		p, ok := row.(map[string]any)
		if !ok {
			return nil, errors.New("invalid history period")
		}
		fields, ok := p["fields"].(map[string]any)
		if !ok {
			return nil, errors.New("invalid history fields")
		}
		for _, v := range fields {
			f, ok := v.(map[string]any)
			if !ok {
				return nil, errors.New("invalid fact")
			}
			delete(f, "source_ref")
		}
	}
	actual, err = Hash(effective)
	if err != nil || !digestRE.MatchString(env.EffectiveHash) || actual != env.EffectiveHash {
		return nil, errors.New("history effective hash mismatch")
	}
	if signal, ok := obj["signal_hash"].(string); ok {
		actual, err = SignalHash(dataset)
		if err != nil || !digestRE.MatchString(signal) || actual != signal {
			return nil, errors.New("history signal hash mismatch")
		}
	}
	env.RawBodies = map[string][]byte{}
	records := map[string]RawResponse{}
	ids := map[string]bool{}
	total := 0
	for _, r := range env.RawResponses {
		if r.Encoding != "" || r.DecodedSHA256 != "" || r.ID == "" || len(r.ID) > 128 || ids[r.ID] || !digestRE.MatchString(r.SHA256) || r.Bytes < 0 || r.Bytes > MaxRawBytes {
			return nil, errors.New("invalid source identity/size")
		}
		ids[r.ID] = true
		if len(r.Base64) > base64.StdEncoding.EncodedLen(r.Bytes) {
			return nil, errors.New("oversize source encoding")
		}
		body, e := base64.StdEncoding.Strict().DecodeString(r.Base64)
		total += len(body)
		if e != nil || len(body) != r.Bytes || total > MaxRawBytes || snapshot.Digest(body) != r.SHA256 {
			return nil, errors.New("history raw hash/size mismatch")
		}
		env.RawBodies[r.SHA256] = body
		records[r.SHA256] = r
	}
	count := len(env.Dataset.Periods)
	display := min(count, 12)
	if count < 1 || count > 20 || len(env.Dataset.DisplayPeriods) != display {
		return nil, errors.New("invalid fetched/display period count")
	}
	partial := false
	sourceObjects := map[string]map[string]any{}
	var hkReports map[string]map[string]any
	if company.Market == "HK" {
		hkReports = hkReportList(&env)
	}
	for i, p := range env.Dataset.Periods {
		if !ValidDate(p.End) || (i > 0 && env.Dataset.Periods[i-1].End <= p.End) || p.ReportType == "" || len(p.Fields) != len(FieldTables) {
			return nil, errors.New("invalid period order/identity/fields")
		}
		if i < display && env.Dataset.DisplayPeriods[i] != p.End {
			return nil, errors.New("invalid display periods")
		}
		rowObj := rows[i].(map[string]any)
		fieldObjects := rowObj["fields"].(map[string]any)
		originalPeriod := dataset["periods"].([]any)[i].(map[string]any)
		originalFields := originalPeriod["fields"].(map[string]any)
		for name, table := range FieldTables {
			original, ok := originalFields[name].(map[string]any)
			if !ok || !keys(original, "value_decimal missing_reason source_ref source_field source_label currency amount_unit period_basis period_start period_end", "") {
				return nil, errors.New("invalid original fact keys")
			}
			f, exists := p.Fields[name]
			fieldObj, ok := fieldObjects[name].(map[string]any)
			// effective projection removed source_ref; validate original field's full key set separately.
			if !exists || !ok || !keys(fieldObj, "value_decimal missing_reason source_field source_label currency amount_unit period_basis period_start period_end", "") {
				return nil, errors.New("invalid history fact keys")
			}
			basis := "duration"
			if table == "balance_sheet" {
				basis = "instant"
			}
			if f.End != p.End || f.AmountUnit != "native_currency_unit" || f.Basis != basis || (f.Start != nil && (!ValidDate(*f.Start) || *f.Start > f.End || basis == "instant")) {
				return nil, errors.New("invalid fact scope/period")
			}
			if f.Value == nil {
				if f.Missing == nil || *f.Missing == "" {
					return nil, errors.New("missing amount has no reason")
				}
				if i < display {
					partial = true
				}
				continue
			}
			if !validDecimal(*f.Value) || f.Missing != nil || f.Currency == nil || !currencyRE.MatchString(*f.Currency) || f.SourceRef == nil || f.SourceField == nil || *f.SourceField == "" || f.SourceLabel == nil || *f.SourceLabel == "" || (basis == "duration" && f.Start == nil) {
				return nil, errors.New("invalid Decimal or unbound fact")
			}
			record, exists := records[*f.SourceRef]
			if !exists {
				return nil, errors.New("fact references unknown raw source")
			}
			source, loaded := sourceObjects[*f.SourceRef]
			if !loaded {
				source, err = snapshot.DecodeObject(env.RawBodies[*f.SourceRef])
				if err != nil {
					return nil, errors.New("fact source is not a valid JSON object")
				}
				sourceObjects[*f.SourceRef] = source
			}
			if !sourceMatches(company, name, table, f, record, source, env.Dataset.MappingVersion, hkReports[p.End], p.ReportType, textValue(originalPeriod["accounting_standard"])) {
				return nil, fmt.Errorf("history fact is not bound to source: %s/%s", p.End, name)
			}
		}
	}
	quality := "complete"
	if partial {
		quality = "partial"
	}
	if env.Quality != quality {
		return nil, errors.New("history quality mismatch")
	}
	env.Object = obj
	return &env, nil
}
