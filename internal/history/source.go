package history

import (
	"encoding/json"
	"regexp"
	"strconv"
	"strings"
)

var cnFields = map[string]string{
	"revenue": "OPERATE_INCOME", "parent_net_profit": "PARENT_NETPROFIT", "net_profit": "NETPROFIT", "operating_cash_flow": "NETCASH_OPERATE",
	"total_assets": "TOTAL_ASSETS", "total_liabilities": "TOTAL_LIABILITIES", "operating_cost": "OPERATE_COST", "monetary_funds": "MONETARYFUNDS",
	"short_term_borrowings": "SHORT_LOAN", "long_term_borrowings": "LONG_LOAN", "noncurrent_liabilities_due_one_year": "NONCURRENT_LIAB_1YEAR",
	"current_assets": "TOTAL_CURRENT_ASSETS", "current_liabilities": "TOTAL_CURRENT_LIAB", "accounts_receivable": "ACCOUNTS_RECE", "inventory": "INVENTORY",
	"capital_expenditure": "CONSTRUCT_LONG_ASSET", "total_equity": "TOTAL_EQUITY",
}
var usTags = map[string][]string{
	"revenue": {"RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet"}, "parent_net_profit": {"NetIncomeLoss"}, "net_profit": {"ProfitLoss"},
	"operating_cash_flow": {"NetCashProvidedByUsedInOperatingActivities"}, "total_assets": {"Assets"}, "total_liabilities": {"Liabilities"},
	"operating_cost": {"CostOfRevenue", "CostOfGoodsAndServicesSold"}, "short_term_borrowings": {"ShortTermBorrowings"}, "current_assets": {"AssetsCurrent"},
	"current_liabilities": {"LiabilitiesCurrent"}, "accounts_receivable": {"AccountsReceivableNetCurrent"}, "inventory": {"InventoryNet"},
	"total_equity": {"StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"},
}
var hkLabels = map[string][]string{
	"revenue": {"营业额", "营业收入", "经营收入总额"}, "parent_net_profit": {"股东应占溢利", "本公司拥有人应占溢利"}, "net_profit": {"除税后溢利"}, "operating_cash_flow": {"经营业务现金净额"},
	"total_assets": {"总资产"}, "total_liabilities": {"总负债"}, "operating_cost": {"营业成本", "销售成本", "收入成本"}, "monetary_funds": {"货币资金"},
	"short_term_borrowings": {"短期贷款"}, "long_term_borrowings": {"长期贷款"}, "noncurrent_liabilities_due_one_year": {"一年内到期的非流动负债"},
	"current_assets": {"流动资产合计"}, "current_liabilities": {"流动负债合计"}, "accounts_receivable": {"应收帐款", "应收账款"}, "inventory": {"存货"},
	"capital_expenditure": {"购建固定资产、无形资产和其他长期资产支付的现金"}, "total_equity": {"总权益", "股东权益合计"},
}
var sourceNumber = regexp.MustCompile(`^([+-]?)([0-9]+)(?:\.([0-9]*))?(?:[eE]([+-]?[0-9]+))?$`)

// decimalSource normalizes an exact JSON literal without ever using float64.
func decimalSource(v any) (string, bool) {
	var text string
	switch x := v.(type) {
	case string:
		text = strings.TrimSpace(x)
	case json.Number:
		text = string(x)
	default:
		return "", false
	}
	m := sourceNumber.FindStringSubmatch(text)
	if m == nil {
		return "", false
	}
	exponent := 0
	if m[4] != "" {
		var err error
		exponent, err = strconv.Atoi(m[4])
		if err != nil || exponent < -200 || exponent > 200 {
			return "", false
		}
	}
	digits := m[2] + m[3]
	point := len(m[2]) + exponent
	if point < 0 {
		digits = strings.Repeat("0", -point) + digits
		point = 0
	}
	if point > len(digits) {
		digits += strings.Repeat("0", point-len(digits))
	}
	whole, frac := strings.TrimLeft(digits[:point], "0"), strings.TrimRight(digits[point:], "0")
	if whole == "" {
		whole = "0"
	}
	text = whole
	if frac != "" {
		text += "." + frac
	}
	if m[1] == "-" && text != "0" {
		text = "-" + text
	}
	return text, validDecimal(text)
}
func amountMatches(v any, expected string) bool {
	x, ok := decimalSource(v)
	return ok && x == expected
}
func datePrefix(v any) string {
	s, _ := v.(string)
	if len(s) >= 10 {
		return s[:10]
	}
	return ""
}
func contains(list []string, s string) bool {
	for _, v := range list {
		if v == s {
			return true
		}
	}
	return false
}

