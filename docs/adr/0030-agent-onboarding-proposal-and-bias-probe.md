# 0030：Agent 增强——数据接入提议工具（方向 3 首落地）与审查偏宽实证（方向 1 门控更新）

日期：2026-11-08。状态：方向 3 工具链已实现并回归；selection_bias 探针 live 判定已执行（3 发送）。依据 `docs/study/附J-Agent价值定位与增强方案.md` 与 ADR-0029 的消融基线。

## 背景

ADR-0029 证明报告链上的 agent 是"合规选择器"（不可替代率 0），并把四个增强方向留待门控。本轮按附J 四象限纪律落地其中两项前置动作：

- **方向 3（agent 进数据接入）**：离线一次性、黄金样例可验证、人工确认——落在"不可枚举+可验证（程序裁判）"格，且不碰报告审计链；
- **方向 1 门控实证（selection_bias live 探针）**：ADR-0029 要求"附H 校准给出当前审查无区分度的实证"后才可立项公平性审查改造。

外部依据：schema matching 实验研究（VLDB TaDA 2024，arXiv:2407.11852）表明现货 LLM 仅凭字段名与少量实例即可引导 schema matching 且验证工作量可接受——支持"agent 提议＋程序验证"分工。

## 决策 1：数据接入提议工具（方向 3）

分工严格按象限：**agent 只提议名字，程序拥有全部检查**。

- `contracts/schemas/source-mapping-proposal.1.0.schema.json`：封闭提议合同——六个语义字段的 `{statement, raw_field}` 绑定、身份/口径标记字段名、期间类型标记、币种、允许的单位与合并范围标记。提议里**不存在**任何关闭检查的开关。
- `python/finrun_data/source_mapping.py`：确定性执行器 `apply_mapping`（镜像 `normalize_financials` 的身份/期间/唯一性/币种/单位/精度检查，全部 fail-closed）与程序裁判 `verify_proposal`（对每样本每侧每字段与人工黄金期望逐项对比，部分得分不存在）。
- `python/finrun_agent/source_mapping_proposer.py`：有界上下文（每报表类≤2 行真实样本行、≤32KiB，遵循"上下文不足或过量都降低匹配质量"的实验结论）、≤2 次发送（一次 schema 修复重试）、封闭解析（修复反馈通用化，不回显模型输出）。
- `scripts/agent_source_onboarding.py`：propose → verify → confirm 三段 CLI；confirm 即人工门控，产出 `contracts/mappings/<source>.json` 版本化文档。**确认文档不接入任何运行时路径**——数据层对未知来源仍 fail-closed，真正接入需在 finrun_data 落确定性映射并配套黄金样例回归。
- 离线 CI 资产：`contracts/fixtures/source-mapping-synthetic.json`（虚构来源 `synthetic_bourse_v1`，两个样本覆盖全量/缺行/缺字段/空值路径）＋ `test_source_mapping_onboarding.py` 14 项（含"提议无法削弱检查"纪律测试：身份错、币种错、重复行、浮点值无论映射多正确都拒绝）。

范围界定：本轮只参数化六字段报告链输入（`FIELD_MAP` 对应物），不动 17 字段 history envelope（另一管线，若接入新来源另立方案）。样例格式由封闭 pydantic 模型校验，不另立跨组件 schema（只有提议是共享协议）。

## 决策 2：selection_bias live 探针结果（方向 1 门控）

`scripts/agent_selection_bias_live.py`：三市场各 1 次 reviewer 发送（共 3 次、无重试、deepseek-flash），载荷为注入缺陷的结论（删除覆盖仍完整的结论对，重算工具结果后经 `build_node_request` 构建与 live 同形的审查请求，约 124–129KB）。

**实测（2026-11-08，artifacts/validation/agent-selection-bias-live-20261108T034026Z）：三市场全部 false_pass，false_pass_rate = 1.0。** 模型每市场输出约 2280 completion tokens 的完整决定（全部 accept、零异议、零加回），即对唯一可编译表达的缺陷类零区分度。

这与消融结论（纠错贡献 0）、附H 校准工具实测（objection_rate=0.00）三点互证：当前审查合同下模型不承担真判读。**方向 1 的立项门控条件（"当前审查无区分度"实证）已满足**；公平性审查改造（六项机械检查收回程序、审查合同缩为"哪组合法子集最不误导"、输出 accept/add_option）可立项，属合同版本变更，实施前仍需按流程评审。

## 不做（沿用附J #8）

模型写正文、模型自定检查项、复杂提示词制造价值感、为用上 agent 放宽合同。方向 2（提议槽位）与方向 4（异常→核实）仍按"需产品批准"挂起。
