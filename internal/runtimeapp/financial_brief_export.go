package runtimeapp

import (
	"bytes"
	"encoding/json"
	"fmt"
	"html/template"
	"strings"

	"finrun/internal/taskapi"
)

const comparisonNote = "余额取期末，其他金额按财年累计。单季取同一财年相邻累计值之差。毛利为收入减营业成本。毛利率和合并净利率分别用毛利和合并净利润除以收入。收入影响按上期利润率计算，利润率影响按本期收入计算。展示值可能有舍入差异。程序复算独立于模型评审结论，具体经营原因需查公司原文。"

const briefNote = "速读由程序根据冻结数据整理，公司原文单独标注。增速差按未舍入的同比值计算，单位为百分点。累计从本财年初算起，最近 12 个月从报告日向前滚动。缺失数据不按零计算。"

func (b *financialBrief) Labels(ids []string) string {
	var labels []string
	seen := map[string]bool{}
	for _, id := range ids {
		for _, s := range b.Sources {
			if s.Anchor == id && s.Label != "" && !seen[s.Label] {
				labels = append(labels, s.Label)
				seen[s.Label] = true
			}
		}
	}
	return strings.Join(labels, "、")
}

func markdownQuote(text string) string {
	lines := strings.Split(text, "\n")
	for i, line := range lines {
		lines[i] = readerText(line)
	}
	return strings.Join(lines, "\n> ")
}
func (b *financialBrief) markdown() []byte {
	var out bytes.Buffer
	line := func(format string, args ...any) { fmt.Fprintf(&out, format+"\n", args...) }
	line("# %s · %s\n", readerText(b.Company), b.Period)
	line("%s\n", readerText(b.Provenance))
	line("## %s\n", readerText(b.Title))
	for i, f := range b.Findings {
		if i > 0 {
			line("### %s\n", readerText(f.Title))
		}
		line("%s 〔%s〕\n", readerText(f.Text), readerText(b.Labels(f.Anchors)))
	}
	if value := b.Research; value != nil {
		line("## 深度研究补充核查\n")
		line("%s\n", readerText(value.Coverage))
		for _, c := range value.Checks {
			line("### %s\n", c.Title)
			line("%s 〔%s〕\n", readerText(c.Text), readerText(b.Labels(c.Anchors)))
			if c.Hypothesis != "" {
				line("模型假设（待核实）　%s\n", readerText(c.Hypothesis))
			}
		}
	}
	if c := b.Comparison; c != nil {
		line("## 本期与上年同期 · %s\n", c.Stage)
		line("本期 %s　上年同期 %s\n", c.Current, c.Prior)
		line("| 指标 | 上年同期 | 本期 | 变化 | 依据 |\n|---|---:|---:|---:|---|")
		for _, r := range c.Rows {
			line("| %s | %s | %s | %s | %s |", r.Label, readerText(r.Prior), readerText(r.Current), readerText(r.Change), readerText(b.Labels(r.Anchors)))
		}
		line("\n%s\n", comparisonNote)
		for _, s := range c.Limits {
			line("- %s", s)
		}
	}
	for _, n := range b.Notices {
		line("- %s", readerText(n))
	}
	if d := b.Disclosures; d != nil {
		line("\n## 同期公司披露 · %s\n", d.Period)
		line("公告日期 %s，选取 %d / %d 页。%s\n", d.Disclosed[:10], len(d.Pages), d.Total, d.Coverage)
		if d.Schema == "finrun-disclosure.2" {
			line("可检索 %d 页。\n", len(d.ReadPages))
		}
		for _, v := range d.Items {
			line("### %s · %s · [PDF 第 %d 页](%s#page=%d)\n", v.Label, readerText(v.Section), v.Page, d.URL, v.Page)
			line("> %s\n\n程序核对 · %s\n", markdownQuote(v.Quote), readerText(v.Note))
			if v.AmountPage != 0 {
				line("[核对金额与同比 · PDF 第 %d 页](%s#page=%d)\n\n> %s\n", v.AmountPage, d.URL, v.AmountPage, markdownQuote(v.AmountQuote))
			}
		}
		if len(d.Gaps) > 0 {
			line("### 仍待核实\n")
			for _, g := range d.Gaps {
				link := ""
				if g.Page > 0 {
					link = fmt.Sprintf(" [PDF 第 %d 页](%s#page=%d)", g.Page, d.URL, g.Page)
				}
				line("- %s　%s%s", g.Label, g.Explanation, link)
			}
		}
		line("\n[打开公告](%s) · PDF SHA-256 %s\n", d.URL, d.PDF)
	}
	if len(b.Trends) > 0 {
		line("\n## 近三年同期对照\n")
		for _, t := range b.Trends {
			var points []string
			for _, v := range t.Points {
				points = append(points, v.Date+" "+v.Value)
			}
			line("- %s · %s", t.Label, strings.Join(points, " → "))
		}
	}
	if len(b.Questions) > 0 {
		line("\n## 下一步核查（原因待证实）\n")
		for _, q := range b.Questions {
			line("- %s", readerText(q))
		}
	}
	line("\n## 关键指标\n\n| 口径 | 指标 | 数值 | 同比 | 证据 |\n|---|---|---:|---:|---|")
	for _, r := range b.Rows {
		line("| %s | %s | %s | %s | %s |", r.Group, readerText(r.Label), readerText(r.Value), readerText(r.Change), readerText(b.Labels(r.Anchors)))
	}
	line("\n%s\n\n## 复核依据\n", briefNote)
	for _, s := range b.Sources {
		line("- %s · %s · %s · %s %s %s · %s", readerText(s.Anchor), readerText(s.Label), readerText(s.Period), readerText(s.Raw), readerText(s.Unit), readerText(s.Currency), readerText(s.Source))
	}
	line("\n来源 SHA-256 %s\n\n速读数据 SHA-256（Digest 置空）%s", b.SourceHash, b.Digest)
	return out.Bytes()
}

