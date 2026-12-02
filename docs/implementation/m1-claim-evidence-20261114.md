# M1：统一 Claim 与证据对象施工设计

日期：2026-11-14  
状态：已实施并通过离线回归及本机部署；reading4真实在线任务未验收  
上位方案：[真实财报研究与 Agent 工作台重构](research-product-reform-20261114.md)  
前置：[M0数值与期间正确性](m0-interpreter-numeric-safety-20261114.md)

## 1. 本阶段具体要做什么

建立一条可程序验证的连接：

```text
报告 claim
  → fact_id / statement_id
  → 原始字段 source_ref
  → source_registry[source_ref]
  → provider + 公共请求URL + 获取时间 + 内容SHA256
```

同时定义新版 `research-reading.4.0`，让事实、程序关系、模型解读、历史背景和局限不再是同一种无类型段落。

本阶段不重排报告章节、不重做图表、不引入证据抽屉等完整工作台改版，不获取公告原文，不启动调查型Agent。

## 2. 已查明的现状与缺口

- 冻结字段保存 `source_ref/source_field/source_label`，当前真实 Tencent 报告也保留了这些字段。
- provider、公共请求URL、起止时间和内容hash存在于历史 envelope 的 `raw_responses`。
- Runtime 已把原始响应作为不可变工件保存；不需要联网恢复来源。
- 当前 `AnalysisInput` 没有来源注册表，报告只能显示“已保存在线财务字段”。
- 当前 reader3 claim 没有类型和直接 fact_ids；证据只有显示文本，没有结构化来源记录或manifest。

## 3. 新分析快照：`source_registry`

`BuildAnalysis` 从已经 replay/identity 验证的 history + analysis envelope 生成 `source_registry`，并按内容SHA256索引。

每个注册项只包含：

- `sha256`；
- `provider`、`kind`；
- `request`：公开 method/url/params/form；**不包含请求头、Cookie、授权信息或响应正文**；
- `started_at`、`finished_at`、`http_status`；
- `bytes`。

规则：

1. 同一SHA256在history/analysis中重复出现时，元数据必须完全一致，否则停止构建。
2. 不根据市场猜provider；没有原始记录就保持缺失。
3. 新 BuildAnalysis 始终输出注册表；旧夹具/旧报告没有注册表时仍可回放，阅读层标为来源身份不完整。
4. 注册表进入分析快照 canonical bytes 和 input hash，不参与财务数值公式。
5. `history-analysis.1.0` Schema 将该字段作为兼容旧对象的受控可选扩展；新生产路径由 BuildAnalysis 保证输出。

## 4. 新 reading 4.0

### 4.1 Claim

每个 reader claim 增加：

- `claim_type`：`fact | relation | interpretation | context | limitation`；
- `fact_ids`：直接绑定的事实ID列表；历史位置等程序派生背景可以为空，但必须有程序 derivation 标识；
- `derivation`：`statement | interpreter_relation | position_series`；
- 可选 `hypothesis`：与 observation 分开保存，由渲染器统一加“假设（待核实）”前缀。

映射规则：

- 普通值/公式事实 → `fact`；
- period/growth/cashflow等程序关系 → `relation`；
- missing/unavailable → `limitation`；
- positions → `context`；
- Interpreter `.2` → `interpretation`，使用程序 relation observation；旧 `.1` 只在旧 reading3中保留。

正文顺序和 Markdown 叙述在本阶段保持 reader3结构；M2才进行论证式重排和去重。

### 4.2 证据卡

每个 evidence 保留现有值、原值、期间、范围、来源文本和锚点，并增加：

- `source_status`：`complete | incomplete | not_applicable`；
- `source_fields`：原始字段、原始标签、source_ref、实际期间、basis、scope等已保存上下文；
- `source_records`：由source_ref解析出的注册表元数据。

状态定义：

- `complete`：可用数值的所有来源引用均能解析到唯一注册项，provider、公共URL、原始字段和内容hash齐全。
- `incomplete`：可用数值缺少任一上述身份，或引用无法解析；不得显示为完整来源。
- `not_applicable`：该证据为unknown/缺失原因，没有可用数值需要回源；仍需显示原因和已有字段上下文。

### 4.3 追加式证据 manifest

reading4新增 `evidence_manifest`：

- `schema_version = research-evidence-manifest.1`；
- `source_registry_hash`；
- `entries[]`：fact_id、fact_hash、source_refs、source_status、关联claim IDs；
- `manifest_hash`。

manifest在当前报告中由冻结输入一次性确定性生成；条目和来源记录不可原地修改。M4的新原文证据应通过新run/新版manifest追加，不能改变本报告既有条目或财务快照。

## 5. 兼容与同源输出

