# S5 Agent 暂停、只读检查与恢复边界

日期：2026-10-15。范围：Python Agent、Worker 七键协议、Go Worker 检查点助手和受控故障镜像。用户控制 API、数据库状态迁移、候选接管及最终 Docker 故障验收由 S5 总体验收记录说明；本文中的离线模型替身不计真实 DeepSeek 成功次数。

## 暂停发生在哪里

S4 的串行 `gate → effect`、同步检查点及模型提示保持不变。每个副作用前先持久化固定 interrupt，driver 再向 Go 申请该 attempt 的许可。若检查点已越过 gate、还留有待执行 effect，driver 在重放前也重新申请许可。

Go 在 `permit` 收到暂停意图后返回 HTTP 409，正文为 `STEP_PAUSE_REQUESTED`。Python 只接受 `permit` 的这个精确信号：正文最多 128 字节，去除首尾空白后必须完整相等。其他 action、HTTP 状态、前后额外文字及超长正文均按普通拒绝处理，不能被误认为用户暂停。

driver 捕获专用 `PauseRequested` 后清空进程内许可，重新读取同一持久检查点，验证 checkpoint id、run 身份、工作流版本、下一步名称及输入 hash 没有变化，再抛出带安全摘要的 `WorkflowPaused`。暂停不会恢复 interrupt，不会发出下一个副作用，也不会调用 `model_error`。当前模型 SDK await 已结束并保存回复后，只有进入下一道持久 gate 才能确认暂停；Go 必须允许该已授权步骤先完成结算。

`agent_main` 在检查点连接与模型客户端都关闭后输出原来的七键协议：

```json
{"protocol_version":1,"status":"paused","run_id":"…","attempt_id":"…","snapshot_id":"","snapshot_hash":"","metrics_ref":""}
```

首次取数前可没有快照，基础计算前可没有 metrics，因此 paused 允许尚未产生的引用为空字符串。快照 id/hash 必须成对出现，已有引用仍按原规则校验。正常 `candidate_submitted` 的引用要求没有放宽；未知键、缺键、重复键和错误类型仍被拒绝。没有增加第八个 checkpoint 状态字段。

## 恢复与模型结果

同一 run 固定使用同一个 LangGraph thread、冻结 snapshot hash 及当前工作流/提示版本。S5 没有改变图算法和提示，版本仍为 `finrun-agent-0.1.0` / `financial-claims-0.5.0`；Go 另外锁定运行镜像内容身份。版本或 run 身份不匹配必须拒绝，不能把旧状态改名后重新执行。

恢复 attempt 必须使用新 epoch 的许可，旧 step token 不进入 graph state 或 checkpoint。已经由 Go 保存、尚未进入图检查点的模型回复通过同逻辑请求重用；累计发送预算仍以 Go 台账为准，不能因新进程重新计算。模型操作处于 running/unknown 时没有可确认的回复，不能盲目重新请求或退还发送预算。

若图已持久化为 done，但 Worker 尚未退出，Python 再次读取时不删除 checkpoint、不伪造 propose 重放。Go 在确认旧 Worker/工具均已退出并清理后，核对候选、工件、快照、模型引用和检查点归属，再以受控候选接管流程绑定新 attempt。`next` 为空本身不能证明已经发布正式报告。

取消由 Go 撤销 attempt 并停止、确认退出、清理真实容器；Python 不将取消伪装为正常暂停。

## 只读检查接口

Python 命令 `python -m finrun_agent checkpoint.inspect` 只从 stdin 读取 `{checkpoint_dsn,run_id}`。它在连接上开启 `default_transaction_read_only`，通过官方 `aget_state` 读取摘要，不执行图、模型、工具、迁移或业务写操作。输出仅有以下十九个字段：

```text
run_id thread_id exists compatible identity_matches
workflow_version prompt_version phase resume_kind checkpoint_id
snapshot_id snapshot_hash metrics_ref model_refs supplemental_refs
report_ref markdown_ref next interrupts
```

`resume_kind` 区分 missing、interrupt、pending_effect、pending_gate、done，以及不兼容/无效状态。没有完整 state、messages、模型原文、凭据、DSN、代理或任意 checkpoint metadata。未知版本值不会被原样回显。没有快照或工件时，检查摘要中的对应引用为 null；stdout 七键完成协议中的空引用仍使用空字符串。

Go 导出两个接口，未扩展主 Engine 接口，也没有改变普通 Worker 的 Start/Wait：

```go
func (m *Manager) InspectCheckpoint(ctx context.Context, dsn, runID string) (map[string]any, error)
func (m *Manager) CheckRunQuiescent(ctx context.Context, runID string) error
```

`InspectCheckpoint` 使用 Manager 锁定的 Agent 镜像创建独立受限容器，固定入口为上述只读命令。容器不挂主机目录、Docker socket 或模型密钥，不通过环境传 DSN；stdin 只有检查点 DSN 和 run id。它继承非 root、只读根文件系统、cap-drop、no-new-privileges、CPU/内存/PID 限额及固定网络策略，使用 project/deployment/component=checkpoint-inspect 与随机 inspection id 标签，不带旧 Worker 的 run 标签。

