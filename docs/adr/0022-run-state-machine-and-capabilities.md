# 0022：运行状态机转换表与能力投影

日期：2026-11-04。状态：已实现并回归；`docs/study/附C-Runtime状态机演进方案.md` 第一、三节及第二节 Phase 1/2 的落地。

## 背景

运行状态转换规则散在 7 个写入点（Claim / StartAttempt / finish / RecoverAttempt / Resume / requestControl / CancelQueued / CompleteReportAttempt），数据库 CHECK 只枚举状态不约束转换；`taskapi.Run` 没有"当前能做什么"，UI 用硬编码状态数组决定按钮；`checkpoint_ready` 是只属于已归档非 Agent 链的旧终态，仍作为 `finish` 的公开 target 存在。

## 决策

### 1. 转换表 + 纯 gate，不引入 FSM 库

`internal/taskstore/state_machine.go`：18 条边、8 类事件（claim/start/finish/recover/pause/cancel/resume/publish）的转换表是唯一事实来源。所有状态写入在 `UPDATE app.runs SET status` 前必须过 `requireTransition(from, to, inputContract)`，非法即 `ErrConflict`。epoch、control_intent、退出证明、quiescent、预算、版本 pins 等上下文 guard 保留在原事务内——表只判转换合法性，不做副作用。不引入 looplab/fsm / stateless / Temporal / Event Sourcing；不加数据库 trigger（双份维护，粗筛价值低）。

### 2. checkpoint_ready 结构性冻结（expand/contract 的 Phase 1）

`running → checkpoint_ready` 边在表中标 `legacy:true`，`requireTransition` 仅当 `input_contract = legacy` 时放行。历史/Agent 链本就不会走到该 target（finishControlled 转换、CompleteReportAttempt 直达 succeeded），此 gate 把"不会"变成"不可能"。Phase 2（API 派生语义）由 `display_status` 承担：`checkpoint_ready → checkpoint_saved`，UI 不再需要理解旧语义。Phase 3/4（迁旧行、从 CHECK 移除）**未执行**：会使保留的 S3 非 Agent 验收基线不可复现，待确认旧演示模式退役后按 `scripts/audit_run_states.py` 的盘点结果再决策。

### 3. 能力投影：加能力，不加状态

`taskstore.Run.Capabilities()` 纯函数（可单测、服务端唯一来源）产出 `allowed_actions` / `retryable` / `display_status`：

- queued/starting/running → view+pause+cancel（history view/check 数据管线无 pause）；
- paused/interrupted → view+resume+cancel；
- failed → 有冻结快照时 view+retry（legacy 与 history_research 各自的冻结重试），否则 view+new_research；
- cancelled → view+new_research；succeeded → view+download；checkpoint_ready → view+inspect。

`taskapi.Run` 增加三字段，`apiRun` 统一填充；两处 UI（app.js、history-research.js）改为按 `allowed_actions` 渲染按钮，不再自行按状态推导。`Control`/`Retry` 服务端最终校验不变——能力是提示不是授权。明确拒绝 `failed_retryable` 之类新状态：能力不是状态，状态表达生命周期。

## 后果

- 新增测试：转换矩阵全组合、legacy 冻结、事件确定性、`docs/design/run-state-machine.md` 与表强制一致（`-update-state-diagram` 再生成）、能力矩阵、view 恒在。
- 现有全部真实 PG 回归作为 characterization 基线通过，事务边界零改变。
- 明确不做：FSM 库、Temporal/Restate、Event Sourcing、DB transition trigger、直接删除 checkpoint_ready、为能力增加状态。
