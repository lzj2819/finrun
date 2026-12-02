# S4 独立本机集成服务

日期：2026-10-15。准备、重启和清理由 `scripts/stage4_services.py` 实现。部署目标是现有 Docker Desktop Linux Engine；不修改全局代理、Docker 配置或已有 S3 数据。

本次 S4 总体验收已通过，三个常驻服务已确认退出并删除，数据库与工件 named volumes 保留。最终证据与当前源码匹配，见 [S4验收](s4-validation.md) 与 [汇总JSON](../evidence/s4-20261015.json)。S4 实测使用本脚本管理三服务；既有 Compose 文件对应 S3，未将其计为 S4 Compose 验收。

## 服务与凭证边界

每次 `start` 使用随机 uid，创建 `finrun_s4_<uid>` 网络、PostgreSQL 和工件两个 named volume，以及 PostgreSQL、finance-data、Runtime 三个容器。容器、网络、卷都标记 `io.finrun.project=finrun` 与本次 `io.finrun.validation=<uid>`。

- PostgreSQL 使用已在本机验证的 16-alpine 内容 ID，网络别名 `postgres`；宿主仅发布随机 loopback 端口供真实 Go 数据库回归。
- 数据服务从本机 `finrun-data:s2` 解析固定内容 ID，别名 `finance-data`，不发布宿主端口。必要时使用现有系统代理，并只在该子进程内将 loopback 代理地址映射为 `host.docker.internal`。
- Runtime 每代从 `finrun-runtime:s4` 解析内容 ID，别名 `runtime`，宿主仅发布 `127.0.0.1:8080`，挂 Docker socket 和专属工件卷。`FINRUN_AGENT_ENABLED=1`，工具与 Agent 分别从本机 `finrun-tools:s1`、`finrun-agent:s4` 解析内容 ID。
- 生成的登录 token、内部服务 token 和数据库 DSN 存在忽略的 `.cache/s4-validation.json`，不得当成验收结果展示或提交。此文件没有用户模型 Key，只有模型名称。模型 Key 由程序调用 `model_settings.load()` 读取并直接传给 Runtime 子进程环境；启动命令只使用 `--env` 名称。脚本不会把 Key、原始 Docker `Config.Env`、完整环境或带环境值的命令写入证据。
- Agent 启动的凭证、检查点连接和模型配置仍通过受控 stdin bootstrap 交付。本脚本的 `checkpoint.setup/inspect` 临时 Agent 也只从 stdin 接收连接信息，无 Docker socket、无模型 Key 环境。

## Checkpointer 角色隔离

`finrun` 是 Go app schema 的可信数据库身份。脚本另建 `cp_owner` 迁移身份和 `cp_worker` 运行身份，均不具备 superuser、createdb、createrole 权限。

`langgraph` schema 归 `cp_owner`，由临时 Agent 使用官方 `AsyncPostgresSaver.setup()` 初始化。`cp_worker` 只有 schema USAGE、表 SELECT/INSERT/UPDATE/DELETE，以及 sequence USAGE/SELECT/UPDATE；不能在 `langgraph/public` 建表、不能建 schema，不能读写 `app`。默认权限仅对 `cp_owner` 在 `langgraph` 创建的对象授予 DML。运行时 saver DSN 明确携带 `search_path=langgraph`；运行中的 Agent 不执行 setup。

准备过程实测 Worker 读取 saver 表、DML 与 sequence 权限，以及 app 读写/三个 CREATE 路径拒绝；检查四张 saver 表的 owner。只有全部通过才启动 Runtime。权限探针表随后删除，结果布尔值写入 `s4-services-*.json`，不记录数据库凭证。

## 使用与重启

首次准备需要本机已验证基础镜像、数据镜像、项目 Go 工具链与模块缓存、Agent wheel 缓存，以及本机 `.env` 中已配置的 DeepSeek Key。修改源码后，按对应入口重建镜像：

```text
C:/Python314/python.exe scripts/build_tool_images.py --target tools
C:/Python314/python.exe scripts/build_agent_image.py
C:/Python314/python.exe scripts/build_runtime_image.py --stage S4
```

Runtime 构建必须指定 `--stage S4`，该脚本默认阶段为 S3。

```text
C:/Python314/python.exe scripts/stage4_services.py start --variant cashflow
C:/Python314/python.exe scripts/stage4_services.py restart --variant debt
C:/Python314/python.exe scripts/stage4_services.py cleanup
```

`start` 成功后打开 `http://127.0.0.1:8080`。用户本人在本机打开忽略文件 `.cache/s4-validation.json`，选择 `user_a_token` 或 `user_b_token` 复制到登录页；不要发送到聊天或共享文档。登录页不需要 DeepSeek Key，Key 继续保存在本机 `.env`。`start` 创建新的随机验证部署；`restart` 在同一现存部署内保留数据库、工件、用户登录凭证和历史。

