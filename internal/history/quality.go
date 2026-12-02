package history

import (
	"encoding/json"
	"math/big"
	"strings"

	"finrun/internal/snapshot"
)

const QualityPolicy = "balance-sheet-equation.exact.1"

type QualityInput struct {
	Value       *string `json:"value_decimal"`
	SourceRef   *string `json:"source_ref"`
	SourceField *string `json:"source_field"`
}
type QualityCheck struct {
	PeriodEnd string                  `json:"period_end"`
	Rule      string                  `json:"rule"`
	State     string                  `json:"state"`
	Reason    string                  `json:"reason"`
	Delta     *string                 `json:"delta"`
	Currency  *string                 `json:"currency"`
	Inputs    map[string]QualityInput `json:"inputs"`
}
type QualityChecks struct {
	Version          string         `json:"schema_version"`
	HistoryInputHash string         `json:"history_input_hash"`
	Policy           string         `json:"policy_version"`
	Checks           []QualityCheck `json:"checks"`
}

// BalanceChecks applies the same conservative policy to a validated envelope.
// An exact difference is advisory, and cannot establish source precision.
func BalanceChecks(e *Envelope) QualityChecks {
	out := QualityChecks{Version: "history-quality-checks.1", HistoryInputHash: e.InputHash, Policy: QualityPolicy, Checks: []QualityCheck{}}
	fields := []string{"total_assets", "total_liabilities", "total_equity"}
	for _, p := range e.Dataset.Periods {
		check := QualityCheck{PeriodEnd: p.End, Rule: QualityPolicy, State: "not_evaluable", Inputs: map[string]QualityInput{}}
		missing := false
		for _, name := range fields {
			f := p.Fields[name]
			check.Inputs[name] = QualityInput{Value: f.Value, SourceRef: f.SourceRef, SourceField: f.SourceField}
			missing = missing || f.Value == nil
		}
		if missing {
			check.Reason = "missing_input"
			out.Checks = append(out.Checks, check)
			continue
		}
		assets, debt, equity := p.Fields[fields[0]], p.Fields[fields[1]], p.Fields[fields[2]]
		compatible := assets.Currency != nil && ptrEqual(assets.Currency, debt.Currency) && ptrEqual(assets.Currency, equity.Currency)
		for _, name := range fields {
			f := p.Fields[name]
			compatible = compatible && f.End == p.End && f.Basis == "instant" && f.AmountUnit == "native_currency_unit"
		}
		if !compatible {
			check.Reason = "incompatible_currency_or_period"
		} else {
			check.Currency = assets.Currency
			check.Reason = "common_consolidated_scope_unproven"
			if e.Dataset.Company.Market == "CN" && assets.SourceRef != nil && ptrEqual(assets.SourceRef, debt.SourceRef) && ptrEqual(assets.SourceRef, equity.SourceRef) && consolidatedCNRow(e, p.End, *assets.SourceRef) {
				delta := exactDifference(*assets.Value, *debt.Value, *equity.Value)
				check.Delta = &delta
				if strings.Trim(delta, "-0.") == "" {
					check.State, check.Reason = "pass", "exact_balance"
				} else {
					check.Reason = "difference_requires_precision_review"
				}
			}
		}
		out.Checks = append(out.Checks, check)
	}
	return out
}

func consolidatedCNRow(e *Envelope, end, ref string) bool {
	kind := ""
	for _, r := range e.RawResponses {
		if r.SHA256 == ref {
			kind = r.Kind
		}
	}
	if kind != "balance_sheet" {
		return false
	}
	obj, err := snapshot.DecodeObject(e.RawBodies[ref])
	if err != nil {
		return false
	}
	rows, ok := obj["data"].([]any)
	if !ok {
		return false
	}
	matched, scope := 0, ""
	for _, value := range rows {
		row, ok := value.(map[string]any)
		if !ok {
			continue
		}
		date, _ := row["REPORT_DATE"].(string)
		if row["SECURITY_CODE"] == e.Dataset.Company.Code && row["SECUCODE"] == e.Dataset.Company.Code+"."+e.Dataset.Company.Exchange && len(date) >= 10 && date[:10] == end {
			matched++
			scope, _ = row["CONSOLIDATION"].(string)
		}
	}
	return matched == 1 && (scope == "合并" || scope == "consolidated")
}

func exactDifference(values ...string) string {
	scale := 0
	for _, value := range values {
		if i := strings.IndexByte(value, '.'); i >= 0 && len(value)-i-1 > scale {
			scale = len(value) - i - 1
		}
	}
	result := new(big.Int)
	for i, value := range values {
		parts := strings.SplitN(value, ".", 2)
		fraction := ""
		if len(parts) == 2 {
			fraction = parts[1]
		}
		n, _ := new(big.Int).SetString(parts[0]+fraction+strings.Repeat("0", scale-len(fraction)), 10)
		if i == 0 {
			result.Set(n)
		} else {
			result.Sub(result, n)
		}
	}
	negative := result.Sign() < 0
	text := new(big.Int).Abs(result).String()
	if scale > 0 {
		if len(text) <= scale {
			text = strings.Repeat("0", scale+1-len(text)) + text
		}
		text = text[:len(text)-scale] + "." + text[len(text)-scale:]
	}
	if negative {
		text = "-" + text
	}
	return text
}

// MarshalQualityChecks produces canonical, content-addressable evidence bytes.
func MarshalQualityChecks(e *Envelope) ([]byte, error) {
	raw, err := json.Marshal(BalanceChecks(e))
	if err != nil {
		return nil, err
	}
	obj, err := snapshot.DecodeObject(raw)
	if err != nil {
		return nil, err
	}
	return Canonical(obj)
}
