# 报告生成设计优化：新对话交接

交接日期：2026-10-25。工作区：`E:\pythonproject\金融agent实习项目`。配套启动提示词：[report-generation-prompt-20261025.md](report-generation-prompt-20261025.md)。

## 1. 下一对话的任务及授权边界

用户希望继续优化**报告生成部分的设计**。当前2.7已完成真实模型验收并成为默认完整流程，下一轮应关注报告的信息价值、组织、表达、证据阅读及输出一致性。

第一阶段应读取本交接、必要源码和实际报告，向用户确认尚未决定的报告目标，再提交具体设计和执行计划。当前请求不等于批准某种新报告结构、模型职责变化、新数据来源、实现、部署或新增真实验收额度。本文的候选方向也不是用户批准。

新对话不要从头重做历史数据层接入、重复询问已明确的财务政策、自动关闭已上线的2.7，或将优化范围自行限制为网页配色。对设计相关的未决选择应提问；与问题无关的常规只读核对可自主继续。

## 2. 必读顺序和状态依据

先按顺序阅读：

1. 根目录 `AGENTS.md`：仓库、测试、保密和沟通规则。
2. 本文及配套启动提示词。
3. `docs/STATUS.md` 最后关于2026-10-25的状态；历史条目中的“默认关闭/待批准”不再代表现状。
4. `docs/implementation/agent-envelope-live-results-20261025.md`：真实验收、默认切换、升级缺口及最终修复。
5. `docs/adr/0012-structured-research-compilation.md`、`0015-grounded-review-and-semantic-revision.md`、`0016-program-owned-review-envelope.md`：结构化结论、审查和程序绑定的已批准边界。
6. 三份实际报告及第4节源码。先看样例再下设计结论。

按需阅读：`docs/PRD.md`（注意首页的后续范围调整）、`docs/implementation/history-primary-integration.md`、`history-data.md`（数据和财务口径）、`agent-envelope-remediation-results-20261024.md`（离线/受控验证）、`agent-engineering-execution-plan-20261022.md`、`docs/VALIDATION.md`、根 `task_plan.md`/`progress.md`/`findings.md`。后者保留大量历史记录，不必把所有旧错误当作当前缺陷。

本轮交接有独立可核对基线：`docs/evidence/report-design-handoff-20261025T092829Z-6a3cea.json`，含实际报告统计、关键源码/样例hash和本次只读运行观察。2026-10-25 17:26左右（北京时间）核对：三主容器运行、网页健康、schema10、2.7生产开关开启、真实模型模式、非隔离验收模式，零排队/启用订阅/未完成监测检查。此为该时点观察，新对话不要把它当作永久状态。

已部署版本：

| 项目 | 当前值 |
| --- | --- |
| 本机网页 | `http://127.0.0.1:8080/` |
| 默认工作流 / 提示词 | `finrun-research-agent.2.7` / `research-nodes.2.7` |
| Worker / 最终报告 | protocol13 / `history-report.2.7` |
| 模型 | `deepseek-flash`，真实模式 |
| 生产数据库 | schema10，`app.research_model_contexts`已存在 |
| Agent镜像 | `sha256:bcf6d732feb4b0b29c44caac700a484e56809df9ef8aeb08e9ea87c096c21033` |
| Runtime镜像 | `sha256:b9b3782edeac5a644f9aebc58274bf1cf26558ba1239d79a06e05cd5e64dbca2` |

最终切换/后验：`docs/evidence/agent-a27-cutover-20261025T072617Z-1afa83.json`、`agent-a27-post-cutover-20261025T072723Z-6fe1df.json`。综合证据索引：`agent-a27-live-delivery-20261025T073113Z-0df6ae.json`。

## 3. 真实报告样例及已观察的问题

目录：`artifacts/validation/agent-a27-live-20261025T071316Z-b61cf3/`。

| 样例 | Markdown / JSON | 行数 / 字符数 | 原子结论 | 待核实条目 / 不同文本 |
| --- | --- | --- | --- | --- |
| 沪深：贵州茅台 | `CN-report.markdown` / `CN-report.json` | 417 / 34507 | 64 | 8 / 1 |
| 港股：腾讯 | `HK-report.markdown` / `HK-report.json` | 358 / 27531 | 37 | 7 / 3 |
| 美股：Apple | `US-report.markdown` / `US-report.json` | 379 / 30188 | 47 | 7 / 3 |

