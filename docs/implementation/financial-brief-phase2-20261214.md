# 第二阶段 · 财报速读生成器

第一阶段已通过。第二阶段只改变正式报告的阅读与导出。打开已发布报告时，服务从归属校验后的同一工件生成速读，不发起新研究，不修改已存的 JSON、Markdown 或阅读包。创建新研究仍沿用原有模型编排。

## 读者会看到什么

- 首句给出本期最值得核对的关系。合并盈利且经营现金净流出时先讲现金，否则优先比较收入和归母净利润的滚动同比。累计现金流比较用合并净利润。覆盖率仅在能确认合并利润为正时补充。
- 同比增速差从原始十进制数计算，再换算为百分点。累计收入、归母净利润的规则提示从原报告相同财期的累计指标读取，并保留对比期间。负债率阈值只用于提示。
- 原因以待核查问题单列。没有毛利率、可用资金或到期信息时标出判断限制。原报告、趋势图、缺失字段和完整证据留在展开区。单独的专项报告沿用原入口。
- 详情可选字段 `data.brief` 及 ZIP 内的 `brief.json` 遵循[速读格式](../../contracts/schemas/financial-brief.schema.json)。`SourceHash` 指向阅读对象的内容摘要。`Digest` 使用项目标准 JSON 规范化，将该字段置空后计算 SHA-256。该校验可发现意外变更，不能替代原始工件的访问控制和来源校验。
- `format=html`、`brief`、`brief_bundle` 分别下载独立网页、Markdown 和包含二者及数据的压缩包。原 `json`、`markdown`、`bundle` 不变。仅支持 history-report.2.8 与 research-reading.5.0 组合。旧版本或速读生成条件不足时保留原读法，显式请求不支持的速读导出会被拒绝。

## 复验

在项目根目录、已配置 Playwright 的 PowerShell 中运行。未提供冻结报告时，Go 常规测试仍使用仓库受控样本。

```powershell
$env:FINRUN_BRIEF_FIXTURE=(Resolve-Path 'artifacts/validation/tencent-live-acceptance-20261115/report.json').Path
$env:FINRUN_BRIEF_OUTPUT=Join-Path (Get-Location) 'artifacts/phase2/tencent'
./scripts/go.ps1 test ./internal/runtimeapp -run '^TestBrief' -count=1
node scripts/check_research_workspace.cjs artifacts/validation/tencent-live-acceptance-20261115/run-detail.json artifacts/phase2/tencent/brief.json
```

## 真人阅读验证（待做）

给不同读者交替分配原版与速读版，隐藏版本名称。同一人不要先后看同一家公司两版再计时。逐题记录首次答对秒数、误读次数、成功打开对应证据与否、手机滚动次数。未作答与未找到证据单列。下表供主持人核对，勿提前提供答案。

| 任务 | 判断依据 |
|---|---|
| 腾讯的 366.92 亿元指什么 | 2026 年上半年经营现金流净额减合并净利润，与归母净利润和滚动期区分 |
| 中国建筑的两项经营现金流为何正负不同 | 2026 年前三季度净流出 453.93 亿元，滚动 12 个月净流入 447.35 亿元，起算时间不同 |
| 腾讯能否据此断定成本变化的影响 | 毛利率未确认，需要补充营业成本和分部披露 |
| 新版哪句是公司对差额的原话 | 速读没有引用公司原话，应收、存货、应付变动均待核查 |

浏览器自动化只验证交互、排版和内容一致性，未测量真人理解速度。
