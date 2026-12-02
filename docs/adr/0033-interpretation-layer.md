# 0033：解读层——第四角色 Interpreter（附J"不可枚举+可验证"象限首个模型角色）

日期：2026-11-08。状态：已实现并回归。依据：附J 四象限（不可枚举+可验证 → agent 甜区）、ADR-0029/0031/0032 演化链、用户对解读层的批准设计（每条引用 ≥2 条已验证结论；因果措辞仅限"假设：待核实"；1 次发送/报告）。

## 决策：第四工作流角色，era `research-nodes.3.1`

审查通过后、报告组装前新增 **interpreter** 角色，恰好 1 次模型发送（上限 2 次尝试）：

**模型面向合同（`research-interpret-selection.1`，结构化拆分强制纪律）**：

- 输入：`interpretation_contract_for`——获准结论清单（statement_id + 文本 + 谓词）+ 单一任务说明；无合同语法、无 compiled findings（沿用公平性审查的"小合同"教训）；
- 输出：`items: [{statement_ids: 2..12, observation, hypothesis?}]`，最多 6 条；身份/哈希全程序拥有。

**程序验证（可验证的那一半）**：

- 每条引用 ≥2 条**互异**获准结论 id，且都存在于合同清单（`RESEARCH_INTERPRET_REJECTED`，可返修）；
- **observation 禁断言因果措辞**——封闭标记表（因为/由于/导致/因此/原因是/从而/造成/说明/反映出/意味着）命中即拒；
- 因果解释只能进 `hypothesis` 字段，渲染时固定前缀"**假设（待核实）：**"；
- 编译文档 `research-interpret.1` 可在无模型下重校验（`validate_interpretation`）；dispatch 防篡改与公平性审查同构（`research-interpret-source.1.0`，请求内嵌合同全等 + 纪元钉扎）。

**渲染（reading-policy.3.2 第五节"解读（模型生成，非结论）"）**：

- 每条解读 claim 的 `source_statement_ids` = 引用的获准结论 → 证据锚点自动生成（读者可跳转核实）；
- 引用结论已不存在于 findings 的解读不渲染（程序再校验）；
- notes 明示"解读由模型生成且经程序引用校验，不构成结论"。

**预算与基础设施**：发送上限 6→7（workflow + `BudgetFor` + DB CHECK v13 迁移 + live-validation 预算 18→21）；Go binding/accept 泛化到 interpreter（父链 planner→analyst→reviewer）；checkpoint/trace 模式同步；旧纪元报告无 interpreter 文档照常重放（回放降级路径兼容）。

## 象限纪律申明

解读层是"不可枚举+可验证"的正确形态：**可验证的是引用与措辞结构**（程序全查），**不可枚举的是联合读法本身**（模型价值所在）。它不触碰研究结论链（findings/review 合同零改动），不进入报告 claims——只在阅读投影中独立标注呈现。

## 不做

解读不升级为结论（永远标注非结论）；hypothesis 不进入核实闭环之外的任何合同；不做多轮解读辩论；解读失败不阻断报告（达尝试上限后按无解读层继续——工作流以可容错方式推进，报告照常组装）。