- `reporting.candidate` 注册 reading4并作为新任务默认；reading1/2/3保留原构建器。
- `reading.validate_reading` 按schema分流，旧报告字节和正文不变。
- Go、Python和浏览器均识别reading4；Markdown、ZIP和网页使用同一claim/evidence对象。
- 本阶段网页沿用现有报告布局，只在证据附录中展示结构化来源身份和状态；证据抽屉/报告路由属于M3。
- 没有注册表的旧冻结夹具在新生成mock阅读中明确为incomplete，不伪造provider；使用显式合成registry的测试必须标为受控测试数据。

## 6. 修改文件清单

数据与合同：

- `internal/history/plan.go`：生成并验证来源注册表。
- `contracts/schemas/history-analysis.schema.json`：受控可选 `source_registry`。
- 相关Go history/plan/schema测试。

阅读与报告：

- `python/finrun_agent/research_v28/reader_v3.py`：提取共享构建逻辑或增加4.0投影，不改变旧3.0输出。
- `python/finrun_agent/research_v28/reading.py`：注册4.0验证。
- `python/finrun_agent/research_v28/reporting.py`：注册新默认、传递registry和来源上下文。
- `python/finrun_agent/research_v28/markdown.py`：注册4.0同源导出。
- `contracts/schemas/research-reader4.schema.json`：新合同。
- `internal/runtimeapp/research28_reader3.go`、bundle/dispatch及 `web/research-reading.js`：识别4.0并保持同源阅读。
- 相关Python/Go/JS测试。

文档：M1记录、ADR、STATUS、VALIDATION、README/CURRENT_ARCHITECTURE和上位方案状态。

## 7. 必须先通过的测试向量

1. BuildAnalysis能从受控envelope生成registry，字段source_ref可解析，且不包含body或headers。
2. 同hash冲突元数据、非法hash、未知provider形状、非法URL/时间/状态均拒绝。
3. 新分析快照schema接受registry；旧无registry夹具仍可计算和回放。
4. reading4每个claim有合法类型、fact_ids和derivation；Interpreter hypothesis单独绑定。
5. 每个manifest entry的fact hash、source refs、claim IDs可由报告重建；任一篡改均失败。
6. 完整来源可显示provider/公共URL/时间；缺失registry明确incomplete；unknown为not_applicable。
7. source_ref无法解析、provider缺失、URL缺失、fact_hash或manifest_hash漂移均拒绝。
8. 网页、Markdown、ZIP的claim文字、证据状态和来源身份一致。
9. 旧reading1/2/3与既有真实报告继续读取，旧3.1警告保留。
10. M0 `.2` Interpreter不能重新引入自由数值文本。

## 8. 验收边界

先运行M1定向测试，再运行研究链/阅读/导出测试和Python/Go全量。构建并部署新Runtime/Agent后，只读取既有报告和运行离线mock验证；不提交新研究、不调用真实模型。没有真实3.2/reading4在线任务时，不宣称新来源链已通过live验收。

## 9. 实际实施与验证结果

- 已实现 `source_registry`、reading4类型化claim、结构化证据卡与manifest。新任务默认reading4；旧1/2/3保持原路径。
- 旧受控夹具缺method/time/status时允许生成不完整注册表，不阻止回放；来源完整性由reading4另行判定。存在但非法或冲突的元数据仍拒绝。
- reading4定向7/7通过，覆盖三市场、完整/不完整/unknown状态、manifest/claim/source篡改、Schema、Markdown/ZIP和旧3.0不变。
- 新增 `research-reader4-controlled.json/.md` 离线Mock夹具；Go直接读取并生成与Python相同的Markdown/ZIP，manifest篡改拒绝。Windows CRLF写字节问题已修正为原始UTF-8字节夹具。
- M1相关Python56/56通过；Python全量796项，1个既有依赖跳过，其余通过；Go全量test/build/vet通过。
- 当前本机8080绑定 Runtime `sha256:6f82e197f2ab0434712c1d5139ff6380ad9c1f882dd7b172568766786d63f2f2` 和 Agent `sha256:b3b166307eb65754491abc85f782a2776f30739edb1c57b3f3f198e6def253f2`。
- Agent禁网镜像确认 `research-nodes.3.2`、`research-reading.4.0` 及candidate默认4.0。旧3.1/reading3报告列表/详情200，历史警告可见，登录控件0。
- 镜像证据：`history-runtime-image-20261114T140314Z.json`、`history-agent-m1-overlay-20261114T140315Z.json`。构建临时容器已清理，数据库和命名卷保留。
- 修改前源码备份位于项目外 `E:\pythonproject\finrun-cleanup-archive-20261114\m1-source-backup-20261114`。
- 未提交新研究或调用真实模型；reading4 live链标记not_run。决策见[ADR-0035](../adr/0035-typed-claims-source-evidence.md)。
