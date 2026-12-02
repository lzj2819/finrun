# S3 用户 API 与持久会话

日期：2026-10-15。代码：`internal/taskapi`。本模块已完成 HTTP 合同测试与本机 PostgreSQL 会话测试；完整 Runtime 的验收范围以 [STATUS](../STATUS.md) 和 S3 总体验收记录为准。

## 已实现行为

服务端配置两个稳定演示用户 `local-a`、`local-b`，每个用户对应一段至少 32 字符的独立访问口令。口令由启动配置传入；缺失、重复身份或格式无效时 `New` 拒绝初始化。用户通过口令登录，无需注册用户或数据库密码。口令不能写入代码、事件、日志或证据文件。

登录生成互相独立的 256 位随机 session 与 CSRF token。session 原文仅放在 `HttpOnly` Cookie；CSRF 原文放在同源可读 Cookie 和登录响应，供浏览器请求头使用。PostgreSQL 的 `app.api_sessions` **仅持有 SHA-256 摘要、稳定用户 ID 和到期时间**，不保存原始口令或 token。会话默认有效 24 小时；有效期固定，不因查询任务而无限滑动。退出删除数据库会话并清空 Cookie；再次登录会撤销该浏览器已有会话。

所有 Cookie 均为 `Path=/`、`SameSite=Strict`，不设置共享 Domain。本机 HTTP 仅允许 localhost/loopback 域名；HTTPS 配置必须启用 Secure Cookie。请求 Host 必须与启动时设置的精确来源一致，防止本机服务被其他域名访问。部署入口仍应按总体架构只绑定 `127.0.0.1`。

## HTTP 合同

| 方法与路径 | 输入/行为 | 成功状态 |
| --- | --- | --- |
| `POST /v1/sessions` | JSON `access_token`；校验同源 Origin；签发会话 | 201，返回 `user_id`、`csrf_token`、`expires_at` |
| `DELETE /v1/sessions` | 校验会话、Origin 与 CSRF；撤销会话 | 204 |
| `GET /v1/me` | 查询当前稳定用户与会话有效期；不返回 session/摘要 | 200 |
| `POST /v1/runs` | JSON `code`、`source_mode`、`request_key` | 新建 202；相同输入幂等重放 200 |
| `GET /v1/runs` | 当前用户任务，`limit=1..100`，默认 50 | 200，`runs` 数组 |
| `GET /v1/runs/{id}` | 当前用户单任务 | 200 |
| `GET /v1/runs/{id}/events` | `after` 非负序号、`limit=1..100`；按仓储返回增量过程记录 | 200，`events` 数组 |
| `GET /v1/runs/{id}/artifacts/{digest}` | 当前用户该任务登记的不可变工件 | 200，以附件下载 |

请求幂等键冲突返回 409，20 个待运行名额已满返回 429，数据库不可用返回不含内部详情的 503。任务 ID 不存在与属于其他用户统一为 404；空事件数组不能绕过任务归属检查。

当前任务列表只支持最近最多 100 条。`before` 非空明确返回 400，尚未声称支持翻页游标；事件提供序号增量读取。S3 不开放暂停、恢复、取消、正式报告发布或监测修改入口，这些接口待对应执行协议实现后接入。

## 身份、输入与工件边界

- 任务仓储每个读写方法显式接收服务端会话中的 owner。请求体不接受 `owner`、`owner_id` 等自填用户字段；用户访问口令不能用于内部 Worker/attempt API。
- JSON 输入上限 4 KiB，只接受 UTF-8、单个 JSON 对象、字段名大小写精确匹配、无额外字段、无重复键。拒绝嵌套过深结构与非 JSON 媒体类型。所有格式检查在创建任务之前完成。
- 股票代码接受六位数字、`SH600519`、`600519.SH` 等沪深标记格式，去除两侧空白并统一标记大小写；前后同时标记且冲突时拒绝。入库规范代码为六位字符串，保留前导零，交易所提示单独保留到任务输入并交来源身份核对，不在提交时猜测上市身份或金融行业。`online` 的证券类型与报告有效性由数据服务判断；`sample` 只接受无交易所标记的预置虚构代码 `000000`，不会替代失败的联网请求。
- 所有变更请求都需要单个、精确匹配服务来源的 Origin。登录后的变更还需要 `X-CSRF-Token` 与 CSRF Cookie 相同，且其摘要匹配该会话的数据库记录。缺少或重复 Cookie/Header、跨会话 CSRF 均失败。
- 工件下载必须同时满足 owner、run 和该 run 已登记 digest 三个约束；仅猜到或知道其他任务的 digest 不构成授权。API 再验证内容 digest，最多输出 32 MiB，返回附件与 `nosniff`，不把来源 HTML 当作同源可执行页面。
- 响应均禁止缓存；底层连接字符串、数据库错误与凭据不会通过 HTTP 错误文本暴露。

## 会话数据库与实现接口

`SessionRepository` 只有 `Save/Get/Delete` 三个方法，参数中的 token 与 CSRF 均为摘要。`PGSessionRepository.Migrate` 以事务创建 `app.api_sessions`，并使用与任务仓储相同的 `pg_advisory_xact_lock(723906130)`，防止新数据库上两个进程同时创建 `app` schema 的系统目录竞争。会话插入不覆盖已有摘要；查询排除已过期行；退出删除指定摘要。

`Store` 是 HTTP 到任务仓储的窄接口：`Submit/List/Get/Events/Artifact`。Root Runtime 的适配器负责数据库字段投影与错误转换。任务和事件可见性由数据库 owner 条件决定；工件读取必须先完成 run-digest 登记检查，然后才读不可变对象。

## 验证结果与复现

本模块 **10 个 HTTP 顶层测试通过**，包括两用户的列表、详情、事件和工件隔离，未知/别人对象同样 404；Origin/CSRF 拒绝；重复键、额外用户字段、无效代码不创建任务；沪深交易所标记规范化并保留提示；幂等重放/冲突/队列满状态；会话重建与退出；精确 Host；工件内容损坏拒绝。这里使用内存替身验证 HTTP 合同，数据库队列的并发语义另由 taskstore 集成测试验证。

**1 个真实 PostgreSQL 测试通过**：仅创建本测试随机摘要的会话，两个独立连接池/仓储重连读取保持身份与 CSRF 摘要；重复摘要插入被拒绝；删除即时失效；过期会话不可读；非法 owner 不能保存。测试只删除自己创建的随机会话，不清空公共表。HTTP 处理器重新创建时继续复用仓储的行为也有单独测试。完整服务进程重启后的 API 保留行为由总体 S3 集成验收覆盖。

本地普通检查：

```powershell
$env:GOPROXY = 'off'
& .\scripts\go.ps1 test ./internal/taskapi -count=1
```

真实数据库测试需要向进程注入 `FINRUN_S3_TEST_DSN`，不将其输出或写入共享证据；未设置时该测试明确 skip，不能计为数据库验收通过。

```powershell
& .\scripts\go.ps1 test ./internal/taskapi -run TestPostgresSessionsSurviveRepositoryRestart -count=1 -v
```

首次真实验证在受限本机网络环境遇到连接错误，使用允许连接本机项目数据库的执行环境后通过。另修正一处测试误判：PostgreSQL 时间戳的时区对象可与输入不同，应以同一时刻比较，而非 `time.Time` 对象结构相等。未改变会话有效期或存储语义。
