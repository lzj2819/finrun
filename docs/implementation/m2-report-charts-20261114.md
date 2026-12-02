# M2：论证式报告与任务驱动图表施工设计

日期：2026-11-14  
状态：已实施并通过最终回归、视觉检查及本机部署；reading5真实在线任务未验收  
前置：[M1统一Claim与证据](m1-claim-evidence-20261114.md)

## 1. 本阶段具体要做什么

新任务默认生成 `research-reading.5.0` / `reading-policy.5.0`，把当前“逐事实播报”改为：

1. 报告身份与数据状态；
2. 一句话本期主旨；
3. 3–5条关键发现；
4. 核心指标表；
5. 增长与盈利、现金流与利润质量、资产负债与流动性；
6. 历史比较、研究范围、待核实项和证据附录。

本阶段不改变财务公式、Agent角色、模型预算或来源数值，不做完整工作台路由/视觉改版。

## 2. 正文与去重规则

### 2.1 主旨与关键发现

- `headline` 只组合摘要中已获准的程序claim，不增加新数值或原因。
- 每条 summary claim 增加：
  - `implication`：有限的研究含义，例如“比较利润与收入增速，不单独证明盈利能力提升”；
  - `limitations`：与该claim证据直接相关的unknown/判断边界；
  - 现有文本、类型、fact绑定、证据锚点和可选hypothesis保持。
- 关键发现仍由当前已获准摘要产生，数量最多5条；没有合法摘要时明确说明，不编制造势主旨。

### 2.2 核心指标表

从同源 `key_metrics` 生成 `metric_table`，每行包含指标、实际期间、TTM/时点口径、本期值、同比、状态和证据锚点。缺失显示无法确认，不补零。

### 2.3 章节组织与去重账本

- 保留增长/现金流/负债三个主章节。
- positions按指标并入对应章节，不再单列“对照与位置”。
- Interpreter的 `growth_order` 并入增长章节；仅拼接已有statement的 `question_profile` 不重复进入正文。
- 与关键发现文字相同的章节段落不重复展示。
- 所有未展示claim进入 `omitted_claims`，记录claim_id、derivation和原因；原claim、block_locations和manifest仍可审计，不能通过删除审计对象假装去重。
- 非相邻及相邻逐期历史比较统一进入“历史期间比较”附录，由主章节趋势图承担序列阅读；研究范围、待核实项和证据继续进入附录。

## 3. 图表数据绑定

### 3.1 新增字段证据投影

`reporting.candidate` 从当前冻结分析输入生成 `field_evidence`，以plan evidence_id索引：

- field、实际期间、值/状态、原始字段和标签、source_ref；
- basis、scope、币种和单位。

不包含来源正文、headers或凭据。逐期metric的dependencies通过这些ID解析source_ref，再连接M1 source_registry。

### 3.2 图点合同

每个图点包含：

- 实际期间、显示值、精确原值、单位/原币、绘图值和状态；
- `point_hash`：该逐期metric/字段cell的程序hash；
- `source_refs`、`source_status`；
- 同源表格必须可读，tooltip不是唯一入口。

趋势图来自全部已保存逐期指标，不再要求模型把每个点选成研究结论；但每点仍由point hash、依赖字段和来源状态绑定。

## 4. 图表矩阵

| 图 | 数据与任务 | 所属章节 | 规则 |
|---|---|---|---|
| 最近12个月主要指标同比 | 最新收入/归母利润/合并利润/经营现金流同比 | 增长与盈利 | 单一零基线柱图，不用双轴 |
| 营业收入TTM历史 | 全部可用逐期收入TTM | 增长与盈利 | 实际日期间隔，至少3个可用点 |
| 累计经营现金流与合并净利润 | 最新实际累计期间的两个同口径字段 | 现金流与利润质量 | 仅两字段、同币种同期间，不混TTM |
| 经营现金流TTM历史 | 全部可用逐期经营现金流TTM | 现金流与利润质量 | 缺失留缺口，不补零 |
| 资产负债率历史 | 全部可用报告日比率 | 资产负债与流动性 | 独立图，不与流动比率共轴 |
| 流动比率历史 | 全部可用报告日比率 | 资产负债与流动性 | 独立图，至少3个可用点 |

最多6张。数据不足、单位/币种不一致或最新期间无法确认时跳过相应图，并在同源记录中保留原因，不为了数量生成图。

