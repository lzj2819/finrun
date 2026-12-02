package runtimeapp

import (
	"errors"
	"fmt"
	"regexp"
	"strings"
)

// Version 3 traverses precisely the immutable reader content used by Python and web.
func researchReader3Markdown(reading map[string]any) (string, error) {
	r, ok := reading["reader"].(map[string]any)
	if !ok {
		return "", errors.New("missing reader3")
	}
	lines := []string{}
	text := func(kind, value string) { lines = append(lines, kind+readerText(value), "") }
	rows := func(parent map[string]any, key string) ([]any, error) {
		v, ok := parent[key].([]any)
		if !ok {
			return nil, fmt.Errorf("invalid reader3 %s", key)
		}
		return v, nil
	}
	claim := func(value any) error {
		c, ok := value.(map[string]any)
		if !ok {
			return errors.New("invalid reader3 claim")
		}
		anchors, err := rows(c, "evidence_anchors")
		if err != nil {
			return err
		}
		line := readerText(str(c, "text"))
		if implication := str(c, "implication"); implication != "" {
			line += " 研究含义：" + readerText(implication)
		}
		if value, exists := c["limitations"]; exists {
			limitations, ok := value.([]any)
			if !ok {
				return errors.New("invalid claim limitations")
			}
			if len(limitations) > 0 {
				parts := []string{}
				for _, item := range limitations {
					parts = append(parts, readerText(item.(string)))
				}
				line += " 判断边界：" + strings.Join(parts, "；") + "。"
			}
		}
		if hypothesis := str(c, "hypothesis"); hypothesis != "" {
			line += " 假设（待核实）：" + readerText(hypothesis)
		}
		for i, a := range anchors {
			anchor, ok := a.(string)
			if !ok || !regexp.MustCompile(`^evidence-[1-9][0-9]*$`).MatchString(anchor) {
				return errors.New("invalid evidence anchor")
			}
			line += fmt.Sprintf(" [依据%d](#%s)", i+1, anchor)
		}
		lines = append(lines, line, "")
		return nil
	}
	text("# ", str(r, "title"))
	observed := str(r, "observed_at")
	if len(observed) > 10 {
		observed = observed[:10]
	}
	text("", "实际报告期："+str(r, "period")+"；来源保存于："+observed)
	if headline := str(r, "headline"); headline != "" {
		text("", headline)
	}
	text("## ", "关键发现")
	summary, err := rows(r, "summary")
	if err != nil {
		return "", err
	}
	for _, c := range summary {
		if err = claim(c); err != nil {
			return "", err
		}
	}
	if len(summary) == 0 {
		text("", "本次未形成可列为关键发现的获准结论；请查看研究范围与数据局限。")
	}
	if _, exists := r["metric_table"]; exists {
		metrics, e := rows(r, "metric_table")
		if e != nil {
			return "", e
		}
		lines = append(lines, reader5MetricLines(metrics)...)
	}
	charts := map[string]map[string]any{}
	chartRows, err := rows(reading, "charts")
	if err != nil {
		return "", err
	}
	for _, v := range chartRows {
		c, ok := v.(map[string]any)
		if !ok {
			return "", errors.New("invalid chart")
		}
		charts[str(c, "chart_id")] = c
	}
	sections, err := rows(r, "sections")
	if err != nil {
		return "", err
	}
	for _, v := range sections {
		s, ok := v.(map[string]any)
		if !ok {
			return "", errors.New("invalid section")
		}
		text("## ", str(s, "title"))
		claims, e := rows(s, "claims")
		if e != nil {
			return "", e
		}
		for _, c := range claims {
			if e = claim(c); e != nil {
				return "", e
			}
		}
		ids, e := rows(s, "chart_ids")
		if e != nil {
			return "", e
		}
		for _, id := range ids {
			key, ok := id.(string)
			c := charts[key]
			if !ok || c == nil {
				return "", errors.New("unbound chart")
			}
			if !regexp.MustCompile(`^charts/chart_[a-f0-9]{16}-mobile\.svg$`).MatchString(str(c, "mobile_asset_name")) {
				return "", errors.New("invalid chart asset")
			}
			lines = append(lines, "!["+readerText(str(c, "label"))+"]("+str(c, "mobile_asset_name")+")", "", readerText(str(c, "note")), "")
			if chartRows, e := rows(c, "rows"); e == nil && len(chartRows) > 0 {
				if _, bound := chartRows[0].(map[string]any)["source_status"]; bound {
					lines = append(lines, reader5ChartLines(chartRows)...)
				}
			}
		}
	}
	text("", str(r, "notes"))
	text("## ", "完整分析与证据附录")
	if _, current := r["metric_table"]; current {
		text("### ", "历史期间比较")
		text("", "主章节以当前观察和趋势图为主；此处保留逐期比较，不将其冒称同比或单季金额。")
	} else {
		text("### ", "非相邻报告日比较")
		text("", "相邻报告日比较已在各主题列明。以下保留另外的获准比较，不将其冒称同比。")
	}
	history, err := rows(r, "historical")
	if err != nil {
		return "", err
	}
	for _, c := range history {
		if err = claim(c); err != nil {
			return "", err
		}
	}
	text("### ", "研究范围与待核实项")
	questions, err := rows(r, "questions")
	if err != nil {
		return "", err
	}
	for _, v := range questions {
		q, ok := v.(map[string]any)
		if !ok {
			return "", errors.New("invalid question")
		}
		text("", str(q, "text")+" "+str(q, "status")+"。")
	}
	verification, err := rows(r, "verification")
	if err != nil {
		return "", err
	}
	for _, v := range verification {
		q, ok := v.(map[string]any)
		if !ok {
			return "", errors.New("invalid verification")
		}
		text("", str(q, "text"))
	}
	evidence, err := rows(r, "evidence")
	if err != nil {
		return "", err
	}
	text("### ", fmt.Sprintf("证据附录 · %d项事实", len(evidence)))
	text("", fmt.Sprintf("仅列本次已选取的%d项事实；未纳入的财务数据不等于已完成分析。精确原值用于核对，显示值有四舍五入。", len(evidence)))
	text("", "来源只沿用本报告已保存的字段与引用；未记录的供应商、公告链接或页码不补造。")
	for _, v := range evidence {
		e, ok := v.(map[string]any)
		if !ok {
			return "", errors.New("invalid evidence")
		}
		if !regexp.MustCompile(`^evidence-[1-9][0-9]*$`).MatchString(str(e, "anchor")) {
			return "", errors.New("invalid evidence anchor")
		}
		text("### ", str(e, "label")+" · "+str(e, "period"))
		lines = append(lines, "<a id=\""+str(e, "anchor")+"\"></a>", "")
		raw := "无法确认"
		if e["raw_value"] != nil {
			raw = str(e, "raw_value") + " " + str(e, "raw_unit")
		}
		line := str(e, "value") + "；精确原值：" + raw + "；底层财务数据币种：" + str(e, "currency") + "；范围：" + str(e, "scope") + "。出处：" + str(e, "source") + "。"
		if status := str(e, "source_status"); status != "" {
			labels := map[string]string{"complete": "完整", "incomplete": "不完整", "not_applicable": "无需回源（缺失项）"}
			label, known := labels[status]
			if !known {
				return "", errors.New("invalid source status")
			}
			line += "来源状态：" + label + "。"
		}
		text("", line)
	}
	text("## ", "报告信息")
	text("", str(r, "report_info"))
	return strings.Join(lines, "\n"), nil
}

