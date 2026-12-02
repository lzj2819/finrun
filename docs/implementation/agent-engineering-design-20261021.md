# Agent 工程优化方案：现有数据、受控协作与可观测性

日期：2026-10-21，Asia/Shanghai。状态：调研和方案完成，尚未批准或实施方案中的代码/依赖变更。所有架构、工具和预算分配为建议，不将推荐视为实施许可。

## 1. 用户已明确的目标

- 第一优先级是 Agent 工程：自主规划、工具调用、协作与可观测性。
- 只用现有财务数据改进分析和报告，不扩展公告、新闻、行业资料或同业数据源。
- 优先控制成本，在既有每 run 最多 6 次模型发送、10 分钟活动预算内改进；不自动增加预算。
- 保持三市场非金融研究、金融/资格未知仅展示、原币、M2/TTM/同比与严格 unknown 政策。新公式不因新增工具而自动获批。

## 2. 源码现状与缺口

`python/finrun_agent/history_workflow.py` 中，逻辑阶段为 fetch→metrics→decision→tool/decision→explain→propose；实际 StateGraph 是 gate/effect 循环。最多两轮决策，两种补充工具。`registered_tools` 只注册现金流、负债工具。请求 max_tokens=4096、temperature=0、thinking disabled、128KiB 请求上限是当前配置，不证明推理充分或结果确定。

`python/finrun_agent/history_reports.py` 的 build_evidence 创建数值证据；validate_claims 只接受 1–12 条已有 subject、精确 value/direction/evidence_ids，hypotheses 必须空数组。反馈里仍出现最多三条 hypotheses 的宽泛描述，与实际禁止假设不一致，改版时需统一。

`python/finrun_tools/history.py` 的现金流补充目前主要计算最新期经营净现金流减合并净利润；负债补充主要列示最新期负债、借款、资金字段。因此当前系统更接近可靠的数值观察选择器，尚缺可审阅的任务计划、按问题选择期间的工具、专业分析协作合同和语义审查记录。

已有 Go 预算/幂等/操作账本、同步 PostgreSQL checkpoint、固定禁网工具、冻结输入、候选校验与正式发布应继续复用。规划与专业节点不能另建一套任务调度或绕过 Go 发送模型请求。

## 3. 推荐架构

