package runtimeapp

import (
	"finrun/internal/history"
	"math/big"
	"strconv"
	"strings"
)

type briefTrend struct {
	Label  string
	Points []briefPoint
}
type briefPoint struct {
	Date, Value, Anchor string
}

// Three same-stage observations only. Never join a missing year or currency
// change. The tool owns all TTM and ratio calculations.
func (b *financialBrief) trends(plan history.AnalysisInput, rows []any) {
	if plan.Company.Market != "CN" || !history.ValidDate(b.Period) {
		return
	}
	year, _ := strconv.Atoi(b.Period[:4])
	byDate := map[string]map[string]any{}
	for _, item := range rows {
		row := briefObject(item)
		byDate[str(row, "period_end")] = briefObject(row["metrics"])
	}
	for _, spec := range [][2]string{{"revenue_ttm", "滚动收入"}, {"parent_net_profit_ttm", "滚动归母净利润"}, {"operating_cash_flow_ttm", "滚动经营现金流"}, {"gross_margin", "累计毛利率"}, {"net_margin", "累计净利率"}, {"debt_ratio", "期末资产负债率"}} {
		key, label := spec[0], spec[1]
		t := briefTrend{Label: label}
		var sources []briefSource
		var last *big.Rat
		falling := true
		for i := 2; i >= 0; i-- {
			end := strconv.Itoa(year-i) + b.Period[4:]
			v := briefObject(byDate[end][key])
			if str(v, "state") != "available" || str(v, "period_end") != end || str(v, "currency") != "CNY" || str(v, "metric_id") != key || str(v, "formula_id") != "history-metrics.1.0:"+key {
				break
			}
			raw := str(v, "value_decimal")
			n := briefNumber(raw)
			if n == nil {
				break
			}
			unit := str(v, "unit")
			value := ""
			if strings.HasSuffix(key, "_ttm") && unit == "native_currency_unit" {
				value = quickAmount(n, "CNY")
			} else if !strings.HasSuffix(key, "_ttm") && unit == "ratio" {
				if key != "debt_ratio" {
					intervals := briefArray(v["intervals"])
					if len(intervals) != 2 {
						break
					}
					valid := true
					for _, item := range intervals {
						span := briefObject(item)
						if str(span, "period_start") != end[:4]+"-01-01" || str(span, "period_end") != end || str(span, "basis") != "year_to_date" {
							valid = false
						}
					}
					if !valid {
						break
					}
				}
				value = new(big.Rat).Mul(n, big.NewRat(100, 1)).FloatString(2) + "%"
			} else {
				break
			}
			refs := []string{}
			for _, a := range briefArray(v["dependencies"]) {
				if id, ok := a.(string); ok && id != "" {
					refs = append(refs, id)
				}
			}
			if len(refs) == 0 {
				break
			}
			if last != nil && n.Cmp(last) >= 0 {
				falling = false
			}
			last = n
			id := "trend_" + key + "_" + end
			t.Points = append(t.Points, briefPoint{end, value, id})
			sources = append(sources, briefSource{id, label, end, value, raw, unit, "CNY", str(v, "formula_id") + " " + strings.Join(refs, ", ")})
		}
		if len(t.Points) == 3 {
			b.Trends = append(b.Trends, t)
			b.Sources = append(b.Sources, sources...)
			if key == "gross_margin" && falling {
				b.Questions = append(b.Questions, "近三年同期累计毛利率连续下降。下期对照营业成本、售价及产品结构披露，核实下降因素。")
			}
		}
	}
}
