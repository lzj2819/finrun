# Runtime 状态机演进实施记录（2026-11-04）

依据 `docs/study/附C-Runtime状态机演进方案.md`，落地其 P0/P1 项与文档自动化；P2 项（迁旧行 + CHECK 移除 + 数据库 trigger）按计划保留待决策。决策见 [ADR-0022](../adr/0022-run-state-machine-and-capabilities.md)。

## 1. 转换表 + 纯 gate（附C 第一节）

- `internal/taskstore/state_machine.go`：18 条边、8 类事件的转换表；`requireTransition(from, to, inputContract)` 是所有状态写入的强制 gate；`Next`/`RunStatuses` 供查询与测试。
- 接入的 7 个写入点（事务边界与上下文 guard 均不变，仅在 `UPDATE app.runs SET status` 前加 gate）：`Claim`（queued→starting）、`StartAttempt`（→running）、`finish`（→6 终态，含 intent/预算改写后的最终 target）、`CompleteReportAttempt`（running→succeeded，publish 事件）、`Resume`（paused/interrupted→queued）、`requestControl`（仅 target 变化时）、`CancelQueued`（→cancelled）。
- 测试：全组合矩阵（表边全放行、终态无出边、事件确定性、状态词表校验）、`checkpoint_ready` legacy 冻结、事件→终点映射。
- characterization：现有全部真实 PG 测试（含 S4–S7、监测、Rapid 100 序列）在 gate 接入后原样通过。回归期间 Rapid 暴露一处测试模型缺陷（迟到版本经 observation_hash 复用时，内存镜像的 latest 会回退到旧行，与数据库最新脱钩导致误报"重复 signal 铸版"）；不变量 6 已改为直接以数据库 `latest_discovered_version_id` 的 signal 为判据，连续 10 次新种子（约 1000 条随机序列）通过。产品判重逻辑未变。

## 2. checkpoint_ready：冻结 + 派生语义（附C 第二节 Phase 1/2）

- Phase 1（冻结）：`running→checkpoint_ready` 边标 `legacy:true`，仅 `input_contract=legacy` 放行。历史链与 Agent 链即使未来误传该 target 也会被拒绝。
- Phase 2（派生语义）：`display_status` 把 `checkpoint_ready` 呈现为 `checkpoint_saved`；`allowed_actions` 为 `[view, inspect]`。
- Phase 0（盘点）：`scripts/audit_run_states.py`（只读，输出状态分布、近 30 天该状态写入数、按合同分布，附判读说明）。
- Phase 3/4（迁旧行、CHECK 移除）：未执行。理由：会使保留的 S3 非 Agent 验收基线不可复现；待确认旧演示模式退役且盘点显示无新写入后，按附C 2.3 的迁移规则另行实施。

## 3. 能力投影（附C 第三节）

- `internal/taskstore/capabilities.go`：`Run.Capabilities()` 纯函数（矩阵见 ADR-0022）；`DisplayStatus()` 派生展示语义。
- `taskapi.Run` 新增 `allowed_actions []string`、`retryable bool`、`display_status string`；`runtimeapp/apiRun` 统一填充（历史研究/查询投影复用同一填充点）。
- retry 资格与服务端一致：legacy failed+快照、history_research failed+快照各自可冻结重试；其余 failed/cancelled 给 `new_research`。
- UI：`app.js` `renderControls` 与 `history-research.js` 按钮全部改为按 `allowed_actions` 渲染（保留 busy/pending 视觉态、checkpoint `can_resume` 二级细化、history-primary 模式门控）；中断态恢复按钮文案改"继续研究"。UI 不再自行按状态数组推导动作。
- 能力字段只是提示：`Control`/`Retry` 的服务端校验未变。

## 4. 文档自动化（附C 1.5）

- `docs/design/run-state-machine.md`：由转换表生成的 Mermaid 状态图；`TestRunStateMachineDiagram` 强制图与表一致，更新表后用
  `go test ./internal/taskstore -run TestRunStateMachineDiagram -update-state-diagram` 再生成。

## 验证

- Go：`build`/`vet` 通过；`test ./internal/taskstore/`（真实 PostgreSQL 16 临时容器）全过，含新增转换矩阵/冻结/能力矩阵/图一致性测试；`taskapi`、`runtimeapp` 套件通过。
- JS：`node --check` 通过（app.js、history-research.js）。
- 盘点脚本对真实库运行验证（输出正常）。
- 未运行：真实浏览器端到端、Docker 镜像；Python 侧无改动（全量回归见下一节统一执行）。

## 范围外（按附C"不做"或待拍板）

FSM 库 / Temporal / Restate / Event Sourcing / DB transition trigger / 直接删 checkpoint_ready / 为 failed 增加新状态；Phase 3/4 迁移待旧 S3 模式退役确认。
