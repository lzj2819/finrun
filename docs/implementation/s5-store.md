# S5 持久控制、恢复与版本约束

日期：2026-10-15。实现位于 `internal/taskstore`。本文说明账本已经实现的事务边界；真实 Worker/工具停止、LangGraph 检查点核查、用户界面和容器故障实验由 Runtime 及 S5 总体验收负责。

## 数据与兼容

schema v4 在共享 advisory migration lock `723906130` 内升级。已为 v4 时跳过 DDL，沿用 S3/S4 的重复迁移不阻塞活动任务设计。v3 历史行继续可读，不给旧任务猜测或补造执行版本。

新增 `runs.control_intent`（空、pause、cancel）、`version_pins`、`recovery_block_reason` 和 `paused` 状态；operation 增加恢复阻止原因，`operation_history` 保存重派前完整物理执行身份与结果。所有公共控制仍校验 deployment/owner/run，不接受请求体自报 owner。

`VersionPins` 包含 WorkerImage、ToolImage、WorkflowVersion、PromptVersion、RulesVersion、ModelName、RuntimeVersion。镜像要求固定 sha256 内容 ID；其余为受控版本/模型标识。模型名固定的是请求配置，不宣称锁定外部供应商的服务器权重。

## 接口

```go
RequestPause(ctx, owner, runID) (Run, error)
RequestCancel(ctx, owner, runID) (Run, error)
Resume(ctx, owner, runID, current VersionPins) (Run, bool, error)
PinVersions(ctx, attemptID, attemptToken, VersionPins) error
BeginStepOperation(ctx, attemptID, attemptToken,
    key, physicalID, kind, inputHash, stepID, stepToken) (Operation, bool, error)
GetReportCandidate(ctx, owner, runID) (ReportInput, error)
AdoptReportCandidate(ctx, attemptID, attemptToken, ReportInput) error
```

`ErrPauseRequested`、`ErrCancelRequested` 可以分别识别，也均满足 `errors.Is(err, ErrControl)`。版本不兼容用 `ErrIncompatible`；本地模型已退出但响应未持久保存时用 `ErrUnsafeRecovery`，run 中保留 `MODEL_RESULT_UNRECORDED`。这些是账本错误，HTTP 状态和中文提示由上层映射。

## 暂停与取消

控制操作统一按 meta → run 锁序执行。queued 暂停立即转为 paused，不创建 attempt；paused 重复暂停幂等。starting/running 只保存 pause 意图和事件，保持执行位，不能在资源仍运行时宣称已暂停。重复同一意图不追加事件。

取消 queued、paused 或 interrupted 时，账本先核对旧 attempts 与 operations 都已终止，再立即 cancelled。取消活动任务只保存 cancel 意图，等待可信控制器收尾。cancel 可以升级 pause，pause 不能降级 cancel。成功发布后的取消冲突；两者通过相同锁序竞争，唯一一个结果提交。

`Permit` 在任意停止意图后拒绝新 gate。签发新 gate 时，将该 run 其他已签 gate 标为 completed；暂停仅允许当前 attempt/epoch 的 granted 步骤收尾。旧 completed 步骤不能趁 pause 发起额外副作用。

`BeginStepOperation` 将许可与 operation 预留放进同一事务：pause 后当前已批准的步骤仍可启动其有界操作；没有凭证、旧 gate 或 cancel 均拒绝。旧 `BeginOperation` 不携带 gate，因此停止意图后拒绝。由可信 Runtime 验证的现有步骤可以在 pause 时保存成功结果。

取消后的迟到成功不得通过 `CompleteOperation`、`FreezeSnapshot` 或候选指标写入改变业务结果。`FailOperation`、工件登记和可信 `ReconcileOperation` 仍允许记录资源终止与审计，避免将认证拒绝误用成“不能清理”。这些收尾方法不能由公共控制端点任意调用。

## 恢复与预算

`Resume` 本身只执行准入事务，不启动容器。它要求 paused/interrupted、没有 cancel 意图、整个 run 的旧 attempt 都 exited、operation 都处于已确认退出的终态、没有恢复阻止原因、累计活跃预算未耗尽，且七个版本 pin 与当前配置逐项一致。Runtime 还必须在事务前核对 Docker 所属资源、checkpoint、快照 hash 和图版本；数据库状态不能替代这些物理证据。

执行过但未 pin 的历史 run 拒绝恢复。从未启动执行的 queued→paused 任务可在 Resume 固定当前 pin。首次正常 Claim 后由控制器在 Docker 创建意图之前调用 `PinVersions`；已有 pin 相同幂等，不同拒绝，PrepareWorker 同时核对 pinned Worker image。

Resume 在 meta/run 锁内重新检查队列上限 20，更新 queued_at 到本次恢复时间、清停止意图、重新进入 FIFO。run ID、冻结快照、累计时间和模型预算保留；epoch 只在后续 Claim 增加。并发恢复只产生一次 resumed 事件与一次入队，已入队/starting/running 的同次恢复重发返回同一 run、`bool=false`，不重新排序。

模型次数恰好为六仍可恢复、读取有效响应、校验和发布；只有新的真实 model operation 检查发送预算。活跃时间仍独立约束。Finish paused 时若补记物理退出时间后超限，转为 failed/TASK_TIMEOUT，不能靠暂停绕过预算。