均为真实模型处理已冻结财务数据后的正式验收报告，各12期、240个指标单元；在独立验收库执行，未导入或替换生产身份A已有报告。不要仅打开主网页旧报告就判断2.7正文内容。JSON包含presentation、完整research、evidence和metadata，设计时应结合Markdown和源码核对。

三市场均通过，实际3run/11发送（CN4、HK3、US4）。只读审计：该目录下 `offline-audit-20261025T071700Z-f3446e.json`，核对请求、原回复、程序信封和JSON/Markdown精确重建。这证明本次链路与合同通过，不能自动等同于报告阅读质量已理想。

以下为**实际代码/样例观察**，不代表用户已批准整改方向：

| 观察 | 具体依据 | 下一设计需解决的问题 |
| --- | --- | --- |
| 正文按主题逐条列原子结论 | `markdown_content`直接循环theme.statement_ids，网页同样逐条渲染 | 如何让读者先看到重点，再按需展开完整分析？ |
| 没有独立的“关键发现”汇总对象 | `presentation`当前只有themes、question_results、coverage；CN样例主题先是负债，再现金流、盈利 | 摘要需要哪些信息，谁决定排序，如何证明摘要没有遗漏重要局限？ |
| 跨期句主要说明高/低/相等 | `render_statement(period_*)`通常不显示两个期间各自数值，反复加“不据此推断经营原因或风险变化” | 如何直接展示比较值/期间/差异，同时保持原比较政策？ |
| 缺失/不可比条目和限制语句重复 | CN有12条missing_dependency、9条comparison_unavailable；连续多条债务unknown | 能否聚合展示而保留每期原因、引用及内部完整覆盖？ |
| 待核实文字缺少区分度 | CN八条显示文字相同；`VerificationRequest`实际仍有question_id/scope_id/fact_ids | 如何把缺什么、涉及哪些指标/期间、影响哪个结论表达清楚？ |
| 正文含技术单位/标识 | 样例有`ratio CNY`、`native_currency_unit`、原始reason code；Markdown有快照hash及大量事实引用 | 哪些应转换成人类可读形式、哪些进证据附录？百分比/亿元/倍数格式如何保留原值？ |
| 网页证据入口展示有限 | `renderStructuredResearchReport`的结论折叠项当前主要展示metric_ref和formula_id；JSON有更多facts/evidence | 如何让读者快速核对数值、来源、公式和可比性，避免证据停留在ID层？ |
| 主报告与审计资料层次混在一起 | Markdown固定接续问题覆盖、原子事实、完整M2/TTM表、四规则 | 正文、数据表和可追踪附录应如何分层，网页与导出如何一致？ |

不要把“没有现成叙事摘要”错误地归因于模型完全没有参与研究：模型已负责规划问题、工具选择、选取分析原子和审查。问题主要是如何将已验证内容编排为有用的报告，以及现有分析选项是否足以表达用户想要的解释。

## 4. 报告生成链路与源码导航

当前主线：

```text
冻结历史财务输入 / M2、TTM等确定性计算
 → Planner选问题和工具
 → 固定工具回执与证据
 → Analyst选择主题、合法option_id、待核实请求
 → compiler重建facts/statements/覆盖状态
 → rendering生成精确正文
 → Reviewer只输出decisions及结构化异议
 → Go派发上下文绑定 + 程序编译Review身份/hash/status
 → candidate再次核对文档/工具/来源，生成同源presentation和Markdown
 → Go候选暂存/正式发布
 → 网页只展示获准内容
```