var briefHTML = template.Must(template.New("brief").Parse(`<!doctype html>
<html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{{.Company}} · {{.Period}} 财报速读</title>
<style>
body{margin:auto;max-width:48rem;padding:4vw;background:#fafbf9;color:#183249;font:17px/1.8 system-ui,sans-serif;overflow-wrap:anywhere}
header,small,footer{color:#516675;font-size:.88rem}header strong{display:block;color:#08675e;font-size:1.05rem}
h1,h2{line-height:1.4;margin:1.2em 0 .45em}h1{font-size:clamp(1.55rem,4vw,2.1rem)}h2{font-size:1.25rem}
p{margin:.4em 0}aside{border-left:4px solid #277a70;padding:1px 1em;background:#eef5f1;margin:1.6em 0}li+li{margin-top:.5em}
table{width:100%;font-size:.92rem;border-collapse:collapse}td,th{padding:.55em;text-align:left;border-bottom:1px solid #d5dfdf}td:nth-child(n+3),th:nth-child(n+3){text-align:right;font-variant-numeric:tabular-nums}summary{cursor:pointer;color:#08675e}details,footer{margin:1.5rem 0}
@media(max-width:520px){body{font-size:16px}table,tbody{display:block}thead{position:absolute;clip-path:inset(100%)}tr{display:grid;grid-template-columns:1fr auto;gap:.2em .5em;padding:.65em 0;border-bottom:1px solid #d5dfdf}td{border:0;padding:0}td:first-child{color:#516675;font-size:.85rem}td:nth-child(2){grid-column:1;grid-row:2;font-weight:600}td:nth-child(3){grid-column:2;grid-row:2}td:nth-child(4){grid-column:2;grid-row:1;color:#516675;font-size:.85rem}td:nth-child(4)::before{content:"同比 "}}
.comparison td:nth-child(n+2),.comparison th:nth-child(n+2){text-align:right}.comparison td:nth-child(3){font-weight:bold;background:#eef5f1}
@media(max-width:520px){.comparison tr{grid-template-columns:1fr 1fr}.comparison td:nth-child(n){grid-row:auto;grid-column:auto;text-align:left;font-weight:400;color:inherit}.comparison td:first-child,.comparison td:last-child{grid-column:1/-1}.comparison td:first-child{font-weight:bold}.comparison td:nth-child(2)::before{content:"上年同期 "}.comparison td:nth-child(3)::before{content:"本期 "}.comparison td:nth-child(4)::before{content:"变化 "}}
@media print{body{font-size:11pt}tr,aside{break-inside:avoid}}
</style>
<header><strong>{{.Company}} · {{.Period}}</strong>{{.Provenance}}</header>
<main><h1>{{.Title}}</h1>
{{range $i,$f:=.Findings}}{{if $i}}<h2>{{.Title}}</h2>{{end}}<p>{{.Text}}</p><small>依据 {{$.Labels .Anchors}}</small>{{end}}
{{with .Research}}<section><h2>深度研究补充核查</h2><p>{{.Coverage}}</p>
{{range .Checks}}<h3>{{.Title}}</h3><p>{{.Text}}</p><small>依据 {{$.Labels .Anchors}}</small>
{{if .Hypothesis}}<p>模型假设（待核实）　{{.Hypothesis}}</p>{{end}}{{end}}</section>{{end}}
{{with .Comparison}}<h2>本期与上年同期 · {{.Stage}}</h2>
<small>本期 {{.Current}}　上年同期 {{.Prior}}</small>
<table class="comparison"><thead><tr><th>指标</th><th>上年同期</th><th>本期</th><th>变化</th></tr></thead><tbody>
{{range .Rows}}<tr title="{{$.Labels .Anchors}}"><td>{{.Label}}</td><td>{{.Prior}}</td><td>{{.Current}}</td><td>{{.Change}}</td></tr>{{end}}
</tbody></table><small>{{$.ComparisonNote}}</small>{{range .Limits}}<p>{{.}}</p>{{end}}{{end}}
{{range .Notices}}<p>{{.}}</p>{{end}}
{{with .Disclosures}}<section><h2>同期公司披露 · {{.Period}}</h2>
<small>公告日期 {{slice .Disclosed 0 10}} · 选取 {{len .Pages}} / {{.Total}} 页{{if eq .Schema "finrun-disclosure.2"}} · 可检索 {{len .ReadPages}} 页{{end}}</small>
<p>{{.Coverage}}</p>
{{range .Items}}<h3>{{.Label}}</h3>
<small>{{.Section}} · <a href="{{$.Disclosures.URL}}#page={{.Page}}">PDF 第 {{.Page}} 页</a></small>
{{if eq .Topic "bridge"}}<details><summary>核对调节表原文</summary><pre style="white-space:pre-wrap">{{.Quote}}</pre></details>{{else}}<blockquote>{{.Quote}}</blockquote>{{end}}
<small>程序核对 · {{.Note}}</small>
{{if .AmountPage}}<details><summary>核对金额与同比 · 第 {{.AmountPage}} 页</summary><pre style="white-space:pre-wrap">{{.AmountQuote}}</pre><a href="{{$.Disclosures.URL}}#page={{.AmountPage}}">打开金额表第 {{.AmountPage}} 页</a></details>{{end}}{{end}}
{{if .Gaps}}<aside><h3>仍待核实</h3>{{range .Gaps}}<p><strong>{{.Label}}</strong>　{{.Explanation}}{{if .Page}} <a href="{{$.Disclosures.URL}}#page={{.Page}}">PDF 第 {{.Page}} 页</a>{{end}}</p>{{end}}</aside>{{end}}
<details><summary>公告文件与选页</summary><a href="{{.URL}}">打开公告</a><br>PDF SHA-256 {{.PDF}}<br>选页 {{.Pages}}{{if .ReadPages}}<br>可检索页 {{.ReadPages}}{{end}}</details></section>{{end}}
{{if .Trends}}<h2>近三年同期对照</h2>
{{range .Trends}}<p><strong>{{.Label}}</strong><br>{{range $i,$point:=.Points}}{{if $i}} → {{end}}<span style="display:inline-block"><small>{{.Date}}</small><br>{{.Value}}</span>{{end}}</p>{{end}}{{end}}
{{if .Questions}}<aside><h2>下一步核查（原因待证实）</h2><ul>{{range .Questions}}<li>{{.}}</li>{{end}}</ul></aside>{{end}}
<h2>关键指标</h2><table><thead><tr><th>口径</th><th>指标</th><th>数值</th><th>同比</th></tr></thead><tbody>
{{range .Rows}}<tr title="{{$.Labels .Anchors}}"><td>{{.Group}}</td><td>{{.Label}}</td><td>{{.Value}}</td><td>{{.Change}}</td></tr>{{end}}
</tbody></table><small>{{.Note}}</small>
<details><summary>复核依据与计算原值</summary>{{range .Sources}}<p>{{.Anchor}} · {{.Label}} · {{.Period}}<br>{{.Raw}} {{.Unit}} {{.Currency}}<br><small>{{.Source}}</small></p>{{end}}</details></main>
<footer>来源 SHA-256 {{.SourceHash}}<br>速读数据 SHA-256（Digest 置空）{{.Digest}}</footer></html>`))

func (b *financialBrief) ComparisonNote() string { return comparisonNote }
func (b *financialBrief) Note() string           { return briefNote }

func (b *financialBrief) export(format string) (taskapi.Artifact, error) {
	if format == "brief" {
		return taskapi.Artifact{ContentType: "text/markdown; charset=utf-8", Data: b.markdown()}, nil
	}
	var out bytes.Buffer
	if err := briefHTML.Execute(&out, b); err != nil {
		return taskapi.Artifact{}, err
	}
	if format == "html" {
		return taskapi.Artifact{ContentType: "text/html; charset=utf-8", Data: out.Bytes()}, nil
	}
	if format != "brief_bundle" {
		return taskapi.Artifact{}, taskapi.ErrInvalidInput
	}
	data, err := json.MarshalIndent(b, "", "  ")
	if err != nil {
		return taskapi.Artifact{}, err
	}
	zip, err := readingArchive(map[string][]byte{"index.html": out.Bytes(), "brief.md": b.markdown(), "brief.json": data})
	return taskapi.Artifact{ContentType: "application/zip", Data: zip}, err
}
