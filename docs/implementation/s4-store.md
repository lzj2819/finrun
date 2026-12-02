# S4 步骤许可与正式报告事务

日期：2026-10-15。代码位于 `internal/taskstore`。S4 增加持久化 gate 许可、报告候选与唯一正式报告；保留 S3 的 `checkpoint_ready` 路径。本模块不执行模型请求、不读取模型密钥，也不信任 Worker 自报的退出状态。

## 持久化与迁移

schema 从 v2 升级到 v3，沿用事务 advisory lock `723906130`。已有 v3 在该锁内只读版本，不重复执行 `ALTER TABLE`，因此不会因为服务重启重新申请整表排他锁。v2 数据和幂等键不变。新增：

| 表或字段 | 约束与用途 |
| --- | --- |
| `app.steps` | `(run_id,step_id)` 唯一；保存唯一 `input_hash`、当前 attempt/epoch、许可 token 的 SHA-256 摘要；状态预留 `granted/completed` |
| `app.report_candidates` | `run_id` 唯一；报告 JSON、Markdown、快照、模型响应引用及 `complete/partial` 质量 |
| `app.reports` | `run_id` 主键，正式发布记录及发布时间；所有四个工件引用有同 run 外键 |
| `app.runs.report_ref/report_quality` | 正式报告投影；发布前为空；新增 `succeeded` 终态 |

`candidate_ref` 继续表示 S3 的指标检查点工件。正式报告候选另存 `report_candidates`，二者不会混淆。S5 可在兼容图恢复时重绑定相同输入的 gate；本阶段没有公开暂停、恢复或步骤完成接口，`completed` 只是保留的数据状态。

## 接口与执行顺序

```go
Permit(ctx, attemptID, attemptToken, stepID, inputHash) (StepPermit, error)
ValidateStep(ctx, attemptID, attemptToken, stepID, stepToken) (StepInfo, error)
StageReport(ctx, attemptID, attemptToken, ReportInput) error
CompleteReportAttempt(ctx, attemptID, attemptToken, ExitProof) error
GetReport(ctx, ownerID, runID) (Report, error)
```

`StepPermit` 含 `StepID/Token`；`StepInfo` 只含 `StepID/InputHash/Status`。`ReportInput` 含 `JSONRef/MarkdownRef/SnapshotRef/Quality/ModelRef`；`Report` 再增加 `RunID/AttemptID/Epoch/PublishedAt`。

1. Driver 在已同步保存的固定 gate 后申请 `Permit`。事务核对部署、当前 attempt/epoch、运行状态与累计活跃时间。许可使用 `HMAC-SHA256(attemptToken, "finrun.step.v1" + NUL + stepID + NUL + inputHash)` 确定生成，数据库只保存其 SHA-256 摘要。Worker 凭证与 step 明文凭证均不写事件。
2. 同一 gate、同一输入、同一 attempt 重发，返回相同凭证，不追加事件；改变同一逻辑步骤的输入返回冲突。未来新 attempt 重绑定时更新摘要和 epoch，旧许可不能验证通过。
3. 副作用入口先 `ValidateStep` 取得已冻结的输入身份，再执行既有 operation 预留。`ValidateStep` 允许已获批步骤在预算耗尽后收尾；`Permit` 和 `BeginOperation` 分别阻止新增步骤与新增副作用。签发 gate 不消耗模型发送次数。
4. Go 将已验证报告写成不可变 JSON/Markdown 工件并登记 run 归属，再调用 `StageReport`。四个引用必须都已登记；快照必须等于 run 冻结快照；模型引用必须对应同 run 已成功且已退出的 `kind=model` operation。候选相同重发幂等，内容或质量改变冲突。这个事务不将 run 标为成功，也不释放执行位。
5. Worker 退出后，只有可信 Docker 控制器可以调用 `CompleteReportAttempt`。它需要当前 attempt/epoch、真实容器 ID、已退出且已删除、exit0、无错误，以及整个 run 没有 running/unknown/未确认退出 operation。控制器在调用前还需核验工具容器清理；数据库的 `execution_exited` 来自这条可信路径，不能由公共或 Worker 接口自报。
6. 发布事务按 meta → run → attempt 锁序，补记退出时活跃时间，再同时插入唯一正式报告、写 run 的 `succeeded/report_ref/report_quality`、保存 attempt 退出证明、追加唯一 `report_published` 事件并释放执行位。任何写入失败都回滚这些结果。时间超限不会发布，累计时间水位仍提交以防重试绕过预算。
7. 发布响应丢失后，同 attempt、同凭证、同退出证明可以重发，返回成功且不追加事件、不释放后来任务的执行位。改变退出证明返回冲突；旧 epoch 或错误凭证拒绝。只有已提交的正式报告可由 `GetReport` 返回，跨 owner/deployment 为未找到。

模型次数恰好用满 6 次不阻止本地 gate、校验、候选登记或发布；第 7 次真实模型预留仍由既有 `BeginOperation` 拒绝。活跃时间预算独立存在。

## 验证与证据

运行 `C:/Python314/python.exe scripts/check_stage4_store.py`，脚本只创建带随机归属标签的临时 PostgreSQL 容器，临时数据放在 tmpfs；不读取 `.env` 或 `.env.example`。它先在真实 PostgreSQL 中初始化 v2 schema 和一条旧任务，随后运行完整 taskstore 测试并检查旧任务原样保留、版本升至 v3、测试部署行全部清理，最后确认容器已停止并删除。

2026-10-15 验证：19 个顶层测试全部通过，0 skip，`go vet` 通过，其中 2 个纯代码测试、17 个真实 PostgreSQL 测试。证据位于 `artifacts/validation/s4-taskstore-20261015T074228Z/manifest.json`，原始输出同目录 `test.stdout/test.stderr`。

新增测试覆盖 24 并发重复 gate 的唯一凭证/事件、摘要与事件保密、变更输入/步骤/凭证/旧 epoch 拒绝、候选不可见、16 并发发布只产生一份报告与一个事件、发布重发不会释放下一个任务的执行位、UNKNOWN 阻止发布、6 次模型预算后继续发布、时间超限拒绝发布。另在发布最后的事件写入处注入数据库异常，证明此前报告插入、状态变化和执行位释放全部回滚。

这些测试证明账本约束与事务边界；真实 DeepSeek 响应质量、LangGraph gate 驱动和完整容器调用链由 S4 总体验收另行记录。