继续使用已有 LangGraph；先不叠加 CrewAI、Microsoft Agent Framework 或整套金融 Agent 应用。现有依赖已经锁定 LangGraph/Pydantic/OpenAI SDK，不因查询到新文档而隐式升级。官方 LangGraph 支持确定性节点与模型节点混合，也支持专业子图；少数工具的简单任务适合单 Agent。[架构文档](https://docs.langchain.com/oss/python/langgraph/workflows-agents)、[子 Agent](https://docs.langchain.com/oss/python/langchain/multi-agent/subagents)、[子图](https://docs.langchain.com/oss/python/langgraph/use-subgraphs)。

```mermaid
flowchart TD
    G[Go：权限、全局预算与副作用许可] --> F[冻结财务输入与确定性指标]
    F --> P[Planner：问题清单、工具计划、停止条件]
    P --> T[Go 派发固定禁网工具]
    T --> A[标准：一个分析节点]
    T -.受控实验.-> S[协作：最多两个专业子图，先串行]
    A --> C[证据与逻辑审查]
    S --> C
    C --> W[结构化报告组织]
    W --> V[程序重算、引用检查、候选校验]
    V --> R[Go 正式发布]
```

注意：不同提示词的顺序调用不自动等于有自主协作能力的多 Agent。专业子图要有独立任务、限定证据、工具权限、产出合同、失败状态和合并策略。第一版仅分配互补的现金流质量与负债流动性任务，不能让多个角色重复点评全部指标或投票决定财务事实。

先串行可复用现有执行位和许可生命周期；并行需额外处理 sibling step 许可、预算抢占、取消传播、checkpoint namespace 和父任务完成条件，不是简单打开 parallel tool calls。子图检查点持久化不取代 Go 的任务与发布账本。

## 4. 调用预算：分别比较两种配置

| 配置 | 规划/选工具 | 分析 | 审查 | 组织报告 | 保留纠错 | 最大模型发送 |
| --- | --- | --- | --- | --- | --- | --- |
| 标准基线 | 1 | 1 个综合分析 | 1 | 1 | 最多 2 | 6 |
| 协作实验 | 1 | 2 个专业分析，各 1 次 | 1 | 1 | 最多 1 | 6 |

这是调用槽位设计，不是实测费用或时延保证。固定程序计算不消耗模型发送槽，但计入工具/活动时间预算。Planner 一次结构化返回工具意图；程序执行后交给分析节点，第一版不允许各子 Agent 各自展开无限工具循环。进一步模型规划、补充取证或反复分析同样扣全局余额；必须明确放弃其他可选节点，不能超过六次。

协作版若需要第二次修正，终止并保留诊断，不暗增调用。所有调用、失败、修正、回复未知都通过 Go 记账；不复制第三方 SDK 自动重试。主流程在缺少发布/校验所需预算或剩余活动时间时提前降级/停止。10 分钟预算口径沿用现有累计活动时间，不把排队时长伪装成活动耗时。

是否保留协作版，由相同冻结输入、相同总预算下的评测决定。协作效果没有可靠改善时，默认使用标准版。不能根据角色数量或文字篇幅判断更好。

## 5. 工具：按分析任务组织，全部使用冻结数据

| 工具建议 | 输入重点 | 返回内容 | 复用/新增 |
| --- | --- | --- | --- |
| financial_context | period_ids、field_ids | 证券、财年、币种、可比性、缺失依赖与证据引用 | 从现有 plan/evidence 投影，非重新取数 |
| compare_period_metrics | 已冻结期间、已有指标 ID | 逐期值、现有同比/TTM、可比较状态 | 复用 M2/TTM；新变动公式另行确认 |
| analyze_cashflow_quality | 目标期间、问题、证据 ID | 已有现金流/利润关系及证据不足项 | 扩展现有现金流工具的期间选择 |
| analyze_debt_liquidity | 目标期间、问题、证据 ID | 已有债务类别、资金、流动比率，列明不可比 | 扩展现有负债工具，不合并不等价字段 |
| validate_research_claims | 结构化陈述、证据引用 | 数值、单位、期间、来源绑定等错误 | 复用/扩展现有发布前验证，不交给模型作最终裁决 |

Owner、run、snapshot_hash、允许镜像与工具入口由 Go 绑定，不由模型自由传递。工具参数使用 JSON Schema 的枚举和上限；period_ids 只能来自本次冻结期间，问题不能变成任意 Python、SQL、Shell 或 URL。输出统一包含 tool_result_ref、input_hash、data_state、definition_id 和 evidence_refs；大量原始响应留在工件库，返回模型的是紧凑、可查证的结果。

本轮建议不增加联网工具、通用浏览器、MCP 平台或自由代码执行。MCP 是可选接入协议，不是多 Agent 必需品；当前固定工具通过现有 Go 接口已经能够工作。第三方工具若直接联网或自行调模型，需要适配边界，不能直接注册绕过 Runtime。[工具设计参考](https://www.anthropic.com/engineering/writing-tools-for-agents)。

## 6. 提示词与协作合同

将硬编码长提示词拆成可版本化的公共约束、节点指令、工具描述、输出 schema、错误修正五部分。每个节点只接收它需要的证据。Planner 得到覆盖/异常摘要，分析节点按期和指标读取结果，Reviewer 得到陈述与对应证据，Writer 得到通过审查的发现与待核实问题。无需每个节点塞入全部历史对话和全表。

建议文件结构：`prompts/{base,planner,analyst,cashflow,debt,reviewer,writer,repair}.md`，`models/research.py`，`tools/registry.py`，`graphs/research.py`、`graphs/specialists.py`。它们是拟议路径，尚未创建实现。

Planner 输出 ResearchPlan：questions、tool_intents、required_evidence、stop_conditions、budget_allocation。专业节点输出 Finding：claim_id、kind、metric_refs、evidence_refs、interpretation、limitations、followup_questions。Reviewer 输出问题清单和处理建议，而非重新写一篇长报告。Writer 只能组织获准内容，不能重新造数字。

公共提示词草案（本方案自拟）：

```text
研究对象、实际财年、币种和输入版本以本次冻结数据为准。
只使用提供的固定工具和证据；不根据模型记忆补充公司事实或金额。
先列出可回答的问题和缺失依赖，选择必要工具，满足停止条件后结束。
每条事实与数值引用已有 metric_ref / evidence_ref。
区分数值事实、会计关系解释和待验证假设；相关关系不得写成已证实原因。
缺失或不可比内容说明无法判断，并提出验证所需资料。
不输出交易建议；只返回当前节点约定的 JSON schema。
```

再加两类 few-shot：完整且可比较的正例，以及收入下降/应收上升但不能据此认定“客户回款恶化导致收入下降”的反例。例子须为明确合成数据，不能伪装为真实公司。

JSON 合法不等于业务正确，temperature=0 也不保证一致性。沿用 Pydantic/schema、数字引用和程序重算；DeepSeek JSON Output 官方文档亦提示截断/空内容等情况，需要处理，不以 API 模式代替验证。[DeepSeek JSON 文档](https://api-docs.deepseek.com/guides/json_mode/)。

只用现有 17 字段时，通常只能回答“发生了什么变化”“指标关系是什么”“还缺什么证据”。产品结构、订单、管理层经营原因等不能在无资料时生成事实结论。可以保留待验证假设，但必须与事实分区且不得推进四条确定性监测规则或制造风险解除。

## 7. 报告合同与验收

新增版本化 research-report/claims 合同，保留旧报告原文和旧工作流重放能力。建议报告分为：结论摘要、数据覆盖、盈利与增长、现金流、债务流动性、跨期变化、反证/限制、待核实清单、指标附录和引用。数值由 metric_ref 解析后程序插入/渲染，模型不在任意自由文本中独立复制金额。v1 的 hypotheses=[] 不能仅靠改提示词放开。

三层验证要分开标注：

1. 程序可严格核验数值、单位、币种、期间、公式与证据绑定。
2. 引用存在及能定位，只能证明对应证据可读；还需判断证据是否支持所述内容。
3. LLM Reviewer 提供语义审查线索，不是事实审计或因果证明，也不是有两个模型同意就真实。

建议先建至少 24 个固定案例：三市场/财年差异、缺失、负分母、利润变号、旧港股收入定义、年度累计与 TTM、工具参数越权、假引用、注入式来源文本、预算耗尽、超时未知、暂停恢复和取消。数值/身份/期间/归属等硬约束要求零错误；解释质量、证据支持、有效工具调用、重复调用、成本、延迟分别统计。按公司/期间分开发示例和保留测试集。

先跑无需模型的合同/工具/故障测试，再用固定输入比较当前版、标准版、协作版。模型评审结合人工抽查；小样本只能说明该样本范围，不承诺普遍提升。新增真实 DeepSeek 验收需另列样本、目的地、字段与总预算；原 3run/18 次额度不能重复使用。

## 8. 可观测性与记忆

先增强现有 Go events/checkpoints：run/attempt/step、prompt/tool/schema版本、输入/输出工件 hash、tool decision reason、调用许可与发送预留、token usage（有返回时）、duration、错误类型、review issues、repair count、停止原因。前端显示简洁步骤及证据，原始载荷留受控诊断，不展示密钥或隐藏思维链。

框架、模型、程序工具、审查各建立 span，关联同一 run；Go 是状态和预算事实来源。先做本地可读取的 trace 投影，现有三常驻服务不必立即再加全套监控平台。Langfuse 可作后续可选自托管 PoC，禁止未经确认发送数据到云追踪；其 LICENSE 区分 MIT 核心、ee 目录及第三方组件，不能简单将全仓库视为 MIT。

记忆先用当前 run 的结构化计划/发现和可追溯工件。旧报告仅作导航/对照，不当成新事实来源；跨 run 复用必须重新绑定金融快照、财年和映射版本，不能让模型总结覆盖原始证据。

## 9. 项目复用结论

| 项目 | 建议复用 | 适配或限制 |
| --- | --- | --- |
| LangGraph（已有，MIT） | StateGraph、受控子图、checkpoint | 继续使用已锁定依赖；避免子图恢复后重复副作用 |
| TradingAgents（Apache-2.0） | 基本面节点、工具白名单、专业节点交接 | 不导入交易/买卖决策、全套辩论与资料源；其提示词面向交易背景需改写 |
| FinRobot（根及 desktop 为 Apache-2.0） | 分析任务模板、数据预整理思路 | 不能直接照搬美元格式、浮点计算和项目之外的估值公式；也不引入整套 PydanticAI 应用 |
| AI Hedge Fund（MIT） | 策略/角色配置参考 | 当前 fundamental-ls 为多角色投资策略，与本项目目标不同，不列首批依赖 |
| Open Deep Research（MIT，已归档） | 研究简报、上下文压缩和结构化交接思路 | 只作参考；源码 with_retry 等必须改接 Go 全局预算，暂不需要联网研究工具 |
| Docling（代码 MIT） | 未来文档解析组件 | 本轮只用现有数据，不安装；模型权重/额外依赖需独立核查，解析输出也不能直接变成金额事实 |
| promptfoo（MIT） | 可选离线回归、模型对照和提示词测试 | 本项目预算/故障验收仍自有；评测 provider 不得绕过批准的调用清单与费用上限 |
| Langfuse（分目录许可） | 可选自托管 tracing/提示词版本 | 先增强现有账本；接入前验证脱敏、体积及服务依赖，不开启云上传 |

“可直接使用”分级：LangGraph 是现有可继续用的依赖；promptfoo 是独立评测 PoC 候选；金融项目里的节点/模板需要适配才能复用；没有一个完整金融多 Agent 仓库适合原样替换当前 Runtime。未安装或运行任何候选项目，没有声称通过 DeepSeek/Windows/Linux 兼容性验收。复制代码前按固定提交核对具体文件 LICENSE/NOTICE 和依赖，不能只凭根仓库的许可字段。

官方仓库固定提交核对：

| 仓库 | 提交 | 归档状态（查询时） | 根许可元数据 |
| --- | --- | --- | --- |
| [TauricResearch/TradingAgents](https://github.com/TauricResearch/TradingAgents/tree/e8f5503e9b86d5c2710b0c76b1f686703968c9df) | `e8f5503e9b86` | 未归档 | Apache-2.0 |
| [AI4Finance-Foundation/FinRobot](https://github.com/AI4Finance-Foundation/FinRobot/tree/2717499b8e30f242640af08c4ad9afd1113c2d45) | `2717499b8e30` | 未归档 | Apache-2.0 |
| [virattt/ai-hedge-fund](https://github.com/virattt/ai-hedge-fund/tree/4e1657ddc689e3939c481a8f0955444b10f02dc9) | `4e1657ddc689` | 未归档 | MIT |
| [langchain-ai/open_deep_research](https://github.com/langchain-ai/open_deep_research/tree/1b7d2e80db9faa586165c60e09096dbbfd483a64) | `1b7d2e80db9f` | 已归档 | MIT |
| [docling-project/docling](https://github.com/docling-project/docling/tree/dae5636510612f183fc25f9315e29eb23669cf07) | `dae563651061` | 未归档 | MIT |
| [langfuse/langfuse](https://github.com/langfuse/langfuse/tree/3c9f45d2b72bcd47ec7cd55b98b6f5c0193a0547) | `3c9f45d2b72b` | 未归档 | NOASSERTION |

源码实读：TradingAgents `tradingagents/agents/analysts/fundamentals_analyst.py`；FinRobot `finrobot_desktop/finrobot/engine/analysis/prompts.py`；Open Deep Research `src/open_deep_research/{deep_researcher,prompts}.py`；AI Hedge Fund `hedge_fund/strategies/fundamental-ls.yaml`。原始读取保存到证据文件，不据星数或第三方摘要作选型。

## 10. 分阶段实施建议（未批准）

| 阶段 | 交付 | 完成条件 |
| --- | --- | --- |
| A0 基线与合同 | 现版失败样例、研究计划/Finding/schema设计、预算分配与评测集 | 明确“自主规划”和“协作”可观察行为；用户确认新解释/假设边界 |
| A1 单 Agent 工程改进 | Planner、任务化工具、审查、提示词版本、本地trace | 六次/十分钟内完成，硬约束回归不退化，旧报告与恢复行为保持 |
| A2 受控协作实验 | 最多两个专业子图，先串行，同预算对照 | 统计质量、覆盖、工具调用、修复、成本与延迟，证明收益才作默认 |
| A3 报告与监测接入 | 新报告版本、步骤展示、限定的问题清单 | 旧报告保留，四条监测规则仍由程序控制，语义解释不静默改基准 |

下一次实施前需要确认的具体内容：是否采纳标准版优先/A2作为实验；报告能否展示明确标注的待验证假设；首批工具和允许输出的分析问题清单。实际模型验收样本及预算在实现可审阅后单独确认，不要求现在批准未知载荷。新金额公式、数据源和阈值仍不在本轮已确认范围。

## 11. 主要一手来源与证据边界

- [LangGraph 混合工作流](https://docs.langchain.com/oss/python/langgraph/workflows-agents)、[子图](https://docs.langchain.com/oss/python/langgraph/use-subgraphs)、[Persistence](https://docs.langchain.com/oss/python/langgraph/persistence)。
- [LangChain 子 Agent 适用条件](https://docs.langchain.com/oss/python/langchain/multi-agent/subagents)。
- [Anthropic 工程设计原则](https://www.anthropic.com/engineering/building-effective-agents)、[工具设计](https://www.anthropic.com/engineering/writing-tools-for-agents)、[多 Agent 研究系统](https://www.anthropic.com/engineering/multi-agent-research-system)。这是工程经验来源，不是本项目的性能证据。
- [CrewAI Flows](https://docs.crewai.com/en/concepts/flows)、[Microsoft Agent Framework](https://github.com/microsoft/agent-framework)：均可编排 Agent，已有 LangGraph 下暂不再引入。不是断言它们功能不足。
- [DeepSeek JSON Output](https://api-docs.deepseek.com/guides/json_mode/)、[官方 API 入口](https://api-docs.deepseek.com/)；模型能力和别名以后端实际响应为准。本轮无模型调用。
- [promptfoo](https://github.com/promptfoo/promptfoo)、[Langfuse LICENSE](https://github.com/langfuse/langfuse/blob/main/LICENSE)。

调研使用 agent-reach 搜索/GitHub 路由、Exa 和官方网页；初次沙箱 gh/更新检查网络失败，GitHub 经获准联网只读核对成功。没有启动/修改生产服务、安装框架或执行候选项目，也没有新增财务来源或真实模型调用。仅写研究、证据和进度文档。


## 2026-10-21 用户决定追加：实施顺序与报告边界

用户已明确确认以下设计决定；本条优先于前文同主题的可选建议和待确认状态，前文保留为调研时的历史记录：

- 采用推荐顺序：先完成单 Agent 的规划、工具、审查和追踪，再把最多两个专业子 Agent 作为相同预算下的对照实验；只有评测证明收益才默认启用。
- 报告只展示事实、有证据支持的解释及待核实问题，不输出假设。前文关于可单列待验证假设的建议未被采纳，后续提示词、Finding/报告合同、Reviewer、Writer 和回归样例均须保持这一约束；不能借解释或问题形式暗示未经证实的原因。
- 已有每 run 最多 6 次模型发送、10 分钟活动预算，以及只用现有财务数据的范围继续有效。
- 本次答复仅确认设计顺序和报告内容边界，不是启动实施或真实模型验收的授权。本次仅追加文档与决定证据，无运行代码、服务、依赖或模型调用变更。

设计阶段验证依据：本轮用户两项原文答复为“采用推荐顺序”和“只展示事实、解释及待核实问题，不输出假设”。旧调研证据及其 hash 不覆盖；新增证据记录追加前后设计文档 hash，表示不同时点的文档状态。