func reader5MetricLines(rows []any) []string {
	lines := []string{"## 核心指标", "", "| 指标 | 实际期间 / 口径 | 本期 | 同比 | 依据 |", "| --- | --- | --- | --- | --- |"}
	for _, value := range rows {
		row := value.(map[string]any)
		current, yoy := "无法确认", "不适用或暂未纳入"
		if cell, ok := row["value"].(map[string]any); ok {
			current = str(cell, "text")
		}
		if cell, ok := row["yoy"].(map[string]any); ok {
			yoy = str(cell, "text")
		}
		line := "| " + strings.Join([]string{readerText(str(row, "label")), readerText(str(row, "period_end") + " / " + str(row, "basis")), readerText(current), readerText(yoy)}, " | ") + " |"
		if anchors, ok := row["evidence_anchors"].([]any); ok {
			for _, anchor := range anchors {
				line += " [依据](#" + anchor.(string) + ")"
			}
		}
		lines = append(lines, line)
	}
	return append(lines, "")
}

func reader5ChartLines(rows []any) []string {
	lines := []string{"同源数据表：", "", "| 实际报告期 | 指标 | 数值 | 精确原值 | 单位 / 原币 | 来源状态 |", "| --- | --- | --- | --- | --- | --- |"}
	labels := map[string]string{"complete": "完整", "incomplete": "不完整", "not_applicable": "无需回源（缺失项）"}
	for _, value := range rows {
		row := value.(map[string]any)
		raw, currency := "无法确认", str(row, "currency")
		if row["raw_decimal"] != nil {
			raw = str(row, "raw_decimal")
		}
		if currency == "" {
			currency = "未确认"
		}
		status := labels[str(row, "source_status")]
		cells := []string{str(row, "period_end"), str(row, "label"), str(row, "text"), raw, str(row, "unit") + " / " + currency, status}
		for i := range cells {
			cells[i] = readerText(cells[i])
		}
		lines = append(lines, "| "+strings.Join(cells, " | ")+" |")
	}
	return append(lines, "")
}
