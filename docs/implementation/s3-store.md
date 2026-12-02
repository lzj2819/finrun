# S3 PostgreSQL 持久任务账本

日期：2026-10-15。实现位于 `internal/taskstore`；本模块不实现模型、LangGraph、正式报告、暂停恢复或分布式接管。

## 已实现边界

- `app.runtime_meta` 保存部署的唯一 active attempt；admission、Claim、退出释放均先锁该行。排队上限20，在同一事务中查重、计数、插入；领取按 `queued_at,id` 排序。控制进程的 PostgreSQL session advisory lock 由 Runtime 持有，数据库账本不替代跨 Docker 副作用的分布式 fencing。
- `app.runs` 以 `(deployment,owner_id,request_key)` 幂等；input hash包含代码、source_mode和非空exchange_hint，变更请求返回冲突。交易所限定只接受空、SH、SZ，持久化后交给真实来源核验，不依据代码前缀静默擦除。schema v2用 `ALTER ADD COLUMN IF NOT EXISTS` 兼容已有数据库，空限定保留旧请求hash。在线与样例首次插入即固定。每个run初始预算为10分钟活跃执行、6次真实模型发送，不因attempt重建清零。
- `app.attempts` 保存run单调epoch和token hash。Claim只返回一次明文随机token；JSON输出不含token/owner内部字段，数据库、事件均不保存明文token。所有Worker写入验证部署、当前run epoch、未退出attempt和hash。
- Worker镜像/name/创建意图在Docker Create前保存，Create后再存ID。Create成功但ID未入库的窗口，控制器先核对真实容器label/name/image，再调用 `ReconcileWorker`；无既存意图或身份不符不能接管。
- `app.operations` 固定逻辑key、物理ID、kind、input hash、attempt和数据服务代际。必须在真实副作用前Begin/Bind；running/unknown禁止创建第二份效果；同一逻辑成功结果可复用，变更输入拒绝。模型kind在首次预留时消耗一次发送预算；第7次拒绝，已有有效响应仍可复用。
- 结果与原响应先由Go不可变工件存储写入，再登记 `app.artifacts` 的run归属，随后操作结果/快照/候选才可引用该hash。同hash字节数不可变；下载通过owner+run+hash三者查询，知道hash不足以授权下载。
- 活跃时间以微秒持久化。`accounted_through` 与run累计值在同一事务推进，重复/逆序结算不双计，超时返回预算错误且累计值仍保存。物理退出时只补未结算区间；排队不计时。
- `run_events` 在持有run锁的事务中原子递增seq，事件与状态同时提交。payload只由可信控制逻辑构造固定字段，无任意错误日志/凭据写入。
- Finish/Recover要求Worker确认退出与删除，容器ID一致，所有operation确认退出且终态；UNKNOWN不释放唯一执行位。S3完成状态为 `checkpoint_ready`，必须已有快照+指标候选且exit0、无错误、未超时。它不是正式报告成功。重启对账最多标 `interrupted`，不会自动再执行。

## 接口顺序

1. `New(pool,deployment)` → `Migrate`。迁移在单事务与固定advisory事务锁 `723906130` 下执行；其他创建app schema的模块必须使用相同锁。锁内检查schema版本，已完成v2时跳过DDL，避免重复ALTER TABLE与活动任务争锁；既存deployment也不等待其活动行锁。
2. 公开接口服务端派生owner后调用 `Submit/List/Get/Events/Artifact/CancelQueued`，不从请求体取owner。

   `SubmitWithHint(ctx,owner,key,code,mode,hint)` 用于保留用户代码语法中的交易所限定；原 `Submit` 是空hint兼容入口。
3. 调度器 `Claim` → `PrepareWorker` → Docker Create → `ConfirmWorker` → Docker Start/Inspect → `StartAttempt`。
4. `BeginOperation` → 数据请求前 `BindOperationInstance` → 执行与确认退出 → `RegisterArtifacts` → `CompleteOperation`。失败但退出未确认用 `FailOperation(...,false)` 保持unknown。
5. `FreezeSnapshot`、`RecordCandidate` 只能引用已登记hash；两者首次固定，再次相同为幂等，不同为冲突。
6. 定期 `Account`；Docker退出删除确认、operation收尾之后 `FinishAttempt`。
7. 重启：`Active/PendingAttempts/PendingOperations` 只供私有控制器对账。确认具体资源退出后才调用 `ReconcileOperation/RecoverAttempt`；外部HTTP不能访问这些无token管理方法。

## 数据库验证

真实测试仅在进程环境配置 `FINRUN_TEST_DSN` 时执行。未配置明确skip，连接失败明确fail。每个测试使用随机 `s3test_...` 部署，只删除该部署自己的记录，不清空共享schema。

覆盖：32并发幂等提交；63并发入队恰好接纳剩余19个、其余44个队列满；16并发Claim唯一赢家及FIFO；新建连接池后记录与占位保留；用户/部署权限；token序列化/入库检查；不可变hash引用；UNKNOWN操作阻塞释放；6次模型预算与有效结果复用；重复/乱序时间水位；排队取消与旧epoch；创建意图接管窗口。

本次真实PostgreSQL最终复测：11个顶层测试全部通过（1个纯代码、10个真实数据库），无skip，进程exit0；包含交易所限定与重复迁移回归。`TestPostgresRepeatedMigrateDoesNotLockActiveTasks`在另一连接池持有任务活动写事务和deployment行锁时，重复Migrate仍能完成，原事务继续UPDATE/COMMIT。记录：`artifacts/validation/s3-taskstore-postgres-migration.jsonl`，根完整回归与汇总见[S3验收](s3-validation.md)。历史app schema初始化竞态和重复ALTER争锁的失败证据保留。

## 当前限制

- 凭证轮换与同run新attempt恢复由S5实现，S3没有公开resume接口；旧attempt一旦退出即拒绝全部Worker操作。
- 账本相信私有Docker控制器提供的退出证明。单纯提交JSON不构成证明，公共/Worker接口不能调用Recover、Reconcile。
- 本阶段artifact只登记已落盘hash和字节数，文件完整性由 `internal/artifacts` 负责；账本不对用户提供的路径执行文件操作。
- S3固定工具候选不包含模型调用或正式报告；模型kind台账只是首次建表时保留正确预算约束，实际DeepSeek请求到S4验收。