助手先 attach 并注册 SDK `NextExit` 等待，再 start、写入有界 stdin；输出上限 128 KiB，实际 exit 0、非 OOM、wait 结果一致及白名单摘要通过后才可接受。工作预算 24 秒，独立清理与所有操作总预算 30 秒。提前失败同样取消并排空官方 SDK 的终态通道。退出后按随机身份核对所属容器、删除并确认不存在；失去创建响应、Docker 不可达或清理不确定均返回稳定错误，不能根据一次 404 宣称未知创建已经退出。错误没有原始 DSN、命令或堆栈。

`CheckRunQuiescent` 使用官方 Docker SDK 的可选 ContainerList 能力，按 project/deployment/run 标签查询 `All=true`，再次核对返回标签。任何 worker/tool 容器，包括 created、exited、dead 等非运行状态，都会阻止恢复；不能只信已过期的数据库资源台账。缺少查询能力或 Docker 不可达也必须拒绝。调用方在检查点助手前后分别检查真实资源静默，助手自身不会被误算为旧 Worker。

## 模块验证与构建记录

生产 Agent 镜像为 `sha256:5df4a8632bdfb50f1c7942d44ebb9f4495e0636737809e9b63052301b1ba3ece`。构建记录：`artifacts/validation/s5-agent-image-20261015T090710Z.json`。S5 改动只涉及控制边界，没有改变财务计算、白名单、数字和引用校验。

`scripts/check_agent_workflow.py --stage S5` 在真正的 Linux Agent 镜像内、network none 下运行 17 项工作流测试和 7 项 S5 控制测试，24 项全部执行、零跳过。覆盖首次取数前暂停、模型回复后暂停、pending effect 间隙、恢复新许可、冻结输入与预算保持、未知模型操作拒绝盲发、精确暂停信号、客户端关闭及只读摘要拒绝泄露/身份不符。初次记录为 `s5-agent-workflow-20261015T090738Z/manifest.json`；随后主机兼容条件调整后的同源码复验记录为 `artifacts/validation/s5-agent-workflow-20261015T092345Z/manifest.json`，同样 24 项通过、零跳过。

主机缺 `langgraph-checkpoint-postgres` 时，仅直接 patch PostgreSQL saver 的那一项显式跳过，其他 Agent 测试继续执行。该项在正式 Linux 镜像内必须实际通过，不能把主机 skip 当成通过；没有为测试安装全局依赖。

Go Worker 13 个顶层测试及 go vet 全部通过，最终源码记录为 `artifacts/validation/s5-worker-controlled-20261015T091707Z/manifest.json`。新增六项测试覆盖七键 paused 协议、受限只读容器、未知创建、摘要白名单、身份/清理失败，以及真实标签查询包含已退出资源。模块测试不是生产 Docker 故障恢复验收的替代品。

## 四个独立受控故障窗口

故障验证用独立派生镜像在 `/opt/finrun/python/sitecustomize.py` 安装测试覆盖层；生产镜像和基础验证器不变。覆盖层从当前完整 evidence catalog 选择合法 stop 和三条精确 observation，不构造 SDK、不读取真实 Key、不发网络请求。Go 仍会记录决定与解释两次模拟发送预算，报告模式必须为 mock，外部模型调用数为 0。

| profile | epoch 1 等待位置 | 用途 |
| --- | --- | --- |
| model_saved | Go 已保存 decide_1 模型回复、图节点尚未 checkpoint | 验证回复重用、不重发 |
| candidate_saved | Go 已接受 propose 候选、图节点尚未 checkpoint | 验证候选幂等与新 attempt 归属 |
| graph_done | run_workflow 已返回 done、Worker 尚未 stdout/退出 | 验证 done 检查点与候选接管 |
| model_pending | Go 已登记 model_begin、模型替身尚未产生任何回复 | 验证未知结果阻止恢复、预算不退 |

每个 profile 的首个指定窗口在 stderr 发固定 JSON 标记并等待 60 秒；epoch 2 和只读 inspect 不会等待。前三种由不变的 `tests/fixtures/s5_sitecustomize.py` 与 `scripts/build_stage5_controlled_agents.py` 构建，记录为 `s5-controlled-images-20261015T091449Z.json`，离线烟测为 `s5-controlled-smoke-20261015T091623Z.json`。

第四种独立追加 `tests/fixtures/s5_pending_sitecustomize.py`，用 `scripts/build_stage5_pending_agent.py` 构建，未改原模板及原三个 tag。镜像 `finrun-agent:s5-controlled-model_pending` 的内容 id 为 `sha256:8d8668a62738caf3cb91004c62b1a4cda5749397b79695170450fb90ac51b901`，构建记录为 `s5-pending-image-20261015T092207Z.json`。`scripts/check_stage5_pending_agent.py` 的无网络烟测确认：等待发生时 Go action 恰好只有 model_begin，没有 finish/error；epoch 2 无等待并可走正常 begin/finish；严格 stop 与三条 claims 通过，SDK 未构造，原生产及三个受控 tag 均未变化。记录为 `s5-pending-smoke-20261015T092310Z.json`。

这些离线烟测仅证明覆盖层位置及输出合法性。实际 KillWorker、Go 重启、同 run 恢复、单报告发布、未知模型恢复 409、预算/slot 和退出清理结果，必须查看 root 的 S5 Docker 集成验收记录，不能据此提前宣称已通过。
