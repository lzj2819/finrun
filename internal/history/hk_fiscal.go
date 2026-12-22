package history

import "time"

type hkStage struct {
	name   string
	months int
	labels []string
}

var hkStages = map[string]hkStage{
	"001": {"FY", 12, []string{"年报", "年度报告"}},
	"002": {"H1", 6, []string{"中报", "中期报告"}},
	"003": {"Q1", 3, []string{"一季报", "第一季度报告"}},
	"004": {"Q3", 9, []string{"三季报", "第三季度报告"}},
}

// Use the source report list, never the caller's normalization context, to
// corroborate a non-calendar period. Duplicate dates cannot prove a period.
func hkReportList(e *Envelope) map[string]map[string]any {
	var result map[string]map[string]any
	for _, r := range e.RawResponses {
		if r.Kind != "report_dates" {
			continue
		}
		if result != nil {
			return nil
		}
		result = map[string]map[string]any{}
		obj := decodeSource(e.RawBodies[r.SHA256])
		rows := list(dict(obj["result"])["data"])
		if len(rows) != 1 {
			return nil
		}
		for _, item := range list(dict(rows[0])["REPORT_LIST"]) {
			m := dict(item)
			end := dateText(m["REPORT_DATE"])
			if _, exists := result[end]; exists {
				m = nil
			}
			result[end] = m
		}
	}
	return result
}

func hkFiscalPeriod(row map[string]any, end, label string) (hkStage, time.Time, bool) {
	fy := dateText(row["ORIG_FISCAL_YEAR"])
	stage := hkStages[textValue(row["DATE_TYPE_CODE"])]
	if fy == "" || stringPtr(yearEnd(textValue(row["FISCAL_YEAR"]))) != fy[5:] ||
		!contains(stage.labels, label) || textValue(row["REPORT_TYPE"]) != label {
		return hkStage{}, time.Time{}, false
	}
	// The day after the close must be the first day of the next month.
	start := day(fy).AddDate(0, 0, 1).AddDate(-1, 0, 0)
	actual := start.AddDate(0, stage.months, -1).Format("2006-01-02")
	return stage, start, start.Day() == 1 && actual == end
}

func hkPeriodMatches(row, meta map[string]any, f Fact, label, standard string) bool {
	if row["STD_REPORT_DATE"] == nil || row["STD_REPORT_DATE"] == "" {
		return true
	}
	std := dateText(row["STD_REPORT_DATE"])
	if std == f.End {
		return true
	}
	stage, start, ok := hkFiscalPeriod(row, f.End, label)
	if !ok || start.Month() == time.January || standard == "" || row["ACCOUNT_STANDARD"] != standard ||
		meta["ACCOUNT_STANDARD"] != standard || meta["SECURITY_CODE"] != row["SECURITY_CODE"] ||
		meta["SECUCODE"] != row["SECUCODE"] || meta["FISCAL_YEAR"] != row["FISCAL_YEAR"] ||
		meta["REPORT_TYPE"] != label || dateText(meta["START_DATE"]) != start.Format("2006-01-02") {
		return false
	}
	normalizedEnd := time.Date(start.Year(), time.January+time.Month(stage.months), 0, 0, 0, 0, 0, time.UTC)
	return std == normalizedEnd.Format("2006-01-02") && (f.Basis == "instant" || stringPtr(f.Start) == dateText(meta["START_DATE"]))
}
