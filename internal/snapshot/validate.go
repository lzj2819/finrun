package snapshot

import (
	"errors"
	"fmt"
	"regexp"
	"strings"
	"time"
)

var decimalPattern = regexp.MustCompile(`^-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?$`)
var codePattern = regexp.MustCompile(`^[0-9]{6}$`)
var identifierPattern = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$`)
var Fields = []string{"revenue", "parent_net_profit", "net_profit", "operating_cash_flow", "total_assets", "total_liabilities"}

func exact(m map[string]any, keys ...string) error {
	if len(m) != len(keys) {
		return errors.New("snapshot object fields differ from schema")
	}
	for _, k := range keys {
		if _, ok := m[k]; !ok {
			return fmt.Errorf("missing field %s", k)
		}
	}
	return nil
}
func object(v any) (map[string]any, error) {
	m, ok := v.(map[string]any)
	if !ok {
		return nil, errors.New("expected object")
	}
	return m, nil
}
func text(v any, max int) bool { s, ok := v.(string); return ok && len(s) > 0 && len([]rune(s)) <= max }
func one(v any, choices ...string) bool {
	for _, c := range choices {
		if v == c {
			return true
		}
	}
	return false
}

// Validate enforces both the shared 0.1 structure and online period invariants
// before Go freezes it. It does not infer upstream accounting scope.
func Validate(s map[string]any, online bool) error {
	if err := exact(s, "snapshot_id", "source_mode", "company", "current", "previous"); err != nil {
		return err
	}
	id, _ := s["snapshot_id"].(string)
	if !identifierPattern.MatchString(id) {
		return errors.New("invalid snapshot_id")
	}
	if !one(s["source_mode"], "online", "sample") || online && s["source_mode"] != "online" {
		return errors.New("snapshot source mode mismatch")
	}
	c, err := object(s["company"])
	if err != nil {
		return err
	}
	if err = exact(c, "code", "exchange", "name"); err != nil {
		return err
	}
	code, _ := c["code"].(string)
	if !codePattern.MatchString(code) || !one(c["exchange"], "SH", "SZ") || !text(c["name"], 128) {
		return errors.New("invalid snapshot company")
	}
	ends := []time.Time{}
	types := []string{}
	for _, name := range []string{"current", "previous"} {
		b, err := object(s[name])
		if err != nil {
			return err
		}
		if err = exact(b, "period", "currency", "amount_unit", "consolidation", "flow_basis", "fields"); err != nil {
			return err
		}
		if !one(b["currency"], "CNY", "unknown") || !one(b["amount_unit"], "yuan", "unknown") || !one(b["consolidation"], "consolidated", "parent_only", "unknown") || !one(b["flow_basis"], "year_to_date", "single_quarter", "unknown") {
			return errors.New("invalid bundle accounting metadata")
		}
		p, err := object(b["period"])
		if err != nil {
			return err
		}
		if err = exact(p, "start", "end", "type"); err != nil {
			return err
		}
		startText, _ := p["start"].(string)
		endText, _ := p["end"].(string)
		typ, _ := p["type"].(string)
		start, err := time.Parse("2006-01-02", startText)
		if err != nil {
			return errors.New("invalid period start")
		}
		end, err := time.Parse("2006-01-02", endText)
		if err != nil {
			return errors.New("invalid period end")
		}
		suffix := map[string]string{"Q1": "03-31", "H1": "06-30", "Q3": "09-30", "FY": "12-31"}[typ]
		if suffix == "" || start.Format("2006-01-02") != fmt.Sprintf("%04d-01-01", end.Year()) || end.Format("01-02") != suffix {
			return errors.New("period is not corresponding year-to-date range")
		}
		ends = append(ends, end)
		types = append(types, typ)
		f, err := object(b["fields"])
		if err != nil {
			return err
		}
		if err = exact(f, Fields...); err != nil {
			return err
		}
		for _, key := range Fields {
			value, err := object(f[key])
			if err != nil {
				return err
			}
			if err = exact(value, "value_decimal", "missing_reason", "source_ref"); err != nil {
				return err
			}
			if value["value_decimal"] == nil {
				if !text(value["missing_reason"], 512) || value["source_ref"] != nil && !text(value["source_ref"], 512) {
					return errors.New("invalid missing field")
				}
			} else {
				n, ok := value["value_decimal"].(string)
				if !ok || len(n) > 100 || !decimalPattern.MatchString(n) || value["missing_reason"] != nil || !text(value["source_ref"], 512) {
					return errors.New("invalid decimal field")
				}
				if online&&(n=="-0"||strings.Contains(n,".")&&strings.HasSuffix(n,"0")){return errors.New("online amount must use normalized decimal representation")}
			}
		}
		if online && name == "current" {
			if b["currency"] != "CNY" || b["amount_unit"] != "yuan" || b["consolidation"] != "consolidated" || b["flow_basis"] != "year_to_date" {
				return errors.New("unverified current accounting scope")
			}
			for _, core := range []string{"revenue", "parent_net_profit"} {
				v, _ := object(f[core])
				if v["value_decimal"] == nil {
					return errors.New("LATEST_DATA_PENDING")
				}
			}
		}
	}
	if types[0] != types[1] || ends[0].Year() != ends[1].Year()+1 || ends[0].Format("01-02") != ends[1].Format("01-02") {
		return errors.New("comparison is not prior-year corresponding period")
	}
	return nil
}
