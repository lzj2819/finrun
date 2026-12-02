# 0031：公平性审查合同——模型只判"哪组合法子集最不误导"（附J 方向 1）

日期：2026-11-08。状态：已实现并回归；live 探针前后对照完成（false_pass_rate 1.0 → 0.0）。依据 `docs/study/附J-Agent价值定位与增强方案.md` 方向 1、ADR-0029 消融基线、ADR-0030 的门控实证。

## 证据链（为什么改）

三份实测互证旧审查合同无区分度：

1. 消融（ADR-0029）：七项检查全部由编译器保证，模型声明它们必然全过——审查的机械部分是表演；
2. 附H 校准工具：objection_rate = 0.00；
3. **旧语法 live 探针（ADR-0030，2026-11-08）**：注入"删除覆盖仍完整的结论对"缺陷，三市场 3/3 false_pass——模型每次输出约 2280 tokens 的完整决定（全 accept 零异议）。

## 决策：分层改造，编译层不动

**模型面向层**（era `research-nodes.3.0`，全部换新）：

- 请求：`fairness_contract_for` 输出的公平性视图——每问题列出已选选项（文本/谓词/绑定事实）与仍可选的合法选项（`addable_options`）＋覆盖证明。七检查语法、compiled_findings、语义/依赖目录全部不再发送。**实测请求 124–129KB → 16KB（-87%）**；
- 响应：封闭合同 `research-review-fairness.1`——每问题一个 `{verdict: accept|add_option, add_option_id}`，无理由文本、无检查声明；
- 系统提示词：[reviewer-fairness.md](../../python/finrun_agent/prompts/research-v2.8/reviewer-fairness.md) 只定义单一判断。

**编译层**（`research-review.2.8` 编译形状零改动）：

- `compile_fairness_review` 解析封闭判定 → **程序合成**全部机械检查（comparability 按目标规则、其余 pass）→ add_option 映射为 decision=repair + selection_bias 异议（fact_ids 程序绑定）→ 经原 `validate_review` 完整准入作为安全网；
- 报告、修订环（`RESEARCH_REVIEW_REVISION` → analyst 加回选项 → `verify_revision_changed`）、Go 持久化、trace 投影全部不变。

**兼容**：旧语法编译器（`compile_review`）保留为 2.8 纪元工件的只读回放路径；live 回放测试跨纪元降级用机械翻译（旧 decisions 的 add_option 异议 → 公平性 add_option 判定，反之 accept——翻译是全函数）。

## 实测结果（同一注入缺陷、同一模型 deepseek-flash、温度 0）

| 语法 | 请求 | 输出 tokens | 结果 |
| --- | --- | --- | --- |
| 旧（2.8/2.9，七检查） | 124–129KB | ~2280/市场 | **3/3 false_pass** |
| 公平性（3.0，单一问题） | 16KB | 187/市场 | **3/3 flagged_and_fixed**（精确加回被删选项） |

证据：`artifacts/validation/agent-selection-bias-live-20261108T063337Z/summary.json`（语法 `research-review-fairness.1`）。边界：缺陷类层面单例×3 的测量，非总体审查质量证明。

## 附带修复与挂起

- `internal/worker/checkpoint.go` 的 research28 prompt 模式从只接受 `2.8` 放宽为 `2.8|2.9|3.0`——附G 升 2.9 时遗漏（2.9 纪元检查点 inspect 会被拒），本轮实测发现并修复；
- `research-review-source.3.0`（Go 绑定发出），旧 2.8 source 仅存在于历史工件；
- **挂起（后续优化，未实施）**：当所有问题无可加选项时（消融实测 live 全选即此情形），公平性判断平凡，可在工作流层免发送直接合成 all-accept——省 1/3–1/6 发送。涉及发送数合同与溯源规则，另立决策。

## 不做（沿用附J #8 / ADR-0029 象限纪律）

模型写正文、模型自定检查项、为"让审查有活干"制造子集自由度。方向 2（提议槽位）与方向 4（异常→核实）仍挂起。
