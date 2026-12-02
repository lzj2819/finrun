# 0023：预算账本、管线预算 profile、执行降级与未知模型结果出口

日期：2026-11-04。状态：已实现并回归；`docs/study/附D-Runtime五项代价与演进方案.md` 五项"需要解决"项的落地（P3 Podman 除外）。

## 背景

五项代价：水位线记账无对账、暂停无 ETA 且无升级选项、Docker 不可达导致整个进程退出、10 分钟预算写死、被未知模型结果阻塞的 `interrupted` 任务既不能恢复也不能重试（真实产品缺口）。

## 决策

### 1. 双轨记账（不引入计费系统）

执行闸门仍用水位线计数器（低延迟）；审计走迁移 v12 新增的追加式 `app.attempt_usage` 账本（btree_gist EXCLUDE 约束防区间重叠），`account()` 在同一事务内追加一行（带 permit/operation/finish/publish/heartbeat 原因）。模型发送不再新建表：`app.operations` 中 `kind=model` 行本就是逐次预留/结算记录（model 操作结构上不可原地重试），对账直接比对计数器与行数。`ReconcileUsageLedgers`（启动+每日）发现任一漂移记 `budget_ledger_mismatch` 事件并把 run 置 `recovery_block_reason='BUDGET_LEDGER_MISMATCH'`（阻断恢复、可冻结重试），绝不自动修复。不引入 OpenMeter/Lago。

### 2. 预算 profile（迁移 v12）

固定 CHECK 改范围约束（活跃 60s–3600s、模型 0–12 次）。`BudgetFor(pipeline)` 单表：`history_view` 2min/0、`history_check` 5min/2、`history_research` 15min/6（v28 单步模型 180s×多次不再顶格）、legacy 维持 10min/6（列默认）。全部历史链 runs INSERT 点显式写入；Claim 后的执行上下文超时改用该 run 的实际 `active_budget_us`（原实现用常量，是核对中发现的遗漏）。单步超时仍由 Python 工作流承担；p95 预测按优先级表未实施。

### 3. 执行降级（不换运行时）

启动 `reconcile` 失败不再令进程退出：Runtime 进入降级态——HTTP 继续服务（读接口全部可用），`POST /v1/runs` 仍被 ready=false 以 `RUNTIME_NOT_READY` 拒绝，后台每 5s `workers.Ping`（Engine 接口新增 Ping），引擎应答后重跑 reconcile，成功才放行 Claim 并置 ready。`/healthz` 增加 `execution_backend: available/unavailable`（及错误详情）。数据库租约丢失仍致命退出。执行中 Docker 死亡导致的未知结算仍走既有 fatal 防线（安全优先于可用）。不评估 Podman/rootless（P3）。

### 4. 暂停 ETA 与强制停止（软停止保持默认）

`runs.control_requested_at`（v12）在 `requestControl` 写入、Resume 清除；`taskapi.Run` 透出，UI 显示"已等待 N 秒（模型单步最长 180 秒）"。`runs.forced_stop_at` + `RequestForceStop`：仅当 starting/running 且已有 pause/cancel 软请求时允许升级（幂等、记 `force_stop_requested` 事件）；控制循环检测到标志后取消执行上下文，由 execute() 内唯一的 StopAndRemove 终止容器；结算路径把未决模型操作记为未知（沿用既有 Reconcile 语义，run 保持 `MODEL_RESULT_UNRECORDED` 阻塞审计）、终态 failed/`USER_FORCED_STOP`（cancel 意图不再改写为 cancelled）。能力投影对 pending 状态追加 `force_stop`；UI 按钮带知情确认。不默认取消进行中的模型调用。

### 5. 未知模型结果的出口（P0 缺口）

`Retry`/`RetryHistory` 资格放宽为 `failed` 或 `interrupted && recovery_block_reason != ''`（仍要求冻结快照）；重试创建时在父 run 记 `unknown_model_acknowledged` 事件（含阻塞原因与确认时间）。`Capabilities` 对 blocked interrupted 给 `[view, retry, cancel]`（无 resume）。UI 重试前弹窗知情确认（旧调用可能已计费不退款 / 从冻结输入重新分析不复用未确认结果 / 旧任务仅留审计）。同一 `operation_id` 永不重发；重试永远是新 run、新 operation、新预算。

## 后果

- 迁移 v12（`runtime_hardening_schema.sql`）一次包含：btree_gist + attempt_usage + 预算 CHECK 范围化 + `control_requested_at`/`forced_stop_at`。btree_gist 需要超级用户预建扩展（本机/官方镜像满足；受限环境需 DBA 先执行 CREATE EXTENSION）。
- 既有两个迁移保真测试改为减除新列比较；一个 v9 升级测试改用裸 SQL 建旧行（store 读引用 v12 列）。
- 明确不做：OpenMeter/Lago、默认取消进行中模型调用、换容器运行时、只放大时限而不配单步超时的做法、自动重发未知模型结果。
