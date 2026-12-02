# S3 可信 Worker 与 Docker 生命周期

日期：2026-10-15。范围：动态可信执行驱动、固定内部回调、退出/清理证据和按持久意图对账。完整任务阶段验收以 S3 总验收记录为准。

## 执行合同

每个 attempt 对应一个 `finrun-worker-<attempt_id>` 容器；`internal/worker.Name` 是控制器保存启动意图和查找丢失 create 响应时共同使用的名称函数。Go 先持久化意图，再 `Start`。镜像配置来自本机部署，必须是 content-addressed image ID 或 repository digest；用户和模型不能指定镜像、命令、网络或挂载。

容器以单次 newline JSON stdin 接收 `protocol_version=1、run_id、attempt_id、epoch、attempt_token、go_url`，最多 16 KiB。不需要关闭 stdin，凭证不进入镜像、环境变量、容器标签、业务数据库明文或日志。Python 验证固定 HTTP origin（显式端口、无 userinfo/path/query/fragment），不读取代理环境变量、不跟随跳转、不自动重试。

Worker 串行执行以下步骤，每次都携带 `Authorization: Bearer <attempt_token>` 和 `X-FinRun-Epoch`：

| 调用 | 请求 | 成功响应 |
| --- | --- | --- |
| `POST /internal/v1/attempts/{attempt_id}/steps/fetch` | `{}` | `{snapshot_id, snapshot_hash}` |
| `.../steps/metrics` | `{}` | `{metrics_ref}` |
| `.../steps/candidate` | 前两步三个固定引用 | `{accepted:true}` |

Go 检查当前 attempt/epoch/令牌、执行来源操作、冻结快照、执行白名单计算工具、保存引用并接收 candidate；Worker 无权改任务状态。步骤拒绝或协议异常立即退出，不发送后续请求。每个 HTTP 响应限 64 KiB；socket timeout 分别 300/45/15 秒，整个 attempt 的活跃时间与硬终止由 Go 的 10 分钟预算控制。

最后 stdout 只返回协议版本、run/attempt 身份、`candidate_submitted` 与三个引用。stderr 只写固定错误码，不写异常原文、响应正文、凭证或 URL。Go 对 summary 检查身份、字段、hash、单对象和重复 key，Docker stdout+stderr 合计限 128 KiB，并在读取 payload 前拒绝 oversized frame。此 summary 只说明候选提交完成，不能推导正式报告成功。

S3 的 `checkpoint_ready` 保存的是已冻结输入、已执行工具和 candidate 的业务记录，不是 LangGraph checkpoint。S4 引入真实图与模型，S5 才验收图级暂停恢复；本驱动不伪造图中断或模型调用。

## 容器策略与退出核查

- 固定 `python -m finrun_worker`，UID/GID 10001，rootfs 只读、drop ALL capabilities、no-new-privileges、Docker 默认 seccomp。
- CPU 1 核、内存与 swap 合计上限 512 MiB、pids 64、`/tmp` 32 MiB、shm 8 MiB，均无 host bind 或 artifact/socket 挂载。
- 使用 bridge 或本项目业务网络；禁止 host/none 网络配置。S3 Worker 需要访问 Go，计算工具仍完全禁网。Worker 网络不是细粒度出口防火墙，可信代码不等于执行任意不可信 Python。
- `restart=no`、daemon 日志关闭。attempt 令牌只经 stdin，一次执行后失效；重启不会自动重新发送 bootstrap。

`Start` 顺序为 Create → Attach → Start → 单帧 bootstrap → 有界 Inspect，返回 Docker StartedAt 供父控制器精确记账；成功后才调用 `Session.Wait`。Wait 用 Docker `not-running`（Start 已成功，既能覆盖快退出也能等待运行中容器），同时收集受限输出，再用 Inspect 确认 Running/Restarting/Paused/Pid 均已退出，核对 Wait/Inspect exit code 与 OOM。

`Wait` 返回不等于删除；调用者必须在任何成功/失败路径显式调用 `StopAndRemove`，并保存结果。其有界停止（1 秒宽限）、必要时 kill、Inspect 退出、非 force remove、再次确认 404。取消 HTTP/关闭 attach 都不能作为退出证据。清理失败保留错误与未完成标记，不能释放执行位。

所有 Inspect/Stop/Remove 均按数据库给定意图匹配项目、component、deployment、run、attempt、epoch、image 标签和 Config.Image，不根据扫描到的陌生资源猜归属。没有该部署数据库意图的资源不由此模块接管。

单次 Inspect 404 是“此刻名称不存在”，不是“之前超时的 create 永远不会完成”。父控制器必须保留 `CreationOutcomeUnknown` 和执行位，再进行对账；此模块不会把 Docker 不可达当作退出。

## 工具的持久物理身份

S3 给既有沙箱增加 `sandbox.Scope{DeploymentID,RunID,AttemptID,ExecutionID}`、`RunScoped` 和 `ReconcileScoped`。Go 将 ExecutionID 先记到 operation 台账，再创建 `finrun-tool-<execution_id>`，新增精确归属标签。原 `Run` 的随机身份与 S1 限额保持一致。

`ReconcileScoped` 只操作标签与镜像完全一致的容器；对于丢失 create 响应后的 404，保留 UNKNOWN，不假称已退出。工具真实参数、白名单、工具最大 30 秒、禁网和其他隔离策略没有放宽。

## 构建与已执行检查

`python scripts/build_worker_image.py` 读取已核实的本地 Python 3.12.13 基础 image ID；只复制 `python/finrun_worker/*.py`。使用从未启动的唯一标签 builder + 源码 tar + commit，避免构建器把本地 config digest 当作 registry manifest。没有 registry 访问、依赖安装或 Docker 全局配置修改。正常 Dockerfile 也保留在 `deploy/Dockerfile.worker`；使用它时应由部署提供核实过的基础 repository manifest digest。

已执行：

- 7 项 Python driver 测试通过：严格 bootstrap、origin/token/epoch 边界、固定步骤顺序、无重试、坏引用拒绝、无跳转、CLI 不回显凭证。
- 7 项 Go worker 测试通过：固定策略与单帧输入、实际等待协议、取消后仍需明确停止、foreign owner/image/epoch 拒绝、未知 create/不可达、删除失败、summary/oversized frame。
- 3 项新增 scoped sandbox 测试通过：持久身份标签、拒绝错误 deployment、未知 create 的 404 不结算；既有 sandbox 测试通过。
- 本机 Docker 构建通过，镜像 `finrun-worker:s3` = `sha256:155ae72e82fb6a45274b364b944d38d7f81669b5b625d7de5ee6cf741137a107`；builder 确认已移除。原始证据：`artifacts/validation/s3-worker-image-20261015T061137Z.json`。

最初普通沙箱访问 Docker pipe 返回 permission denied，保留失败记录 `s3-worker-image-20261015T061049Z.json`；使用本次授权的精确构建脚本执行权限后成功。该环境权限问题不是 Docker 引擎故障。

离线模块测试和 image 构建不能替代真实任务端到端验收。S3 总验收需另验证 PostgreSQL、回调权限、实际动态 Worker→数据→工具→candidate、控制器重启、未知资源阻塞与清理证据。