// walkSource propagates only the report end through HK cashflow VALUE_LIST.
// A matching field must still carry its own verified security identity.
func walkSource(v any, parentEnd string, match func(map[string]any, string) bool) bool {
	switch x := v.(type) {
	case map[string]any:
		end := datePrefix(x["REPORT_DATE"])
		if end == "" {
			end = parentEnd
		}
		if match(x, end) {
			return true
		}
		for _, child := range x {
			if walkSource(child, end, match) {
				return true
			}
		}
	case []any:
		for _, child := range x {
			if walkSource(child, parentEnd, match) {
				return true
			}
		}
	}
	return false
}

func sourceMatches(c Security, name, table string, f Fact, record RawResponse, obj map[string]any, mapping string, meta map[string]any, label, standard string) bool {
	if c.Market == "CN" {
		if record.Kind != table || *f.SourceField != cnFields[name] || *f.SourceLabel != cnFields[name] || *f.Currency != "CNY" {
			return false
		}
		if f.Basis == "duration" && *f.Start != f.End[:4]+"-01-01" {
			return false
		}
		return walkSource(obj, "", func(row map[string]any, end string) bool {
			return end == f.End && row["SECURITY_CODE"] == c.Code && row["SECUCODE"] == c.Code+"."+c.Exchange && row["CURRENCY"] == "CNY" && amountMatches(row[*f.SourceField], *f.Value)
		})
	}
	if c.Market == "HK" {
		totalRevenue := name == "revenue" && mapping == HKMappingVersion
		if record.Kind != table || (!totalRevenue && !contains(hkLabels[name], *f.SourceLabel)) {
			return false
		}
		if totalRevenue {
			if *f.SourceField != "004001999" || *f.SourceLabel != "营运收入" {
				return false
			}
			count := 0
			walkSource(obj, "", func(row map[string]any, end string) bool {
				if end == f.End && row["SECURITY_CODE"] == c.Code && row["SECUCODE"] == c.Code+".HK" && row["ITEM_NAME"] == "营运收入" && row["STD_ITEM_CODE"] == "004001999" {
					count++
				}
				return false
			})
			if count != 1 {
				return false
			}
		}
		return walkSource(obj, "", func(row map[string]any, end string) bool {
			currency := row["CURRENCY_CODE"]
			if currency == nil || currency == "" {
				currency = row["CURRENCY_ABBR"]
			}
			if end != f.End || row["SECURITY_CODE"] != c.Code || row["SECUCODE"] != c.Code+".HK" || currency != *f.Currency || row["ITEM_NAME"] != *f.SourceLabel || row["STD_ITEM_CODE"] != *f.SourceField || !amountMatches(row["AMOUNT"], *f.Value) {
				return false
			}
			return hkPeriodMatches(row, meta, f, label, standard) && (f.Basis == "instant" || datePrefix(row["START_DATE"]) == *f.Start)
		})
	}
	if c.Market != "US" || record.Kind != "companyfacts" || !strings.HasPrefix(*f.SourceField, "us-gaap:") {
		return false
	}
	tag := strings.TrimPrefix(*f.SourceField, "us-gaap:")
	if !contains(usTags[name], tag) {
		return false
	}
	var cik string
	switch x := obj["cik"].(type) {
	case string:
		cik = x
	case json.Number:
		cik = string(x)
	}
	if strings.TrimLeft(cik, "0") != strings.TrimLeft(c.SourceID, "0") {
		return false
	}
	facts, ok := obj["facts"].(map[string]any)
	if !ok {
		return false
	}
	gaap, ok := facts["us-gaap"].(map[string]any)
	if !ok {
		return false
	}
	concept, ok := gaap[tag].(map[string]any)
	if !ok {
		return false
	}
	units, ok := concept["units"].(map[string]any)
	if !ok {
		return false
	}
	rows, ok := units[*f.Currency].([]any)
	if !ok {
		return false
	}
	for _, value := range rows {
		row, ok := value.(map[string]any)
		if !ok {
			continue
		}
		form, _ := row["form"].(string)
		if row["end"] != f.End || !contains([]string{"10-K", "10-Q", "20-F", "40-F", "10-K/A", "10-Q/A", "20-F/A", "40-F/A"}, form) || !amountMatches(row["val"], *f.Value) {
			continue
		}
		if f.Basis == "instant" {
			if row["start"] == nil || row["start"] == "" {
				return true
			}
		} else if row["start"] == *f.Start {
			return true
		}
	}
	return false
}