| 文件 | 重点 |
| --- | --- |
| `python/finrun_agent/research_v27/contracts.py` | PlanSelection、AnalysisSelection、CompiledFindings、ReviewSelection/Review/ReviewSource；字段和容量边界 |
| `catalog.py` | 程序事实、scope、合法选项和逐问题回答合同；五类goal：值、符号、跨期排序、可用性、定义 |
| `compiler.py` | 选择→精确结论、待核实文本、逐问题覆盖；区分分析遗漏与数据局限 |
| `semantics.py` | 指标语义/公式、可比性和metric binding；金额/日期等不可交由自由文本捏造 |
| `rendering.py` | 指标/主题标签、render_statement、markdown_content；当前机械表达的直接入口 |
| `reporting.py` | candidate；完整presentation、quality、JSON/Markdown和附录；Review必须pass |
| `prompts.py`、`prompts/research-v2.7/*.md` | 实际输入、动态schema、修正反馈和安全上稿；不能只改提示词而忽略合同 |
| `reviewer.py`、`effects.py`、`workflow.py` | 审查适用性/异议、程序信封、有限返修、无变化停止及最终候选 |
| `internal/runtimeapp/research_agent.go` | 完成操作/父工件/工具来源验证、候选校验与正式报告暂存 |
| `internal/runtimeapp/research27_binding.go` | 派发时完整请求和父稿ref持久绑定、接收原operation来源 |
| `internal/runtimeapp/history_research_api.go` | 研究详情与报告导出、旧版本兼容 |
| `internal/runtimeapp/web/history-research.js` | renderHistoryResearch、renderStructuredResearchReport；正文、覆盖、四规则、M2/TTM表和下载 |
| `internal/runtimeapp/web/history.js`、`primary.js`、`style.css` | 历史数据标签、三页面导航及样式，按设计范围再读 |
| `contracts/schemas/research-node-2.7.schema.json`、`research-effect-request-2.7.schema.json`、`research-review-dispatch-2.7.schema.json` | 共享合同；不存在`web/history-report.js`，不要沿用猜测路径 |

## 5. 已明确决策：沿用，不重复询问

- 沪深、港股、美股非金融企业走完整报告；金融股先仅展示，不自动放开行业资格。
- 先仅用现有财务数据改进分析和报告，不默认增加新闻、公告文本、行业资料、估值或价格等来源。
- 只展示事实、基于证据的解释及中性待核实问题；禁止假设、无证据经营原因、投资建议。程序规则不能由模型观点触发或解除。
- 原币、不自动换汇；金额/单位、期间/财年、M2/TTM/同比及映射沿用已批准严格政策；缺失保留unknown，不补零、不猜口径。
- 模型选择结构化结论，程序生成财务正文；ReviewSelection只由模型写decisions。身份、父稿/hash、总体status和完整来源由程序生成并验证，不能退回让模型抄长hash或自由生成完整报告。
- 目前最多8个展示主题、96事实、192原子结论、200审查目标；超限要明确处理，不能截掉结论或证据伪装成完整。
- 逐题覆盖需区分已分析、真实数据阻断和遗漏；表格列出值不能冒充已完成分析，局限也不能被当作待补造事实。
- Reviewer异议必须定位并给合法动作；返修语义不变或未执行指定动作即停止，不自动通过，不加仲裁节点绕过。
- 同一每run最多6次发送、600活动秒，失败也计数，未知结果不重发。节点尝试上限Planner2、Analyst3、Reviewer3，共享修正3；请求512KiB、响应2MiB、效应16/32MiB、安全上稿24KiB；输出配置上限393216tokens。不是每条通道各有6次额度。
- 先单工作流工程能力，再考虑两个专业子Agent同预算对照。新报告设计不默认增加Writer或多Agent框架。
- 已发布报告和旧证据保留，旧pins恢复/查看不能被新设计覆盖。展示层压缩不能修改原始事实、程序规则或签名对象。

如用户明确提出改变上述某一政策，应只针对该变化确认新边界，并记录批准；不要借设计优化默默扩大范围。

## 6. 尚未决定：请在新对话优先澄清

建议先问不超过3组、直接影响设计的问题：

1. **读者与价值**：主要供本人研究、面试展示还是其他读者？最想改善的是重点归纳、财务解释深度、阅读体验还是证据核对？
2. **信息量**：期望先看短摘要再展开，还是完整分析为主？希望正文大致多长，哪些章节不可缺？
3. **输出范围**：本次优先网页正文、Markdown导出还是两者同步？是否仅重排既有结论，还是希望讨论新增可验证的组合分析表达？

后续按设计需要再确认图表、跨指标组合结论、重要性排序标准、金额/比率格式等。上述均不是用户已选择的答案。已知“先设计、方案未批准不实施”，无需再把“立即改代码”作为默认选项。

