# 0013：Planner 使用快照专门化引用合同与原生预检

日期：2026-10-23。状态：用户批准按详细方案实施，采用独立 2.4；真实模型和正式默认切换仍需后续验收。

2.3 的六份真实 Planner 回复在 143 个位置使用无期间指标名，原 schema 仅约束字符串长度。工具名称、完整引用及隐含主题规则混在上下文中；旧编译错误被适配层统一改写为 /tool_choices，丢掉实际位置和合法选项。原 mock 直接复制合法键，未覆盖这种返修失败。

新增 research_v24、research-nodes.2.4、节点/效应/报告合同及 Worker protocol 10，不改变已受验 research_v23、旧镜像或账本。FINRUN_RESEARCH_V24_ENABLED 默认关闭；2.4 真实派发在新批准绑定前明确拒绝。

保留完整 YYYY-MM-DD:metric_id，不引入新短 ID。仅在 2.4 定义 FinancialMetricRef；静态 schema 约束格式和唯一性，构建 Planner 请求时使用当前冻结目录的完整 enum。保留程序目录成员校验及原财务可比政策，不依赖 JSON 输出模式替代业务校验。静态及有效 schema_hash 与快照绑定分别记录。

诊断使用单独的 PlanDraft 做结构检查；其宽松字符串不代表准入。原生预检收集逐引用格式/成员、重复、主题/指标范围、问题关联和停止条件的独立错误。合法引用之前不推断比较或批次，诊断标记 blocked；全部通过后才能建立严格 PlanSelection 和确定性工具批次。

专业工具能力明确提供 supported_topics/supported_metric_ids。工具候选反馈指向 /tool_choices/{i}/tool，并用 related_path 指出关联主题/指标；不能把工具名称提供为指标字段的合法值。推荐通用工具是合法选项，不是自动替换原工具、利润口径或期间。

完整诊断按内容 hash 保留，模型页继续最多 32 项/16 KiB；选项截断有总数，issue_counts 显示未完全列出的错误类别。返修增加有正式合同的安全上一稿视图与 source_model_ref；未知值和任意模型 ID 不回显，重复/未知问题链接保持 unresolved，不猜测映射。

同预算的反馈驱动测试必须满足：正确路径、合法候选、安全上稿和实际源工件引用存在时才修正；丢失反馈时继续失败。真实失败原文保留为回归，另有受控正常/返修/暂停/未知结果及完整报告验证。mock 只能证明工程合同，不能证明真实模型质量。

六发送/600 秒、Planner 两次、Analyst/Reviewer 各三次、结果未知不重发、原币/严格 unknown/禁止假设保持；财务工具与旧版本 Python 不做全局修改。完整结果见 docs/implementation/agent-planner-remediation-results-20261023.md。


## 2026-10-24真实验收补充

用户已授权默认切换与真实验证。独立2.4三市场真实验收中Planner均首次通过，12工具批完成；Analyst九原回复因目标/断言覆盖和状态不符被拒绝，三run均失败，无Reviewer和最终报告。原始失败与额度保留，尚未满足完整质量发布门槛，未切默认。详细证据与后续逐问题合法选项/精确覆盖反馈/Analyst安全上稿建议见docs/implementation/agent-planner-live-results-20261024.md。此为结果追加，未改本ADR既有决定或2.4冻结合同。
