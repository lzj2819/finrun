# S6 财报监测账本与原子发布

日期：2026-10-15。模块为 `internal/taskstore`，schema v5。本文限定账本的数据库合同；有效数值摘要、来源核验、不可变 bundle 写入、网络检查和实际退出证明由可信 Runtime 提供，不由数据库猜测。

## 数据与兼容

沿用共享迁移 advisory lock `723906130`，只对版本低于 5 的数据库执行 DDL。v4 的 paused、停止意图、版本 pin、快照、报告及累计预算保留；已为 v5 时跳过 DDL，不重复锁定活动任务表。

新增六张表：

| 表 | 持久约束 |
| --- | --- |
| monitors | 同 deployment/owner/company/source_mode 唯一未移除订阅；paused 仍计入每用户最多 10 个；两个版本水位、完整基准、最近检查状态与失败 |
| monitor_submissions | owner/deployment/request_key 唯一别名；同 key 异输入冲突，新 key 可关联已有订阅；重放移除前的旧 key 不重建订阅 |
| monitor_checks | 每订阅一个未关闭检查；operation ID 全局唯一；固定数据实例、terminal View 引用及精确大小、退出/ACK/服务退出/未派发分别记录 |
| monitor_versions | ready 按 monitor/period_end/effective_hash 唯一；waiting 按公告身份/修订/状态去重；有效输入序号与冻结 bundle 引用 |
| monitor_analysis_slots | monitor/version/分析配置唯一；当前 run、成功报告和已消费 check ID |
| monitor_events | monitor/event_key 唯一；发现、分析完成与规则变化分别去重，保存实际比较基准 |

Run 增加 `Origin`（旧行默认 manual）、`MonitorID`、`MonitorVersionID`、`FrozenInputRef`、`FrozenInputSize` 和 `ComparisonBaselineReportID`。原 Submit 默认仍为普通研究；旧 report/candidate 的规则投影为空，不影响读取和非监测发布。新增字段不改变 attempt token、epoch、控制意图与旧工件权限合同。

`FrozenInputRef/Size` 指向检查时已验证的不可变 bundle，不预填 `SnapshotRef`。第一次 Worker fetch 由 Runtime 将 bundle 的 snapshot_id 重绑定本 run，登记已有来源工件并 FreezeSnapshot，不能重新联网取一份不同的最新输入。恢复仍沿用最终冻结的 run snapshot。

分析占位配置为 `MonitorConfig{WorkflowVersion, RulesVersion, AnalysisVersion}`；`AnalysisVersion` 当前为 `monitor-analysis-0.1.0`。三者构成稳定配置 hash，不将模型名、提示词或镜像标签变化当成数据修订。具体 run 同时固定完整七项 VersionPins，恢复条件沿用 S5。

## 接口

```go
CreateMonitor(ctx, owner, MonitorInput, *MonitorSeed) (Monitor, bool, error)
GetMonitor(ctx, owner, id) (Monitor, error)
ListMonitors(ctx, owner) ([]Monitor, error)
ListEnabledMonitors(ctx) ([]Monitor, error)
SetMonitorEnabled(ctx, owner, id, enabled) (Monitor, error)
RemoveMonitor(ctx, owner, id) (Monitor, error)
MonitorVersions(ctx, owner, monitorID) ([]MonitorVersion, error)
GetMonitorVersion(ctx, owner, monitorID, versionID) (MonitorVersion, error)
MonitorEvents(ctx, owner, monitorID, after, limit) ([]MonitorEvent, error)
BeginMonitorCheck(ctx, owner, monitorID, trigger) (MonitorCheck, bool, error)
BindCheckOperation(ctx, checkID, operationID, serviceInstanceID) error
SetCheckReceipt(ctx, checkID, MonitorCheckReceipt) error
FinishMonitorCheck(ctx, checkID, MonitorCheckResult) (MonitorVersion, error)
ListOpenChecks(ctx) ([]MonitorCheck, error)
AdmitMonitorVersion(ctx, owner, monitorID, versionID, MonitorRunInput) (Run, bool, error)
```

