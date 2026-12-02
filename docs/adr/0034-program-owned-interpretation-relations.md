# 0034：Interpreter 使用程序拥有的关系目录

日期：2026-11-14。状态：已实施、离线回归与本地部署完成；3.2真实模型链未重新验收。施工与证据见[M0记录](../implementation/m0-interpreter-numeric-safety-20261114.md)。

## 背景

3.1允许模型自由书写 `observation`，程序只检查 statement ID、重复组合和因果措辞。实际 Tencent 报告因此把 TTM 经营现金流、TTM 合并净利润与半年累计差额混在同一句中。引用存在不能证明算术或期间关系正确。

## 决定

1. 新模型输出使用 `research-interpret-selection.2`：每项只有 `relation_id` 与可选 `hypothesis`，不能提交 statement IDs 或 observation。
2. 程序从获准 findings 构造 `research-interpret-contract.2` 关系目录：
   - `question_profile` 只组合同一问题下的程序 statement；
   - `growth_order` 仅比较同期间、同单位/币种的可用 TTM 同比事实，方向由 Decimal 原值决定。
3. 新编译文档为 `research-interpret.2`。statement IDs、observation 和 item ID 均由程序复制/分配；无模型重放重建目录，并校验选择 hash。
4. hypothesis 保持“待核实”语义，不允许数字或 URL。
5. 新任务使用 `research-nodes.3.2`，角色、workflow与7次发送预算不变。旧 `.1` 使用独立只读回放校验，不改写历史工件。
6. 报告绑定使用 run 自身冻结的 prompt pin，而非当前常量；网页对历史 `.1` 自由文本解读显示未经过3.2数值关系校验的警告。

## 后果

- 模型不能再通过自由文本引入派生数字或比较方向。
- 本阶段是正确性止损，不把封闭关系选择包装成调查型 Agent 价值；后者属于M4。
- 旧3.1报告仍可读取，但其历史自由文本不能冒称通过3.2校验。
- 3.2真实模型输出质量和完整在线任务尚需另行授权与验收。

## 验证

- Interpreter定向12/12通过；相关Python50/50通过。
- Python全量789项，1个既有依赖跳过，其余通过。
- Go全量测试、build、vet通过；新增3.1/3.2冻结pin兼容回归。
- Runtime与Agent新镜像已部署到本机8080；旧3.1报告列表/详情200，网页警告实际可见，无登录控件。
- 未提交新研究，未调用真实模型。
