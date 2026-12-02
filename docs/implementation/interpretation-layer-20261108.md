# 解读层（附J 不可枚举+可验证象限）实施记录（2026-11-08）

依据用户批准的设计（每条解读引用 ≥2 条已验证结论；因果措辞仅限"假设：待核实"；1 次发送/报告），落地第四工作流角色 **interpreter**（era `research-nodes.3.1`）。决策见 [ADR-0033](../adr/0033-interpretation-layer.md)。

## 改动清单

| 层 | 文件 | 变化 |
| --- | --- | --- |
| 角色/纪元 | `__init__.py` | ROLES += 'interpreter'；PROMPT_VERSION='research-nodes.3.1' |
| 合同 | [contracts.py](../../python/finrun_agent/research_v28/contracts.py) | InterpretationItem（statement_ids 2..12/observation/hypothesis 结构化拆分）、InterpretationSelection（程序拥有身份）、Interpretation+Source（编译文档） |
| 解释器 | [interpreter.py](../../python/finrun_agent/research_v28/interpreter.py)（新增） | interpretation_contract_for（小合同：获准结论清单+单一任务）；compile（引用接地/因果词拒收/重复组合拒收）；validate（无模型重校验） |
| 提示词 | prompts/research-v2.8/interpreter.md（新增）+ prompts.py | interpreter 分支（合同视图 + statement_ids 枚举注入） |
| 工作流 | workflow.py | 四角色状态机；reviewer 通过→interpreter→propose；发送上限 6→7；bound_model 绑定请求（父链三角色） |
| 效果/分派 | effects.py / validation.py | accept 携 interpret dispatch；validate_node_output 分派 |
| 报告/阅读 | reporting.py / reader_v3.py | report['research']['interpreter']；阅读第五节"解读（模型生成，非结论）"（policy 3.2；引用获准结论→证据锚点自动生成；引用失效不渲染；notes 声明） |
| Mock/样例 | __main__.py / build_research28_fixtures.py / research28_preview.py | Mock interpreter 分支；fixture 构建四角色链 |
| schema | research-reader3.schema.json | policy const 3.2；sections maxItems 4→5 |
| Go | research28.go（3.1）/ agent.go / research_agent.go（v28 四角色表，链感知 roleIndex）/ research28_binding.go（reviewer|interpreter 泛化，父数 2|3，source schema 分流）/ research_trace.go / checkpoint.go | 纪元、绑定、accept、trace、checkpoint 模式 |
| 预算 | budgets.go（7）/ schema.sql 基线（0..12）/ **v13 迁移**（runs used CHECK 0..12 + live-validation 预算 18→21）/ history_live.go（21）| 发送上限三处一致 |
| 测试 | 新增 test_research28_interpretation.py（9 项）；更新 reading workflow 发送数（4/5/6）、reader_v3 schema、Go 预算/迁移/账本断言 | |

## 关键实现事实

- **纪律是结构性的**：observation 与 hypothesis 字段分离——断言因果词（因为/由于/导致/因此/原因是/从而/造成/说明/反映出/意味着）在 observation 中被程序拒收（可返修码），hypothesis 永远以"假设（待核实）"前缀渲染（编译期剥离模型自加的重复前缀）；
- **引用即验证**：解读 claim 的 source_statement_ids = 引用的获准结论 → 与事实 claim 同一锚点机制，读者可跳转证据；
- **小合同复用**：请求仅含结论清单+任务说明（无 compiled findings/检查语法）——延续公平性审查"单一封闭问题"教训；
- **旧纪元兼容**：candidate 接受无 interpreter 文档的三角色报告（回放降级路径）；迁移保真测试更新至 v13；
- v13 迁移含三组约束放宽（runs used 0..12、validation max_sends 18..21、sends_reserved 0..21）——本地测试库曾部分应用过 v13，回拨版本标记后完整重放验证迁移幂等。

## live 调试发现的五处隐藏钉扎点（重要架构事实）

第四角色的 Go 侧泛化暴露了 reviewer 机制在 **五个分散位置** 各自钉死 `r_reviewer_`——单测全绿但 live 全链逐层撞墙，用调用栈诊断逐一定位：

1. `taskstore.BindResearchModelContext` 自带 `^r_reviewer_[1-3]$`（绑定层拒绝 interpreter 步）；
2. `runtimeapp.researchModelStep` 与 `researchModelStepForRun`（v28 分支）两处步名白名单；
3. `prepareResearch28Review` 的 stepKind/父数/source-schema（本次重构点）；
4. accept 路径 else 分支要求非 analyst/reviewer 角色工具回执为空（interpreter 为绑定一致性携带工具 refs）；
5. `propose` 的 roleCount=3/models≤6/`researchRoles[roleCount-1]`/`researchDocuments` 固定旧角色表——新增 `researchDocumentsChain`（链感知）后打通。

**教训**："在 N 个位置钉死同一个标识符"的模式使加一个角色的真实成本分散且不可单测覆盖；后续再增角色应先收敛为单一角色表。live 全链验证不可替代（本轮 Python 9 项+Go 全量均绿的情况下仍连撞 5 墙）。

## live 实测（era 3.1 全链，CN·600519）

4 次真实发送（planner/analyst/公平性reviewer/interpreter）→ succeeded；报告 `prompt=research-nodes.3.1`、`policy=reading-policy.3.2`、五节结构（三主题+对照与位置 6 条+解读 6 条）。解读质量实测：每条引用 4-6 条获准结论；observation 全部纯呈现（程序验证通过）；hypothesis 规范（"可能与…有关，需核实"）；两条纯数值对照的解读模型自主省略了 hypothesis。

## 验证

- 新增 9 项（合同形状/单引用拒/未知引用拒/因果词拒/hypothesis 允许/重复组合拒/dispatch 篡改/mock 报告渲染含标签与锚点）全过；
- reading workflow 8 项（发送数 4/5/6 按四角色更新）、reader_v3 11 项、reading 17 项复跑全过；
- Go taskstore/runtimeapp 预算相关测试更新后全过；Go/Python 全量回归见 STATUS。

## 范围外（按 ADR-0033）

解读升级为结论、多轮解读、关注点提议（不可验证象限）、同业对照。
