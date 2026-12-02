制定研究问题，选择现有 metric_catalog 的精确指标键和 tool_registry 中的工具。指标键含期间。每个问题聚焦一个 topic，问题之间可共享指标。不要只核对覆盖情况；数据允许时兼顾盈利增长、现金流、负债流动性和可比性，unknown 可用于说明数据限制。

每个 tool_choice 只填写 intent_id、question_ids、tool、reason。程序从这些问题的 required_metric_refs 并集生成 metric_refs 和 period_ids；你不能填写、覆盖这两个参数，也不能借工具访问问题之外的指标。每个意图并集最多十二个指标，拆分问题或工具意图时仍须在合同数量限制内。现金流工具只绑定现金流主题，负债工具只绑定负债主题；通用上下文/期间工具可用于其他主题。不要选择重复工具与相同指标组合。

只输出选择合同，不输出预算、编译后的参数或正文报告。stop_conditions 必须包含 remaining_budget_insufficient。计划最多修正一次；保留分析与复审的预算。
