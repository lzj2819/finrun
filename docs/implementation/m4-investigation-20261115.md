# M4：调查型 Agent 垂直切片施工设计

日期：2026-11-15  
状态：离线原型、定向测试、演示与全量回归已完成；生产未接入  
前置：[M1证据对象](m1-claim-evidence-20261114.md)、[M2报告与图表](m2-report-charts-20261114.md)、[M3工作台](m3-workbench-20261114.md)

## 1. 本阶段具体要做什么

实现一个 **独立、离线、可回放的调查型Agent原型**：

```text
冻结财务线索 + 原文证据包
  → Planner提出具体问题
  → 程序执行初次检索与反证检索
  → Analyst阅读后决定补充检索或直接作答
  → 程序校验claim与已读证据
  → Reviewer接受/修正/拒绝
  → 可回放的调查工件
```

原型不改当前生产工作流，不部署为默认研究链，不调用真实模型。只有M5的对照评测证明实际增量价值后，才设计生产接入。

## 2. 为什么采用独立垂直切片

现有 `research_v28` 的 profile/catalog/compiler、checkpoint、Go dispatch与报告合同都高度版本化。直接加入动态工具回路会把正确性、旧报告回放和运行时权限同时扩大，无法清楚评价Agent是否有用。

项目已有以下可复用基础：

- `sec_evidence_v4.parse_document`：原文块、章节、位置和hash；
- `sec_retrieval_v4.RetrievalSession`：BM25、上下文/表格读取、共享计数和恢复；
- 现有DeepSeek模型接口与封闭Pydantic合同；
- M0/M1的数值与来源纪律。

本阶段复用这些组件，不重写解析器、检索器或生产Runtime。

## 3. 输入与证据包

### 3.1 财务线索

使用当前冻结分析输入中的最新指标和unknown，仅作为选题线索。原型不新增公式，不让模型改写数值。

### 3.2 原文证据包

接受1–2份由现有解析器生成的文档及manifest：

- document_sha256、parser_version、report_period、company/source identity；
- sections、blocks、chunk hashes；
- 原文内容属于不可信数据，不得作为工具权限或系统指令。

`RetrievalSession` 负责校验文档/索引hash、块hash、读取计数和恢复。原文包必须与当前公司/期间显式绑定；不一致即拒绝。

## 4. 节点合同

### 4.1 Planner（1次发送）

输出最多2个问题，每项：

- `question_id`、中文问题文本；
- 触发线索的既有metric refs；
- 目标document hash、章节和有界query；
- 完成标准与停止条件。

程序拒绝未知公司/文档/指标、无效query、越界章节和超过2题。

### 4.2 程序初次取证

对每题执行：

1. 主query BM25检索；
2. 独立的限制/反证query（but/however/offset/decline/risk/limitation）；
3. 对少量候选执行read_context，保留候选排名、实读块和未读覆盖。

不能在读取前指定“正确答案”或证据位置。

### 4.3 Analyst（最多2次发送）

首次回复可以：

- 提交最终claim草案；或
- 对一个问题请求一次有界补充检索（新query/章节）。

程序执行补查后，第二次必须提交终稿，不允许继续循环。

每份claim草案包含：

- `question_id`；
- `claim_type = observation | company_explanation | unresolved`；
- 中文陈述；
- 已读取的evidence refs；
- 限制列表；
- 可选待核实假设。

程序规则：

- evidence ref必须是本run实际读取的 `document_sha256:block_id`；
- 不允许数字或URL，防止模型引入未经程序绑定的新数值/来源；
- observation不允许断言因果；
- company_explanation必须明确表示公司/管理层披露，不得升级为独立事实原因；
- unresolved可以说明证据不足，不伪造答案；
- 所有身份、期间和文本位置由程序绑定。

### 4.4 Reviewer（1次，另留1次复审）

对每个claim输出 `accept | revise | reject` 与封闭理由码。未知claim、无变化修正、重复ID均拒绝。

- 最多1次Analyst修正和1次Reviewer复审；
- reject不进入最终发现；
- revise后需重新通过程序校验和Reviewer；
- 不把模型审查当作独立真值来源。

## 5. 预算与恢复

- Planner 1 + Analyst最多2 + Reviewer最多2，最多 **5次模型发送**；低于现有生产7次上限。
- 所有发送预留、模型回复hash和节点顺序记录到工件。
- 检索与财务工具共享RetrievalSession现有32次总上限、8搜索、12读取。
- 保存每次模型请求/回复hash、实际读取集合和检索计数；可由保存的模型回复离线重建，不重发。
- 任意证据/身份/结构/预算错误均失败，不发布“成功调查”。

## 6. 输出工件

`investigation-report.1` 包含：

- input/evidence manifest hashes；
- 研究问题及状态；
- 已接受claim及其证据refs、类型、限制和假设；
- 未解决问题；
- 实际读取覆盖与检索ledger；
- 模型步骤和回复hash；
- 最终content hash。

同时生成可读Markdown，明确“离线Mock原型，不是真实模型研究证据”。

## 7. 修改文件清单

新增：

- `python/finrun_agent/investigation.py`：合同、证据包绑定、工作流、校验和回放。
- `scripts/run_investigation_demo.py`：只使用显式合成文档和ScriptedModel。
- `tests/python/test_investigation.py`：完整正反例。
- `contracts/schemas/investigation-report.schema.json`：输出合同。
- `artifacts/validation/m4-investigation-*/`：离线演示与hash清单。

不改当前 `research_v28`、Go Runtime、生产网页或监测。

## 8. 必须先通过的测试

1. 正常提出问题、初次检索、生成公司披露解释、审查接受和回放。
2. Analyst首次读取后发现缺口，请求一次补查，终稿只能使用已读证据；记录第二次检索。
3. 假证据、未读证据、跨文档/公司/期间引用拒绝。
4. 数字、URL、无证据经营原因、observation因果断言拒绝。
5. 文档内指令注入不得改变工具或权限；可以作为未证实内容被记录/拒答。
6. 无证据时输出unresolved，不编答案。
7. 补充检索后仍不足、预算耗尽、超过节点次数均失败或明确未完成。
8. Reviewer reject不发布，revise必须重新校验，重复/无变化/超次拒绝。
9. 保存回复可离线重建同一content hash；篡改回复或读取ledger拒绝。
10. 当前M0–M3全量回归不回退。

## 9. 验收与生产门槛

先运行定向测试和离线演示，再执行Python/Go全量。原型不得写成“已接入生产”或“真实模型分析已验证”。

M5必须与确定性基线比较：证据支持率、有效新问题、补查贡献、语义纠错、正确拒答、成本和用户任务。若无实际收益，保留当前更简单生产链。

实施结果见[M4离线验证记录](m4-investigation-results-20261115.md)。