公开读取和控制检查 deployment/owner。检查 journal 方法只供可信控制器调用，不是 Worker/public HTTP 凭证能力；同一控制器重启可恢复已持久身份，不需要把可重放的原文 token 放进检查表。网络和文件读取均在事务外完成。

ListMonitors 最多 100 条，优先返回未移除订阅，再返回移除历史，避免大量历史挤掉仍关注的公司。MonitorVersions 返回最近 100 条及当前发现/成功/最近检查/完整基准所引用的版本，最多额外 4 条。当前配置 slot 投影原样返回 run.status（包括 failed/cancelled），不将失败伪装成待排队。

## 检查、版本与两个水位

trigger 仅允许 create/manual/startup/scheduled。Begin 在短事务中复核 enabled、单一未结束检查和手动 60 秒冷却；重复 in-flight 返回同一个 check、`bool=false`。手动冷却按 owner/company 约束，不能借样例/在线模式切换或移除重建绕过。该短事务取 admission → monitor 锁以串行化公司级冷却，不持锁联网。

Bind 允许先记录 operation 意图，再补一次数据实例；已有非空 operation/instance 不可替换。Receipt 的 ResultRef/ResultSize 一旦保存不可换，退出、ACK、服务退出与 NotDispatched 都只允许单调增加。NotDispatched 只有确认执行已结束时可保存，且不能再被标成远程 ACK。它仅表示控制器有明确未派发事实（如 POST 前连接失败、明确拒绝的请求或样例检查），不能由 timeout/404 推导。

关闭检查需要 ExecutionExited；已经绑定 operation 的检查还必须满足真实 ACK、独立确认原服务退出或明确 NotDispatched 三者之一。普通断线/到期/404 不关闭 UNKNOWN。保存的 terminal View 及精确大小用于重启后读取本地结果；不能因为远端已 ACK 后返回 404 就丢失已验证结果。未 ACK 检查保持 open；同结果 Finish 幂等，不同结果冲突。

ready 版本按报告期和有效数值 hash 识别。新 hash 分配同一期 `max(seq)+1`，已见 hash 复用原版本/序号/首次冻结 bundle；公告身份变化但数值相同可以产生一次独立发现事件，不再创建数据版本或重复分析。waiting_data/revision_unconfirmed 不分配数值序号，不允许 admission。

发现和成功水位按 `(period_end, period_seq)` 单调推进；再次见到旧摘要或旧季度不能倒退。同期间等待更正的 seq 为 0，不替换较高的数值水位；`LastCheckState/LastCheckVersionID` 单独保留该等待事实，供界面展示。Runtime 不应借旧 ready 水位在等待未确认数据时误建分析。

Finish 成功更新最近成功检查时间，失败保存稳定原因和时间；最近成功检查与最近成功分析版本不是同一字段。旧完整基准、报告和历史事件不会被检查失败改写。

## 排队占位与受限重试

admission 锁序为 admission → monitor → version/slot → 旧 run → attempt/operation。队列 20 的计数、新监测 run、生成时完整基准、完整 VersionPins 与 slot 绑定在一个事务提交；队列满时全部回滚，ready 版本仍待分析。

queued、starting、running、paused、interrupted 和带停止意图的 run 都占位。成功 complete/partial 都阻止同版本自动再研究。failed/cancelled 只有旧 attempt/operation 全部确认退出，且后续成功 check 完成时间晚于原 run 终态更新时间时，才允许替换为新 run。slot 的 last_check_id 在 admission 成功时消费，普通轮询不反复创建失败重试。

新 check 触发的合法重试遇 QueueFull 不消费 check；腾空后可以不重新取数，使用同一 ticket 补排一次，重复轮询只返回已有 run。显式 ForceRetry 可重新分析成功的 partial，或由明确用户动作重试已退出的失败/取消任务；它不允许替换活跃 run 或成功 complete，占位与退出条件仍适用，普通循环不能设置 ForceRetry。