## Operation 重用与未知模型结果

跨 attempt 对相同逻辑 key、kind、input hash 的 completed/exited operation 复用已持久结果，不新增发送、预算或物理执行。旧 attempt/token 和旧 step token 均不能写新执行。

data/tool 的旧操作若已 failed 且确认退出，新 attempt 可以按相同输入重派。事务先将原物理 ID、旧 attempt、全部 operation 字段归档到 `operation_history`，再更新稳定 operation ID 到新物理 ID，追加带前后身份的 operation_retried 事件。归档物理 ID 也参与防重用检查，不能静默擦掉失败执行历史。输入改变仍冲突，running/unknown 不能重派。

model 的本地进程/await 已结束，只证明本地执行退出，不能证明请求未送达。控制器对未登记模型结果的 pending operation 调用 Reconcile 后，操作转为 failed/exited，同时持久化 `MODEL_RESULT_UNRECORDED`。此时可释放全局执行位，但 Resume 明确拒绝自动重发。模型已消费的发送预留不退还，不让未知状态无限占用唯一名额，也不把“缺响应”改写成“没调用”。

## 候选、发布与退出

候选读按 owner 过滤。恢复时复用原 JSON/Markdown/快照/模型引用；Stage/Adopt 只允许全部引用和质量严格相同、旧 attempt 已 exited、当前 run pin 非空时重绑候选。这样不会用新的 generated_at 重造不同候选或再次调用模型。Adopt 与 Stage 都要求当前 attempt 已 running；上层先做只读 checkpoint 决策，再于启动后绑定。

pause 通常拒绝候选写入，但存在一个必要的已批准步骤窗口：当前 attempt/epoch 的 `propose` gate 已 granted 时，pause 之后仍可保存该有界步骤的候选。没有当前 propose 许可的 done-candidate adopt 不享受该例外；cancel 始终拒绝。正式 `CompleteReportAttempt` 在任何停止意图后都拒绝发布。

`FinishAttempt` 支持 paused/cancelled，仍需真实 Worker 已退出并删除、ID 匹配、整个 run 无未确认 operation。cancel 意图决定最终 cancelled；pause 意图使正常检查点结束或 restart interrupted 收尾进入 paused。真正的步骤 failed 不因 pause 意图自动变成功。`RecoverAttempt` 沿用同一收尾逻辑尊重已提交的 pause/cancel，确认退出之前不释放执行位。

“失败后重试冻结版本”创建新 run 的 RetryFrozen 尚未在本模块实现；其快照 ID、工件继承和指标重用合同需要单独对齐，不将 Resume 偷换成失败任务重试。

## 实际 PostgreSQL 验证

证据：`artifacts/validation/s5-taskstore-20261015T090832Z/manifest.json`。独立 PostgreSQL 16.14、随机归属标签、tmpfs 数据；不读取用户 `.env` 或私有 cache，不发送模型请求。先创建真正缺少 S5 字段的 v3 schema 和一条旧任务，再运行当前账本测试，确认升级 v4、旧任务保留、测试部署清理。28 个顶层测试全部通过（2 个纯代码、26 个实际数据库）、0 skip，vet exit0，源码起止 hash 相同；临时容器确认退出后删除。

新增覆盖：queued 控制与 owner；16 次并发 pause 仅一事件；当前 gate 暂停收尾与取消迟到结果拒绝；24 次并发 Resume 唯一入队/FIFO；epoch/预算保留与六次后结果重用；版本/队列/时间拒绝；本地模型结果未知拒恢复且释放名额；失败工具重派保留原物理历史；候选采用；cancel/正式发布事务竞争；legacy 未 pin 拒恢复；restart 尊重停止意图；propose permit→pause 后候选可存、正式报告不可发布。

首次验证准备因测试 harness 生成旧 v3 fixture 时漏删一个新增 ALTER 而停止，尚未运行 Go 测试；记录 `s5-taskstore-20261015T090521Z/manifest.json` 保留，其专属临时容器已删除。修正的是验证 fixture，不是放宽生产迁移或控制约束。

最终跨层回归 `s5-regression-20261015T092517Z/manifest.json` 还实际执行 `TestPGCancelAfterEffectExitJournalsCleanupWithoutSuccess`：取消先提交时，Runtime 不把迟到成功写入业务状态，仍通过账本允许的 FailOperation 记录已确认退出并收尾。完整 Go 90 项通过（其中 33 项真实 PostgreSQL），vet 通过；这一层验证与独立账本 28 项重叠，不能相加为独立测试数。实际 Docker 的模型 pending/等待工具取消、三种检查点间隙重启与正式报告唯一性见 `s5-validation.md`，它们补充物理退出证明，不改变账本合同。

阶段最终索引 `docs/evidence/s5-20261015.json` 与只读交付检查 `artifacts/validation/s5-delivery-check.json` 均为 pass。验收后专属服务容器已确认退出并移除，数据库与工件卷保留；该结论不包含活动 source coroutine 取消/ACK 的新增实际实验，也不扩展为分布式接管或 failed-task RetryFrozen。
