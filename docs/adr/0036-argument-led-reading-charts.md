# 0036：论证式阅读与证据绑定图表

日期：2026-11-14。状态：已实施、最终回归、视觉检查和本机部署完成；reading5真实在线任务未验收。施工见[M2记录](../implementation/m2-report-charts-20261114.md)。

## 背景

reader4虽有类型化claim和来源manifest，但仍按固定顺序展开事实，重复关键发现、历史位置和模型组合，图表只覆盖三个已选时点。需要把“研究阅读”与“完整审计附录”分开，同时保留全部绑定。

## 决定

1. 新任务默认 `research-reading.5.0` / `reading-policy.5.0`。
2. 报告新增 headline、带研究含义/判断边界的关键发现和同源核心指标表。
3. 主章节固定为增长与盈利、现金流与利润质量、资产负债与流动性；positions并入主题，growth_order可进入主章节，重复/仅复读claim进入 `omitted_claims` 而不删除审计对象。
4. 相邻和非相邻逐期比较统一进入“历史期间比较”附录，主章节由当前观察与趋势图承担。
5. candidate新增 `field_evidence`，将逐期metric dependencies连接原始字段和source_registry。
6. 图表最多6张：最新TTM同比、收入TTM趋势、同累计期间现金流/利润、现金流TTM趋势、负债率和流动比率历史。每点有point_hash/source_refs/source_status，并提供同源数据表。
7. 柱图使用零基线；趋势图非零范围明确标注；缺失不连线，不补零，不使用双轴。
8. 旧reading1/2/3/4不变；Go、Python、浏览器、Markdown和ZIP同源支持5.0。

## 后果

- 报告正文围绕研究问题组织，完整事实和未展示原因仍可审计。
- 全序列图不再依赖模型逐点选择，但点级来源仍由程序绑定。
- M3才进行报告路由、证据抽屉和工作台视觉重构；M4才加入调查型Agent。
- reading5真实模型/在线任务需要另行验收。

## 验证

- reading5定向9/9通过；最终Python全量805项，1个既有依赖跳过，其余通过。
- Go全量测试、build、vet通过；Go/Python固定夹具的Markdown和ZIP一致，图点/manifest篡改拒绝。
- 桌面、移动和实际生产阅读器离线整页均已渲染查看；预览明确为Mock。
- 新Runtime/Agent已部署8080；旧3.1/reading3报告列表/详情200，历史警告保留。
- 未提交新研究或调用真实模型。
