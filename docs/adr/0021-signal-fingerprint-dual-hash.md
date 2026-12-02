# 0021：监测版本双指纹（signal_hash / effective_hash）

日期：2026-11-04。状态：已实现并回归；`docs/study/附B-数据层代价与演进方案.md` 第 2 节的落地。

## 背景

`effective_hash`（数据集级与指标投影级）把实现细节也算进指纹：SDK 版本（`acquisition`）、来源原始字段名（`source_field`）、科目显示名（`source_label`）、公司简称。升级 AKShare 或来源改字段名会产生新监测版本、派发一次不必要的模型分析，而财务含义完全没变。核对发现监测判重实际发生在观测工具的指标级投影（`finrun_tools/history.py observation()`），数据集级指纹影响封套身份与缓存版本。

## 决策

新增 `signal_hash` 业务信号指纹，与 `effective_hash` 并列；不改名、不删除旧字段，`effective_hash` 语义即数据指纹（审计用）。

- **观测级信号**（版本判重键，Python 计算）：`history-signal.1.0` 投影＝`rules_version + mapping_version + plan_version +` 每个投影字段的 `{value_decimal, missing_reason, currency, amount_unit, period_basis, period_start, period_end}` 与 plan 的 `{state, fiscal_year, stage, fiscal_start, fiscal_end, calendar, basis, definition, scope, standard}`。排除 `source_field`、`source_label`、`evidence_id`、`reason`、`proof`。
- **数据集级信号**（封套可选字段，Python 写入、Go `SignalHash` 重算校验，跨语言黄金样例锁定）：`mapping_version + periods[{period_end, report_type, fields[name][业务7键]}]`。

版本规则：

1. `signal_hash` 变化（或 `mapping_version`/`plan_version` 变化，它们在信号内）→ 新建版本、允许派发分析；
2. `signal_hash` 不变但 `effective_hash` 变化 → 记 `data_revision_no_signal` 事件，不新建版本、不派发分析；
3. 旧版本行（signal 为空）凭相同 `effective_hash` + 状态复用并回填 signal，升级窗口不重铸版本。

## 后果

- envelope 合同新增可选键 `signal_hash`（Go/Python 校验器均接受缺失；三个受控 fixture 已带上）；规则投影 `history-rule-projection.1.0` 新增可选 `signal_hash`。
- 迁移 v11：`history_monitor_versions.signal_hash`，旧行回退按 effective 判重。
- 数据库迁移与判重改写在 `FinishHistoryCheck`；报告链（`history_reports.py`、各 research reporting、Go 投影 marshal）同步携带 signal，发布比对保持一致。
- 明确不做：不放宽数值比较，不删除历史版本，不把 `observed_at` 之外的审计信息从数据指纹中剔除。