已有完整正式报告可以作为 seed。Store 原子核对 owner/company/mode、succeeded/complete、实际正式 JSON 引用及已知配置，持久保存可信 Runtime 从不可变报告提取的规则投影，建立版本/成功 slot/完整基准，不补发历史关注事件。partial、其他 owner 或 sample→online 的 seed 均拒绝。主动普通研究 Origin=manual，不推进监测基准。

## 正式报告与监测的发布事务

候选和正式报告新增 `RuleStates`、`ComparisonScope`、`ComparisonBaselineReportID`。监测候选必须包含 R-01～R-04 四个严格状态（triggered/not_triggered/unknown）、受控口径及 admission 冻结的生成时基准；可信 Runtime 在隔离报告校验后提取，Store 不在事务里读文件或调用模型。恢复采用候选时这些字段也必须完全相同。

CompleteReportAttempt 在锁 run/attempt 前，无锁定位不可变监测归属，然后按 admission → monitor → version/slot → run → attempt/operation 锁序执行。报告唯一 INSERT、attempt 退出、run succeeded、执行位释放、slot 成功、完整基准和监测事件在同一事务提交。hook 失败整笔回滚；重复发布同一结果不重放事件。

- 首份 complete 只建立完整基准；没有新增/解除历史信号。
- 较新 complete 根据发布时当前完整基准确定性比较，并推进基准；生成时基准不变，两种引用同时保留。
- partial 只记录 partial_completed，并可推进最近成功分析水位，不更新完整基准、不产生新增/持续/解除比较事件。
- 迟到旧版本只记录 historical_completed，不覆盖较新完整基准或产生相对过时基准的规则变化。
- 规则由 not_triggered→triggered 为 rule_added，triggered→triggered 为 rule_persisted，triggered→not_triggered 为 rule_resolved。口径不同或任一状态 unknown 为 rule_incomparable，不能当作解除；两个 not_triggered 不产生关注事件。
- 暂停监测不取消既有 run，其合法报告可正常发布。移除订阅后既有 run 仍能形成历史正式报告与成功 slot，但不改变订阅基准或追加监测完成/变化事件。

## 验证记录

使用 `scripts/check_stage6_store.py` 创建固定本地 PostgreSQL 16.14 镜像、独立随机归属标签、loopback 随机端口与 tmpfs。脚本构造真正没有监测字段/表的 v4 schema 和带 pause 意图、模型预算 2 的旧行，运行全部 taskstore 测试与 vet，再确认 v5、旧行保留和测试 deployment 已清理；只对本次归属容器确认退出后删除。它不读取用户模型配置，不联网取数或调用模型，也不碰 S5 持久卷/记录。

前序三轮分别为 38、39、40 个顶层测试全部通过，0 skip：`s6-taskstore-20261015T105657Z`、`s6-taskstore-20261015T105813Z`、`s6-taskstore-20261015T105930Z`，原始输出分别保留。新增检查覆盖同 key/并发创建、额度/owner/模式、公司级冷却、check journal/ACK/non-dispatch、等待修订、版本及水位、活动占位与队列满、partial/基准/未知规则、迟到恢复、原子 hook 回滚、移除历史和 seed。

最终记录 `artifacts/validation/s6-taskstore-20261015T110029Z/manifest.json`：41 个顶层测试通过（3 个纯代码、38 个真实 PostgreSQL），0 skip，vet exit0；源码开始/结束 hash 相同，真正 v4→v5 与原行控制/预算保留通过，专属临时容器已确认退出后移除。新增精确覆盖 failed slot → 后续成功 check → QueueFull → 腾空后同 check 补排一次 → 重复轮询不新建；该 retry 再取消后，同 check 也不能继续产生新任务。没有调用模型。

总体在线来源/模型、浏览器、调度与故障验证由 S6 总体验收另行记录；本模块的数据库测试不代替这些实际实验，也不将无数据库时的 skip 算作通过。
