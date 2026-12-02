package runtimeapp

import (
	"errors"
	"strings"
)

// The persisted parent, findings and content hashes are checked by research28Bundle.
// Generate Markdown from the same reader object, never from a separate prose artifact.
func readerText(text string) string {
	text = strings.NewReplacer("&", "&amp;", "<", "&lt;", ">", "&gt;", "\r", " ", "\n", " ").Replace(text)
	var out strings.Builder
	for _, c := range text {
		if strings.ContainsRune("\\`*_{}[]()#!|", c) {
			out.WriteRune('\\')
		}
		out.WriteRune(c)
	}
	return out.String()
}

func researchReaderMarkdown(reading map[string]any) (string, error) {
	r, ok := reading["reader"].(map[string]any)
	if !ok {
		return "", errors.New("missing reader")
	}
	sections, ok := r["sections"].([]any)
	if !ok || len(sections) > 3 {
		return "", errors.New("invalid sections")
	}
	charts := map[string]map[string]any{}
	chartRows, ok := reading["charts"].([]any)
	if !ok {
		return "", errors.New("invalid charts")
	}
	for _, value := range chartRows {
		c, ok := value.(map[string]any)
		if !ok {
			return "", errors.New("invalid chart")
		}
		charts[str(c, "chart_id")] = c
	}
	lines := []string{"# " + readerText(str(r, "title")), "", "实际报告期：" + readerText(str(r, "period")), "", readerText(str(r, "provenance")), "", readerText(str(r, "opening")), ""}
	for _, value := range sections {
		s, ok := value.(map[string]any)
		if !ok {
			return "", errors.New("invalid section")
		}
		lines = append(lines, "## "+readerText(str(s, "title")), "", readerText(str(s, "summary")), "")
		paragraphs, ok := s["paragraphs"].([]any)
		if !ok {
			return "", errors.New("invalid paragraphs")
		}
		for _, p := range paragraphs {
			text, ok := p.(string)
			if !ok {
				return "", errors.New("invalid paragraph")
			}
			lines = append(lines, readerText(text), "")
		}
		ids, ok := s["chart_ids"].([]any)
		if !ok {
			return "", errors.New("invalid chart references")
		}
		for _, id := range ids {
			key, ok := id.(string)
			c := charts[key]
			if !ok || c == nil {
				return "", errors.New("unbound chart")
			}
			lines = append(lines, "!["+readerText(str(c, "label"))+"]("+str(c, "mobile_asset_name")+")", "", readerText(str(c, "note")), "")
		}
	}
	lines = append(lines, "## 阅读说明", "", readerText(str(r, "notes")), "")
	return strings.Join(lines, "\n"), nil
}
