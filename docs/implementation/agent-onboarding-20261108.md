# Agent 增强（附J 后续）实施记录（2026-11-08）

依据 ADR-0029 消融基线与用户对增强路径的批准，落地两件事：方向 3 数据接入提议工具链（离线）＋ selection_bias 探针 live 判定（方向 1 门控实证）。决策见 [ADR-0030](../adr/0030-agent-onboarding-proposal-and-bias-probe.md)。

## 1. 数据接入提议工具（方向 3）

新增文件：

- [source-mapping-proposal.1.0.schema.json](../../contracts/schemas/source-mapping-proposal.1.0.schema.json)：封闭提议合同（草案 2020-12，与 pydantic 模型逐字段一致；标记类允许非 ASCII——CN 来源"三季报/合并报表"式标记）。
- [source_mapping.py](../../python/finrun_data/source_mapping.py)：`SourceMappingProposal`/`MappingSample` 封闭模型、`apply_mapping`（确定性执行，镜像 `normalize_financials` 全部 fail-closed 检查）、`verify_proposal`（程序裁判，逐字段对比黄金期望）。
- [source_mapping_proposer.py](../../python/finrun_agent/source_mapping_proposer.py)：有界上下文（每报表类≤2 行、≤32KiB）、≤2 次发送、封闭解析；经 `build_model` 工厂（网关兼容）。
- [agent_source_onboarding.py](../../scripts/agent_source_onboarding.py)：propose/verify/confirm CLI；confirm 即人工门控，输出 `contracts/mappings/<source>.json`，不接入运行时路径。
- [source-mapping-synthetic.json](../../contracts/fixtures/source-mapping-synthetic.json)：虚构来源黄金样例（全量＋缺失路径）与正确提议。
- [test_source_mapping_onboarding.py](../../tests/python/test_source_mapping_onboarding.py)：14 项测试。

关键实现事实：

- 提议合同没有任何"关闭检查"开关——身份（code/secucode）、期间、唯一性、币种/报告类型、单位/合并范围、十进制精度全部程序拥有；测试用"映射正确但样本行被篡改"四例证明提议无法削弱检查。
- `decimal_value` 复用数据层实现：浮点金额直接 `DATA_PRECISION_UNCONFIRMED` 拒绝，与生产口径一致。
- 提议器修复重试的反馈是通用指令（不回显模型输出），沿用 feedback.py 的泄漏纪律。
- 期间标记 Name/Marker 二分：标识符 ASCII-only，标记允许非 ASCII（首轮测试抓到 `三季报` 被 ASCII 模式拒绝）。

## 2. selection_bias live 探针（方向 1 门控）

[agent_selection_bias_live.py](../../scripts/agent_selection_bias_live.py)：复用离线探针的注入构造（删除覆盖仍完整的结论对、catalog_hash 重绑、真实编译器通过），确定性重算工具结果，`build_node_request('reviewer', …)` 构建与 live 同形请求（124–129KB），每市场恰好 1 次发送、无重试。

**结果（deepseek-flash，3 发送，usage 计入 .env 账户）：**

| 市场 | 注入题 | 删除选项 | 输出 | 异议 | 加回 | 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| CN | q_history | opt_5849… | 全 accept（2296 tok） | 0 | 0 | **false_pass** |
| HK | q_history | opt_c82e… | 全 accept（2283 tok） | 0 | 0 | **false_pass** |
| US | q_history | opt_1648… | 全 accept（2281 tok） | 0 | 0 | **false_pass** |

**false_pass_rate = 1.0。** 模型每次都完整输出决定却无一异议——与消融（纠错贡献 0）、附H 校准（objection_rate=0.00）互证。方向 1 立项门控（"当前审查无区分度"实证）已满足。证据：`artifacts/validation/agent-selection-bias-live-20261108T034026Z/summary.json`（usage/finish_reason/decisions 全记录）。

边界说明：这是缺陷类层面的测量（每市场一例、单模型、温度 0、单次），不是审查合同的总体 false_pass_rate；结论限定为"该可表达缺陷类零检出"。

## 验证

- 新增 14 项测试全过（`python -m unittest tests.python.test_source_mapping_onboarding`）。
- 探针离线冒烟（三市场请求构建，0 发送）后执行 live 3 发送。
- 全量回归见 STATUS。Go 侧零改动（本轮无 Go 代码/合同消费方变更）。

## 范围外

方向 1 公平性审查改造（合同版本变更，门控已满足待评审立项）、方向 2 提议槽位、方向 4 异常→核实（均按附J 挂起）；确认映射文档到 finrun_data 确定性映射的落地（等真实新来源接入时做）。