柱图纵轴包含零；趋势线可使用非零范围，但必须在note明确“纵轴按已保存范围显示”，防止视觉夸大。线/柱使用现有单一蓝色，负值使用既有暖色；不引入未校验的分类色板。

## 5. 同源输出与兼容

- 新 `reader_v5.py` 基于reader4构建并重建content hash；旧reading4不变。
- `reader_v3.narrative` 增加仅在新版本存在时使用的headline、finding含义、metric table和chart data table；旧版本没有这些字段，因此输出不变。
- Go `researchReader3Markdown` 同源支持5.0；网页沿用当前布局，以相同内容渲染，不做M3完整 redesign。
- Markdown/ZIP包含每张图的同源表格；网页提供期间选择/焦点值和可展开表格。
- `research-reader5.schema.json` 强制headline、metric_table、omitted_claims、图点和manifest结构。

## 6. 修改文件清单

- 新增 `reader_v5.py`、`charts_v5.py`、`research-reader5.schema.json`、定向测试和离线Mock夹具。
- 更新 `reporting.py`、`reading.py`、`markdown.py`、`reader_v3.py`。
- 更新 Go reader/bundle/API和 `web/research-reading.js`、`history-research.js`。
- 更新ADR、STATUS、VALIDATION、README/CURRENT_ARCHITECTURE和上位方案。

## 7. 必须先通过的测试

1. headline、摘要含义和边界只来自已获准claim；unknown不补零。
2. 核心指标表与key_metrics逐字段一致，证据锚点有效。
3. 摘要重复段落、独立position/interpretation章节和question_profile复读不重复出现；omitted_claims完整可审计。
4. positions和growth_order归入正确主题，block_locations和manifest不失效。
5. 六类图按数据条件生成；不足三点、单位/币种冲突、最新期不明时跳过。
6. 柱图有零基线；趋势线非零范围有明确说明；缺失点不连线。
7. 每点point_hash/source_refs/status可重建；篡改图点、来源或manifest拒绝。
8. 网页、Markdown、ZIP的主旨、关键发现、指标表、图和表格同源。
9. 旧reading1/2/3/4和当前真实旧报告兼容；M0/M1安全合同不回退。
10. 无真实模型或新研究，live单独标记未验收。

## 8. 验收顺序

先运行正文/图表定向测试，再做跨语言Fixture、相关研究链回归、Python/Go全量、JS检查、镜像构建部署和旧报告浏览器核查。视觉图表必须实际渲染并查看桌面/移动结果；不把SVG源码存在当作视觉验收。

## 9. 实际实施与验证结果

- 已实现reading5主旨、关键发现含义/边界、KPI表、三主题章节、历史比较附录和 `omitted_claims` 去重账本。原claim、block_locations和manifest保留。
- 已实现 `field_evidence` 与6类任务图。每点绑定point_hash/source_refs/source_status；网页、Markdown、ZIP均有同源数据表。
- 实际整页预览后将逐期比较从主章节统一移到附录，并采用“增长与盈利 / 现金流与利润质量 / 资产负债与流动性”标题，避免主章节再次被序列播报占满。
- reading5定向9/9通过；最终Python全量805项，1个既有依赖跳过，其余通过；Go最终test/build/vet通过。
- Go/Python固定Mock夹具的Markdown和ZIP一致；6图资产、点hash和manifest篡改拒绝。
- 桌面、移动和生产阅读器整页均经实际Chrome渲染并查看。证据目录：`artifacts/validation/m2-reader5-preview-20261114T144505Z`，含桌面/移动/整页PNG、预览HTML和hash manifest；全部为离线Mock，未提交研究或调用模型。
- 当前本机8080绑定 Runtime `sha256:3474c18902959f94a1d8e134cde78ca30830828eefd06a571b6693db9a8feabb` 和 Agent `sha256:64f074b2cbd2efd20f06d2eebc811191159295b3de77bb669c22199b5175455e`。
- Agent禁网镜像确认 `research-nodes.3.2`、reading5和candidate默认5.0。旧3.1/reading3列表/详情200，历史警告可见，登录控件0。
- 镜像证据：`history-runtime-image-20261114T151015Z.json`、`history-agent-m2-overlay-20261114T151017Z.json`。构建临时容器已清理，数据库和命名卷保留。
- reading5 live链为not_run；不将离线视觉/合同结果冒称真实模型质量。决策见[ADR-0036](../adr/0036-argument-led-reading-charts.md)。
