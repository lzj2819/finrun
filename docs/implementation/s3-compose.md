# S3 完整 Compose 的运行与验收

日期：2026-10-15。入口：[compose.runtime.yaml](../../deploy/compose.runtime.yaml)；验证脚本：[check_stage3_compose.py](../../scripts/check_stage3_compose.py)。完整阶段状态以 [STATUS](../STATUS.md) 为准。

**最终真实验收通过：28 项检查，两个真实 Worker 实例；三服务停止并清理确认，数据卷保留。** 证据：`artifacts/validation/s3-compose-20261015T065206Z/manifest.json`。

## 拓扑与启动条件

Compose 管理 `runtime`、`finance-data` 和 `postgres` 三个常驻服务。只有 Runtime 发布宿主 `127.0.0.1:8080`，数据服务与数据库只有内部网络端口。业务网络名固定为 `finrun_runtime`，动态 Worker 通过 `http://runtime:8080` 访问当前 attempt 的受控内部协议。计算工具继续使用独立禁网容器。

PostgreSQL 使用持久卷，财报快照和中间结果保存在仅 Runtime 挂载的工件卷。Runtime 是可信 Docker 管理进程，挂载 Linux Docker socket；数据服务、Worker 和计算工具均不挂载该 socket。数据服务无模型 Key，S3 Worker 也尚不接入模型。Worker 实际环境以固定基础镜像公开常量和固定运行变量为准；基础镜像中的 `GPG_KEY` 是公开的 Python 签名公钥，不是模型服务凭据。

启动镜像必须已存在于本机，验证脚本将各标签解析并核对为固定 Linux/amd64 内容 ID，再注入 Compose；`pull_policy: never` 避免静默拉取变更镜像。PostgreSQL 健康检查执行目标数据库的 `SELECT 1`；数据服务健康后 Runtime 才启动。Runtime 自身只有完成数据库迁移、单实例锁与旧资源对账后才显示 ready。

## 默认真实验收

```powershell
python scripts/check_stage3_compose.py
```

运行前需要 Docker Desktop Linux Engine，以及已构建的 `finrun-runtime:s3`、`finrun-data:s2`、`finrun-worker:s3`、`finrun-tools:s1` 和本机已核对的 `postgres:16-alpine`。

脚本首先检查不存在 `com.docker.compose.project=finrun` 的既有容器、固定名称网络与占用的 8080 端口；存在时明确退出，不停止用户已有服务。它为本轮生成新的用户访问口令、服务 token 和数据库口令，只通过子进程环境注入；不读取用户 `.env`、不调用模型、不保存或输出展开后的 Compose 配置。传入显式空 env-file，防止 Compose 自动加载 `.env`。

每轮创建随机命名的独立数据库与工件卷。检查内容包括：

- 三服务真实健康，宿主只发布 Runtime 的 loopback 8080；
- 两用户登录，分别提交虚构样例和 `SH600519` 真实联网任务；
- 两任务均获得冻结快照、固定计算结果和 `checkpoint_ready` 中间候选，候选明确 `formal_report=false`；
- 跨用户任务读取被隐藏；
- 在真实执行时观察 Worker 的非 root、根文件系统只读、无宿主挂载、无 Docker socket，以及未注入模型/数据库/用户凭据；
- Worker 与工具容器执行后已清理。

默认验收结束后，脚本核对本轮标签归属，先停止服务并检查实际退出状态，再执行 `compose down`；不会使用 `-v`，数据库与工件卷保留。JSON 记录位于 `artifacts/validation/s3-compose-<UTC时间>/manifest.json`，包含镜像 ID、端口策略、任务状态、实际 Worker 策略和停止/清理证据，不含口令、Cookie、CSRF 或原始环境值。失败记录也保留，不改写为通过。

金融来源需要代理时，脚本只复用当前系统已有的 HTTP/HTTPS 代理到数据服务子进程，将 loopback 代理地址改为容器可访问的 `host.docker.internal`；不修改系统代理或 Docker 设置。手动部署可以通过 `FINRUN_SOURCE_HTTP_PROXY` / `FINRUN_SOURCE_HTTPS_PROXY` 指定这一受控来源通道。记录只说明是否使用及协议，不保存代理地址或凭据。

## 保留服务供 API 联调

`--keep` 要求调用者事先在当前进程环境配置两组不同、32～128 位 URL-safe 的 `FINRUN_USER_A_TOKEN`、`FINRUN_USER_B_TOKEN`，方便后续登录。仅把这些显式指定的用户口令用于用户身份；其他内部凭据仍由本轮生成。

```powershell
python scripts/check_stage3_compose.py --keep
```

只有验收通过才会保留服务。脚本同时输出一个不含凭据的 Compose 停止文件及完整停止命令；用该命令可在后续终端停止服务并保留数据卷，无需重建临时数据库口令。停止文件只用于生命周期管理，不能用于重新创建完整服务。当前 S3 提供 API，网页控制台在后续阶段实现。

## 验证中发现的边界

早期验证器使用了带点的随机 deployment ID，触发 Worker 已有的身份格式检查；已改用允许的连字符格式。另一次过严的环境检查把官方基础镜像公开签名公钥误判为凭据；现按固定基础镜像的公开常量精确比较，仍拒绝额外的模型或数据库环境变量。两类失败均已停止、清理容器并保留历史记录。

`SH600519` 的真实入口还用于检验公共 API、任务持久化与数据服务之间是否完整保留交易所提示，避免只验证六位代码而漏掉跨组件合同差异。任何来源拒绝或传输故障均须保留失败，不以样例补位。

这项实际验证发现数据服务 operation admission 仍只接受六位代码，与其来源适配器支持沪深标记的行为不一致：合法 `600519.SH` 在创建操作前被 422 拒绝，Runtime 随后查询/取消不存在的操作，错误保留为未知执行。已统一 operation 的格式检查，保留交易所提示；Runtime 对同一数据实例明确确认的输入校验拒绝单独记录“未获准创建”，传输超时、冲突、未知状态仍不视为退出证明。修复经相关回归与上述最终 Compose 真实调用验证；历史失败记录保留。

本轮最终镜像：

| 单元 | 实际固定内容 ID |
| --- | --- |
| Runtime | `sha256:26e1fcc99b033dba0ef2deb5c00060ac8fc5c716d5a8acb97f460ef46478af5a` |
| 数据服务 | `sha256:b03b6984b46e291962e1fc9fc981e095b96863efe22aeab725fe81096a2622cd` |
| Worker | `sha256:155ae72e82fb6a45274b364b944d38d7f81669b5b625d7de5ee6cf741137a107` |
| 固定工具 | `sha256:58e5c4cdb49b53526c53703f8a58589cc4cb88e4b401d30903e5cc84b3c125f4` |
| PostgreSQL 16 | `sha256:57c72fd2a128e416c7fcc499958864df5301e940bca0a56f58fddf30ffc07777` |

该证据覆盖完整 Compose 启停与 S3 中间候选闭环，不代表 S4 模型/图工作流、S5 检查点暂停恢复或完整金融报告已完成。