## 7. 候选方向与应交付的方案

候选方向（**未批准**）：先摘要/主要变化/数据局限，再展开主题与证据；按问题聚合重复unknown；待核实项关联具体字段与期间；比较展示两端值；数值/单位人类可读格式；事实附录与主体分层。是否采用由用户目标和证据约束决定。

如果只是格式化展示，分析如何不改动已验证底层事实；如果新增摘要关系、组合论据或结论，说明怎样进入编译/审查合同。不能将多个获准原子随意拼成新的因果结论。不要只给页面布局，也不要先决定新增一次模型调用。

设计交付至少包括：

1. 基于三份真实样例的问题/根因表，区分分析能力、结论组织、文字、前端和导出层。
2. 用户确认的目标与非目标；两种可行方案及推荐、取舍与尚需决策之处。
3. 一份用既有样例重组的报告示意（标明设计示例，不假称新真实报告），摘要→主题→局限→证据/附录的阅读路径。
4. 新内容/展示合同示例、字段归属、选择和推导规则、引用/审查方式；JSON/Markdown/网页如何一致。
5. Planner、Analyst、Reviewer、程序渲染职责及费用影响；尽量在原预算内，不先假设添加Writer。
6. 版本化与兼容方案：保留2.7可重建源/镜像/旧报告；评估展示版本还是模型合同变化，不预设版本号或直接改冻结目录。
7. 风险及回归：unknown/不可比/负数/零分母、长报告/超限、摘要遗漏、重复证据、错误单位或期间、旧版本、暂停恢复与跨父稿；不只测试模板字符串。
8. 分阶段执行计划与验收标准；方案提交用户确认后再实施。

## 8. 额度、保密、运行和验证注意

本轮scope `agent-a27-live-20261025` 已用完三个run，实际11发送，余7不是新设计的可用额度。之前2.1—2.6也不能复用。设计阶段不创建研究/监测任务，不调用真实模型；也不能以生产普通任务作为绕过验收额度的测试入口。后续如需新版真实验收，要先完成可审阅新载荷/版本和独立保护，再申请明确新额度。此前默认切换授权已经执行完毕，不等于新方案可自动部署。

现行生产是真实模型模式，网页“新建研究”会实际发送。读取既有本地报告不需要调用模型，不要为了了解报告重新跑三市场。不要执行 `run_research*_live.py`、创建任务、强刷来源或重跑部署脚本作为读文档动作。

设计阶段不需要读取密钥。`.env`、私有`.cache/history-services.json`、live账本配置、数据库dump及配置备份不能输出、复制进公开文档或发送到外部服务；不递归遍历`.cache`。若要探查运行，只取必要白名单元数据。身份隔离沿用原规则，不重新映射用户口令或报告owner。

当前服务由 `scripts/history_services.py` 和其私有配置管理，不能仅按通用S7示例启动另一套服务抢8080。保留旧Runtime/卷/备份；新DDL必须走新的迁移版本，不能把DDL塞进已执行过的基础版本。本轮曾真实遇到schema9跳过基础DDL而缺表，已修为独立version10。

本地样例和源码可离线阅读。若新对话发现Docker或网页停止，先记录“运行状态未复验”，不必为设计任务自行重启或部署；`/healthz`中的stage标签也不等同于工作流版本，版本以pins/部署记录和实际报告metadata核对。

测试参考：`tests/python/test_research_envelope*.py`（绑定/选择/恢复）、`test_research_reviewer*.py`（审查/覆盖/返修）、`test_research_structured*.py`（正文/合同），以及实际相关Go测试。`scripts/measure_research27_capacity.py`、`check_research_acceptance.py`、`audit_research27_live.py`记录既有验证方法，但不要把旧脚本不加修改当作新方案验收。当前证据：主机330、固定Linux268；最终Go build/vet/test通过；真实PG170pass/16明确opt-in skip。分清主机、容器受控、真实供应商和当前服务验证，不合并重复计数。

每阶段向根计划/进度/发现和相应STATUS/VALIDATION追加记录，不覆盖旧失败、已发布报告、样例或索引。历史索引的日志/文档hash是当时快照，后续追加会自然不同，不能重写旧索引“修正”差异。本交接本身没有修改报告生成实现、生产配置或调用额度。