也可由验证程序 import 后调用：

```python
cfg = start()
cfg = restart(variant="debt", invalid_key=False)
checkpoint = checkpoint_inspect(run_id)
result = cleanup()
```

`load_config()` 供验证程序取得生成的本地凭证；不得直接打印返回值。`psql(sql, role="finrun", cfg=cfg, check=True)` 只连接本次归属已经核对的 PostgreSQL，可供固定验证 SQL 使用；其原始结果也不应包含或打印凭据。

`restart` 只在数据库没有 active attempt、没有 queued 任务且部署没有残留 Worker/工具容器时执行。先校验本地配置与镜像，再停止并删除旧 Runtime，二次核对空闲后，使用同一 PostgreSQL 与工件卷启动新代，避免两个 controller 同时运行。每代重新解析最新本机 Runtime、Agent 与工具内容 ID，不重复 saver setup。`cashflow/debt` 通过 `FINRUN_SAMPLE_VARIANT` 选择受控样例；`--invalid-key` 仅给 Runtime 注入生成的无效 Key，用于有界认证失败实验，不更改本机真实配置。

若已存在未清理的 `.cache/s4-validation.json`，`start` 明确拒绝覆盖。准备失败时记录已有资源到私有 cache，可运行同一 `cleanup` 清理。模型 Key 格式、镜像或运行端口有问题会返回固定错误码，不打印原始进程环境或外部错误文本。

## 清理与证据

清理先确认没有本部署 Worker/工具资源，停止 Runtime，二次核查资源和数据库空闲，再逐个验证 uid/project 标签、确认退出并删除服务；只有本次标签的空网络会移除。无法确认退出、仍有 active 任务或残留子资源时拒绝继续，保留可供对账的状态。

默认保留 PostgreSQL 与工件 named volumes，证据中列出它们的名称。没有递归删除用户目录，也不删除其他验证或用户的 Docker 资源。`artifacts/validation/s4-services-*.json`、`s4-restart-*.json` 与 `s4-cleanup-*.json` 只包含固定镜像 ID、资源 ID、准备/权限/退出结果；真实完整模型与 API 验收由 S4 总体验收脚本记录。

首次真实启动证据为 `artifacts/validation/s4-services-20261015T075701Z.json`。PostgreSQL 16.14、8 项数据库角色隔离、saver setup 与 Runtime readiness 均已确认；setup 临时 Agent 已确认退出并删除。该早期镜像记录保留，最终验收使用 Runtime `sha256:f314e910cfac44fad03c09f3c63c89278163a52935b6d01dfdae07afc2d2648c`、Agent `sha256:5175a1f8cad08a88cdb00a9e0c9c2963d69e6b3a5435e79aab3ca2d07f3bd284` 与工具 `sha256:86029ada9b5f37536374e8521bb6116a33af025239a89f2019825a5b6030e548`。每个最终 live run 都记录实际 deployment 与 Worker inspect，直接关联这些固定内容。准备服务不会主动调用模型；模型请求由 S4 总体验收明确计数。

最终清理证据为 `artifacts/validation/s4-cleanup-20261015T084354Z.json`：Runtime、finance-data、PostgreSQL 三个服务均确认退出后移除，保留 `finrun-s4-pgdata-42b9b2009476` 和 `finrun-s4-artifacts-42b9b2009476`。这不删除持久历史。最终模型秘密边界检查在全部 live 与实际浏览器完成后运行，3 项均通过、扫描 1,743,426 字节 checkpoint，没有输出真实 Key。

## 主机回归

`C:/Python314/python.exe scripts/check_stage4.py` 使用这套服务的生成 DSN 运行全部主机 Python、全部 Go package 和 `go vet`，不读取模型配置，并从测试子环境移除继承的模型凭证。每个数据库测试只清理其随机 deployment；脚本前后检查已有集成 run 仍存在。源码、测试、页面和依赖文件记录开始与结束 SHA-256；发生变化则验收失败。输出只保存脱敏原始测试日志，不保存 DSN、服务 token 或登录 token。

最终主机回归：`artifacts/validation/s4-regression-20261015T083128Z/manifest.json`，Python 141 项全部通过，0 skip；Go 72 个顶层测试通过，仅 opt-in 的 `TestDockerResourceProbes` 明确 skip；`go vet` exit0。23 项实际 PostgreSQL 测试包含 `TestPGAgentModelPermitAndReceiptReuse`，源码起止 hash 未改变，既有集成 run 保留。最终 Agent 镜像内的 17 项受控工作流也全部执行、0 skip。实际 Docker 任务/模型与浏览器证据单独记录，这些受控回归不增加真实模型或来源请求。

早期完整回归 `artifacts/validation/s4-regression-20261015T080933Z/manifest.json` 的 136 项与后续迭代均保留；当时主机已有 Agent 依赖，12 项工作流实际通过，不将其写成跳过。
