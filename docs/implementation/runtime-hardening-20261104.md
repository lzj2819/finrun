# Runtime 五项代价修复实施记录（2026-11-04）

依据 `docs/study/附D-Runtime五项代价与演进方案.md`，落地其 P0/P1/P2 全部六项；P3（rootless/Podman）不做。决策见 [ADR-0023](../adr/0023-runtime-hardening-budget-ledger-degradation.md)。全部 DDL 归并为迁移 v12（`runtime_hardening_schema.sql`）。

## 1. 未知模型结果出口（附D 第五节，P0）

- [retry.go](../../../internal/taskstore/retry.go) / [history_retry.go](../../../internal/taskstore/history_retry.go)：资格放宽为 `failed` 或 `interrupted && RecoveryBlockReason != ''`（仍要求 `SnapshotRef`）；重试创建时父 run 记 `unknown_model_acknowledged` 事件（阻塞原因、重试 run、确认时间）。
- [capabilities.go](../../../internal/taskstore/capabilities.go)：blocked interrupted → `[view, retry, cancel]`（无 resume）。
- UI：app.js 与 history-research.js 的重试按钮前 `confirm()` 知情确认（费用不退款 / 不复用未确认结果 / 旧任务留审计）。
- 同一 `operation_id` 永不重发；重试是新 run、新 operation、新预算（既有语义不变）。

## 2. attempt_usage 账本 + 对账（附D 第一节，P0）

- v12：`CREATE EXTENSION btree_gist` + `attempt_usage(attempt_id, seq, from_ts, to_ts, microseconds, reason)` + `EXCLUDE USING gist` 防同 attempt 区间重叠。
- [account()](../../../internal/taskstore/store.go) 同一事务追加账本行（原因：permit/operation/finish/publish/heartbeat）；水位线闸门与幂等不变。
- [usage_ledger.go](../../../internal/taskstore/usage_ledger.go) `ReconcileUsageLedgers`：活跃秒计数器 vs 账本 SUM（仅有账本行的 run，历史行不误报）；`model_budget_used` vs `count(operations kind=model)`（全部 run）。漂移 → `budget_ledger_mismatch` 事件 + `recovery_block_reason='BUDGET_LEDGER_MISMATCH'`（阻断恢复、可冻结重试），幂等、不自愈。挂载于启动与每日定时。
- 附D 的 `model_sends` 新表未建：`app.operations` 的 model 行已是逐次预留/结算记录（核对结论），只补对账。

## 3. 预算 profile（附D 第四节，P1）

- v12：`CHECK(active_budget_us=600000000)`→范围 60s–3600s；`CHECK(model_budget_limit=6)`→0–12。
- [budgets.go](../../../internal/taskstore/budgets.go) `BudgetFor`：view 2min/0、check 5min/2、research 15min/6、legacy 10min/6（列默认）。四个历史链 INSERT 点显式写入（SubmitHistory、检查 run、AdmitHistoryVersion、RetryHistory）。
- 附D 遗漏修正：[runtime.go](../../../internal/runtimeapp/runtime.go) Claim 后执行上下文超时从常量 `ActiveBudget` 改为该 run 的 `active_budget_us`。

## 4. 执行降级（附D 第三节，P1）

- `Run()` 重构：启动 reconcile 失败 → 降级（进程不退）；HTTP 读服务保留，`POST /v1/runs` 继续被 `RUNTIME_NOT_READY` 拒绝；后台每 5s `workers.Ping`（Engine 接口新增 `Ping`），应答后重跑 reconcile，成功才 ready+放行 Claim。
- `/healthz` 增加 `execution_backend`（available/unavailable）与 `execution_error`；DB 租约丢失仍致命；执行中未知结算的 fatal 防线保留（安全优先）。
- 核对修正：无在途任务时 reconcile 不触 Docker，进程本可存活——真实风险点是"有在途任务或执行中 Docker 挂→退出"，本方案按此设计。

## 5. 暂停 ETA 与强制停止（附D 第二节，P2）

- v12 `runs.control_requested_at`：requestControl 写、Resume 清；taskapi.Run 透出；UI 显示"已等待 N 秒（模型单步最长 180 秒）"。单步 ETA 用已知上限常量而非 Worker 协议上报（简化，文档化）。
- v12 `runs.forced_stop_at` + [RequestForceStop](../../../internal/taskstore/control.go)（仅 starting/running 且已有软请求；幂等；`force_stop_requested` 事件）；控制循环检测到标志 → 取消执行上下文 → execute() 内唯一 StopAndRemove 终止容器 → 结算：未决模型操作记未知（run 留 `MODEL_RESULT_UNRECORDED`）、终态 failed/`USER_FORCED_STOP`（cancel 意图不再改写为 cancelled，finish 的意图覆盖加 ForcedStopAt 豁免）。
- 双链控制路由（controlRun，历史链复用）增加 `force_stop` action；能力投影对 pending 软请求追加 `force_stop`；两处 UI 按钮带知情确认。

## 验证

- 新增测试：blocked interrupted 双链重试（legacy/history + 事件 + 非 blocked 拒绝）、账本一致/重叠拒绝/漂移阻断/模型预算对账、预算 profile 矩阵与落库、healthz 降态、Ping 可用性、force stop 守卫/幂等/终态/能力。
- 迁移保真测试更新（v6/v9 升级对比减除新列；v9 测试改裸 SQL 建旧行）；taskstore/runtimeapp 测试清理例程补 attempt_usage 删除。
- Go `build`/`vet`/全量 `test ./... -count=1`（真实 PostgreSQL 16 临时容器）通过；Python 725 项通过（本轮产品 Python 代码零改动）；JS `node --check` 通过。
- Python 回归期间出现 2–4 个仅 `TemporaryDirectory` 清理阶段的 `PermissionError`（WinError 32/5）：错误数逐次波动、测试本体全部通过、句柄在进程退出后即释放，判定为杀软/索引器对新写文件树的暂时句柄与清理竞态（附B 轮已出现过同类）。对两处受影响测试（`test_evidence_reading_acceptance_v3`、`test_candidate_locator`）加 `ignore_cleanup_errors=True`（不掩盖断言，仅容忍清理失败），复跑与最终全量 725 项均通过；`.cache` 下遗留 `tmp*` 目录可手动清理。
- 过程发现（非本次回归）：runtimeapp 两个既有测试使用固定 `physical_id`，同一数据库二次运行必然冲突（测试隔离缺陷，已记录，未改动其断言）。
- 未运行：Docker 镜像重建、真实浏览器端到端、真实容器强杀演练（强制停止的容器路径靠既有 S5 fault 语义与单元/PG 测试覆盖）。

## 范围外（按附D）

OpenMeter/Lago、默认取消进行中模型调用、Podman/rootless（P3）、单步 p95 预测与统计（优先级表未列）、自动重发未知模型结果。
