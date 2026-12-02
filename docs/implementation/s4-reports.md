# S4 补充计算、证据校验与报告候选

更新：2026-10-15。本文记录本模块已实现的边界；整体 S4 状态以 [STATUS](../STATUS.md) 和真实验收记录为准。

## 数据及计算边界

两个补充工具读取与基础工具相同的冻结 Snapshot 0.1，通过 `snapshot_id` 和约束规范化 JSON 的 SHA-256 绑定身份。禁止联网、读取另一任务、接收代码或补齐缺失字段。所有金额和比例使用 Decimal；比例 32 位小数、half-even 舍入。变化与阈值计算在舍入前完成。

| 工具 | 本版本可计算 | 明确未覆盖 |
| --- | --- | --- |
| `cashflow_analysis` | 经营现金流同比、绝对变化，经营现金流/合并净利润，经营现金流与合并净利润差额 | 经营现金流入/流出明细、具体经营原因 |
| `debt_analysis` | 本期/比较期资产负债率、两期负债率之差 | 短期借款、长期借款、货币资金、偿债能力结论 |

比较期范围、单位或日期不可比时，比较分析输出 unknown，本期可计算指标保留。比较基数/分母不为正时输出 not_applicable，不能生成不适用的增长率；有可比数据时仍保留金额变化。负债率之差以比例值表示，0.1 代表 10 个百分点，不能解释成负债同比增长 10%。

`debt_analysis` 已被选择而结构字段缺失时，其质量为 partial。现金流收支明细为可选分析范围，其未覆盖本身不降为 partial。任何已执行指标 unknown 均会降为 partial；零分母这类 not_applicable 本身不会降质。

## 进程协议

入口为 `python -m finrun_tools <registered_name>`，保留一行输入、一行输出及原 0.1 外层身份字段。名称白名单为 financial_metrics、cashflow_analysis、debt_analysis、validate_report。

前三种工具 request 仍严格为 schema_version、tool_name、call_id、input_hash、snapshot，禁止附带 reason_code、股票、文件或路径参数。entrypoint 与 request.tool_name 必须相同。validate_report 为服务端固定复核工具，不向模型开放；它额外且仅允许 report_input，字段严格为 basics、supplemental、claims、metadata。返回 result.report 与 result.markdown。

基础工具原有 JSON 数字禁令保持；report_input 允许可信元数据中的整型调用计数，金融值仍只能是 decimal 字符串。未知字段、重复 JSON key、浮点数及非有限值拒绝。工具最终输出为候选，只有 Go 的发布事务能够产生正式报告。

## Python 接口与证据索引

- `build_evidence(snapshot, basics, supplemental=None)` 返回 `{snapshot_id,input_hash,subjects,hypothesis_options}`。
- `validate_claims(claims, evidence)` 返回程序标准化后的 observation/hypothesis 数组，违反规则抛 `ReportValidationError`，code 为稳定错误分类。
- `build_report(snapshot, basics, supplemental, claims, metadata)` 重新计算并逐项核对基础/补充结果，验证声明后返回候选。
- `render_markdown(report)` 生成固定段落、表格、来源、不足和复现信息，来源及模型字符串作为文本转义。

basics 是基础工具 result；supplemental 是 `{tool_name: result}`。结果必须与本次快照重新计算的 JSON 类型和值完全相同，拒绝跨任务、篡改结果和 Python bool/int 等价造成的类型混淆。

subjects ID 示例为 `current.revenue`、`revenue_yoy`、`operating_cash_flow_yoy.absolute_change`、`cashflow_analysis.cashflow_profit_gap`。每项包含 subject_id、value_decimal、direction、unit、evidence_ids；evidence_ids 始终指向 current/previous 的原始六字段。

模型声明只允许以下结构：

```json
{
  "snapshot_id": "sample.h1.001",
  "input_hash": "冻结快照的64位SHA256",
  "observations": [{
    "subject_id": "revenue_yoy",
    "value_decimal": "-0.1",
    "direction": "decrease",
    "evidence_ids": ["current.revenue", "previous.revenue"]
  }],
  "hypotheses": []
}
```

允许 1–12 个不同 observation。原始金额、一般比值的方向为 positive/negative/zero；同比、绝对变化和负债率变化为 increase/decrease/unchanged。数字按 Decimal 精确等价比较，再使用程序原值渲染。引用集合必须恰好覆盖该项计算，不能漏一端、增加无关引用或使用未知证据。

hypothesis 只允许 code、evidence_ids；条件成立时 evidence catalog 才给出可选项。现金流/利润背离、负债较高、利润变化各有一个预写条件模板，模板明确标为假设/待核实且不确认具体原因。禁止自由原因句。模型不能输出“客户拖欠货款”等被当作已知事实的经营原因，也不能自己填来源、页码或正式状态。

## 报告身份与质量

metadata 必填 run_id、model、model_mode(live/mock)、model_calls(整数 0–6；live 至少 1)、带时区 generated_at。可选 source(披露时间、查询时间、财务取数时间、最新状态、公告链接)、workflow_version、prompt_version、tool_decisions（两轮内每工具一条、停止决定一条，最多三条）。轮次及两种不同工具的上限由工作流与 Go 校验。可信服务生成这些元数据，模型不决定调用来源。密钥与请求认证信息不在此接口中。

候选固定 `status=validated_candidate`、`formal_report=false`。样例及模拟模型有明确展示标识，不能计入真实联网和真实模型验收。模型错误不得用 partial 成功来掩盖；应保留中间指标并由 Runtime 失败处理。partial 仅表示真实分析成功但选中分析范围内存在数据不足。当前模块没有监测信号基准比较，也没有自动阅读全部 PDF 附注；来源引用由冻结 source_ref 关联原始源工件，无法得到页码时不编造页码。

## 模块验证

新增 8 项补充工具测试、13 项报告测试；原 26 项财务测试和 2 项公共 Schema 测试同时通过，共 49 项。覆盖正确值、负基数、缺失值、不可比、错工具身份、额外参数、数字/方向/引用冲突、跨快照、具体原因、类型混淆、partial 与不适用、未覆盖借款资金、比较期币种未知时禁止描述为元、非正式候选及 Markdown 转义。CLI 实际子进程校验了两补充工具和固定报告复核工具。原始记录为 [s4-finance-modules-20261015.json](../../artifacts/validation/s4-finance-modules-20261015.json)。

此处是确定性模块和受控模型结构验证，不代表已真实调用 DeepSeek；真实模型验收取决于本机配置与整体 S4 验收。
