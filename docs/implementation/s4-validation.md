# S4 Agent 与正式报告验收

日期：2026-10-15。**S4 验收通过。** 最终 v0.5 在三家公司在线完整链、两种真实模型补充工具轨迹、无效 Key 负例、实际浏览器和秘密边界检查中通过。四个 live suite 共 95 项断言，六个任务产生五份正式报告及一次预期鉴权失败；另一个实际网页表单提交的在线任务也成功发布。最终镜像、源码 hash 和原始记录见 [s4-20261015.json](../evidence/s4-20261015.json)。

## 本阶段交付边界

S4 在持久任务 Runtime 上增加 LangGraph 串行图、固定 gate 与数据库步骤许可、真实 DeepSeek 决策、两种固定补充工具、证据约束的报告 claims、唯一正式报告发布，以及本地网页与 JSON/Markdown 导出。

研究输入仍区分 `online` 与显式 `sample`。基础六指标与四条规则由 Decimal 程序计算；模型根据证据决定是否调用现金流质量或负债分析工具，最多两轮、两个不同工具；真实发送前先由 Go 预留 operation 和 run 累计预算，最多六次，SDK 隐藏重试关闭。工具不执行模型生成的任意代码。

正式报告由 Go 隔离复核绑定快照的数值、方向与 evidence ID 后生成，不能直接发布模型文本。图只提交候选，可信控制器确认 Worker 和子执行已结束清理后，才在同一事务中写唯一报告、run 成功状态、事件和执行位释放。模型失败、错误 claims、未知退出或超时不能伪装成 partial 成功。

公开暂停、取消、同 run 的新 attempt 恢复、监测订阅分别由 S5/S6 实现；已有同步 checkpoint 与只读 inspect 不代表这些阶段已验收。

## 证据分层

下表对应本阶段最终选定证据。主机测试、独立组件实验、受控镜像和真实执行分层记录，数量不相加为“唯一测试数”。

| 层次 | 已取得结果 | 实际证明及边界 |
| --- | --- | --- |
| 最小依赖与持久 gate | 8 项真实 PostgreSQL/Linux 探针通过 | gate 先持久化、恢复 gate 后副作用前崩溃窗口、新身份重授权、秘密不进 checkpoint、重连保留；未发送模型请求 |
| 许可与正式发布账本 | 19 项独立 taskstore 测试通过，0 skip | 真实 v2→v3 迁移、24 并发 gate、16 并发发布、最后事件写入故障导致整个发布回滚、owner/epoch/UNKNOWN/预算约束 |
| Checkpointer 数据库角色 | 8 项实测通过 | 独立迁移身份拥有 langgraph，运行身份仅 DML/sequence，不能读写 app 或建对象 |
| 主机全量回归 | 最终 v0.5 为 Python 141、Go 72 项通过，Go 专用 Docker 探针 1 项明确 skip，vet 通过 | `s4-regression-20261015T083128Z/manifest.json`；源码起止 hash 不变，23 个真实 PostgreSQL 测试执行，外部源/模型使用受控替身 |
| 打包 Agent 的禁网工作流 | 最终包 17 项通过、0 skip | `s4-agent-workflow-20261015T083318Z/manifest.json`；官方图/SDK 在实际 Linux 镜像运行，验证 stop、两轮工具消息、预算、严格 claims、检查点间隙复用、SDK index 规范化与动态证据命名空间 |
| 金融计算与报告约束 | 补充工具 8 项、报告验证 13 项通过 | 现金流差额、同期负债率变化、不可比/缺失、严格证据、数值篡改拒绝与转义；属于主机回归的一部分 |
| 网页路由与受控交互 | 14 项 Node DOM/API 检查通过 | 登录、CSRF、样例/在线、报告/下载、轮询取消、文本转义、错误中文提示、迟到 401 身份隔离与期间标签；不是完整真实浏览器验收 |
| 真实浏览器 | 18 项实际交互通过，6 个附件 hash 核对通过 | 实际登录/刷新/提交/报告/下载、移动端、身份隔离、鉴权失败与 partial 展示；当前 JS/HTML/CSS 与部署镜像一致，截图不是唯一依据 |
| 模型秘密边界 | 最终 3 项通过，检查 1,743,426 字节 checkpoint 内容 | 模型 Key 不在持久 checkpoint 或服务 cache、example Key 已清空；扫描时间晚于全部选定 live 及浏览器结束，未输出实际 Key |
| 真实模型现金流样例 | 已通过 17 项，4 次模型发送预留 | `s4-live-20261015T083444Z/manifest.json`；真实模型选择现金流工具并正式发布，实际 Worker 政策与子资源清理通过 |
| 真实模型负债样例 | 17 项通过，3 次模型发送预留 | 真实模型选择负债工具并发布 partial 报告，明确借款/货币资金结构未覆盖；sample 标识保留 |
| 三家公司真实完整闭环 | 51 项通过，每家公司 3 次模型发送预留 | 600519、000858、300750 均 online、来源确认最新、真实模型解释、正式报告与持久图结束；600519 的 partial 不伪装为完整结构覆盖 |
| 无效模型 Key | 10 项通过，1 次发送预留 | 生成无效 Key 实际认证失败，分类为 MODEL_AUTHENTICATION、无正式报告、释放执行位 |
| 实际 Worker 政策与清理 | 六个选定 run 均 inspect 与清理通过 | 最终 Agent 内容 ID、非 root/只读/无挂载/环境无凭据、项目网络、capdrop/资源限制；每次终态后无残留 Worker/工具 |
| 服务退出 | 三个服务确认退出并删除，保留两个 named volume | Runtime、数据服务、PostgreSQL 均移除；持久数据库与工件数据没有被删除 |

首次主机 136 项记录以及后续 137、139、141 项记录都保留。首次当时 Agent 依赖实际可用，12 项 Agent 测试执行成功；不应写成“主机跳过 12 项”。最终 141 项包括新增工作流测试与 SDK/UI 修复，Agent 的 17 项同时在最终 Linux 镜像执行通过。

## 真实执行结果

现金流与负债受控样例分别使用真实模型和正常工具消息链，报告中保留所选工具的程序结果。模型合法地选择 stop 可发布严格报告；该运行不计为工具轨迹覆盖。生产路径没有强制 tool_choice 或替模型自动挑工具。

在线 suite 分别提交带 SH 限定、带 SZ 后缀与纯六位代码的三家公司。每次核查来源的 `source_confirmed_latest` 与公告链接、source_mode、冻结输入 hash、真实模型模式、唯一报告行/事件、JSON/Markdown 下载、跨用户报告隐藏、最终 graph `phase=done` 和空 next、执行位已释放。S2 三公司的财报原文口径核对独立保留，不把该历史审计算作本次真实模型成功。

无效 Key suite 只向该代 Runtime 注入程序生成的错误 Key，用户本机真实配置保留；实际分类为 `MODEL_AUTHENTICATION`，任务失败、report 返回未找到，模型和 Worker 本地执行收尾后释放名额。

每个 run 最多六次发送许可。预算边界与六次已用但有效结果仍可发布用真实数据库受控实验验证；live manifest 记录实际观察的发送预留次数，不把它当成供应商计费统计。

| Suite / 代码 | 模式与结果 | 工具路径 | 模型发送预留 |
| --- | --- | --- | --- |
| 现金流样例 | sample，正式 complete | cashflow_analysis | 4 |
| 600519 | online，正式 partial | cashflow_analysis、debt_analysis | 3 |
| 000858 | online，正式 complete | cashflow_analysis | 3 |
| 300750 | online，正式 complete | 有据停止，无补充工具 | 3 |
| 负债样例 | sample，正式 partial | debt_analysis | 3 |
| 无效 Key | sample，预期 failed，无报告 | 无补充工具 | 1 |

这六个 suite 任务共 17 次发送预留。实际浏览器随后通过表单另建一个 300750 online 任务，三次发送预留后发布 complete 报告；它独立记录，不混入上表六个任务或 95 项断言。

最终 live 原始记录依次为 `s4-live-20261015T083444Z/manifest.json`、`s4-live-20261015T083535Z/manifest.json`、`s4-live-20261015T083739Z/manifest.json`、`s4-live-20261015T083844Z/manifest.json`。实际浏览器记录为 `s4-web-browser-20261015.json`；页面 JavaScript 异常观察为 0，主动重启时的连接拒绝和预期跨用户 404 单独分类。桌面与移动端四张截图、两份浏览器下载文件均逐个重算 SHA-256 并纳入汇总。

最终 Runtime 为 `sha256:f314e910cfac44fad03c09f3c63c89278163a52935b6d01dfdae07afc2d2648c`，Agent 为 `sha256:5175a1f8cad08a88cdb00a9e0c9c2963d69e6b3a5435e79aab3ca2d07f3bd284`，工具为 `sha256:86029ada9b5f37536374e8521bb6116a33af025239a89f2019825a5b6030e548`。每个 live run 的 deployment 和 inspect 实际镜像均与最终构建记录相符。

## 失败记录与修复依据

失败证据保持原样，并由汇总索引给出路径与 SHA-256。最终 pass 不覆盖失败记录。

1. 第一个真实现金流样例调用三次模型后失败。两次解释均输出 21 条 observation，超过严格协议 1～12 条；提示未说明上限，纠正又丢失精确错误信息。补充上限、建议条数和具体路径/期望值反馈，保持生产验证器不变，不对模型输出截断。诊断副本只用于证明根因。
2. v0.2 真实样例的报告已通过严格校验并发布，但模型决定基础证据充分，没有选择现金流补充工具，因此该 suite 的工具轨迹检查失败。保留“报告成功”与“suite 未达标”的两个事实；v0.3 根据冻结初筛证据提供具体研究目标，仍由模型自主决策。
3. v0.3 随后实际生成合法现金流 tool call，SDK 的结构化 dump 附带 `index:0`，被旧协议 exact-keys 检查误拒绝；重试提示令模型转为 stop。修复将真实 SDK 消息规范化为受控业务字段，并加入真实 dump 的额外 index 回归，不放宽工具名、参数或证据验证。
4. v0.4 已实际选择并执行现金流工具，但第二轮 stop 使用工具原始简称，未使用最终 evidence catalog 的命名空间 ID；纠正仍缺少精确列表。记录保留在 `s4-live-20261015T082543Z/manifest.json`。v0.5 为每轮工具决策提供动态 catalog 与精确 allowed/invalid ID 反馈，保持严格引用核验；最终现金流真实 suite 已通过，不用别名容错伪造正确证据。
5. 网页静态检查发现初始 `/me` 或旧身份的迟到 401 可能清除之后建立的新会话；部分证据还被一概标为年初至今。修复请求代际、迟到响应处理与真实期间标签，并补充受控交互回归，最终 Node DOM 14 项通过。
6. Agent 源码更新后，打包镜像 provenance 检查曾明确失败。这是有效拒绝旧镜像的记录，随后须重新构建匹配镜像再运行 Linux 测试，不能改选旧 pass 掩盖。
7. 最终 Runtime 首次 Docker commit 等待 40 秒超时，保留 `s4-runtime-image-20261015T083227Z.json`；只将构建脚本等待上限改为 180 秒，生产源码不变，随后 `s4-runtime-image-20261015T083402Z.json` 构建通过。构建超时不算业务 Runtime 失败，也不删除该原始记录。

对应的首次失败记录包括 `s4-live-20261015T075907Z/manifest.json`、`s4-live-20261015T080808Z/manifest.json` 和 `s4-live-diagnostic-20261015T075907Z/diagnosis.json`。后续失败由汇总脚本扫描同类验收记录追加索引，不删除旧文件。

## 复现与汇总

运行环境、角色与服务管理见 [S4部署](s4-deploy.md)；图协议见 [S4 Agent](s4-agent.md)，发布事务见 [S4账本](s4-store.md)。模型 Key 由本机忽略配置读取，不在聊天、证据、日志或 Worker 环境中公开；不要打印 `.env`、私有验证 cache 或完整 Docker Config.Env。

```text
C:/Python314/python.exe scripts/build_tool_images.py --target tools
C:/Python314/python.exe scripts/build_agent_image.py
C:/Python314/python.exe scripts/build_runtime_image.py --stage S4
C:/Python314/python.exe scripts/stage4_services.py start --variant cashflow
C:/Python314/python.exe scripts/check_stage4.py
C:/Python314/python.exe scripts/check_agent_workflow.py
C:/Python314/python.exe scripts/check_stage4_live.py --suite cashflow
C:/Python314/python.exe scripts/check_stage4_live.py --suite online
C:/Python314/python.exe scripts/check_stage4_live.py --suite debt
C:/Python314/python.exe scripts/check_stage4_live.py --suite invalid-key
```

真实 live 命令会使用用户已授权配置并产生有上限的模型请求；纯主机与 Linux 受控测试不发送真实模型请求。已有服务时使用 `restart`，不要再次 `start` 覆盖同一验证配置。检查点 setup 仅在独立迁移身份下运行一次。

S4 实际验证使用上述脚本管理的三服务网络与命名卷；原有 Compose 文件是 S3 路径，不声称 S4 Compose overlay 已实测。日常本地使用可在 `start` 成功后打开 `http://127.0.0.1:8080`。用户本人在本机查看 `.cache/s4-validation.json`，只将自己选择身份的 `user_a_token` 或 `user_b_token` 复制到本地登录页；不要贴到聊天或共享文档。DeepSeek Key 保留在本机 `.env`，登录页面不需要模型 Key。

`scripts/summarize_stage4.py` 必须显式接收每个组件和各 live suite 的 manifest；它不会自动寻找“最近一次通过”来代替更新的失败。参数形如 `--component regression=artifacts/validation/.../manifest.json`、`--live cashflow=artifacts/validation/.../manifest.json`，可多次传入。`browser` 与 `secret_boundary` 是必需组件，不能用仅有 DOM 14 项代替真实浏览器。最终 live 每 run 的实际 deployment/Worker 政策直接与最终镜像关联，也可附 `--restart PATH`。`--draft` 只生成 pending 草稿；源码不匹配、suite 缺失、三家公司未成功、预期工具未实际出现、Key 负例或秘密边界不成立均不能最终 pass。

若保留本机演示服务，汇总使用 `--keep-services` 明确记录仍在运行；若关闭服务，先运行 `stage4_services.py cleanup`，给汇总传入 cleanup manifest。清理默认保留数据库与工件 named volumes。两种情况均不能声称持久数据已删除。

本次选择清理服务：`s4-cleanup-20261015T084354Z.json` 确认三个常驻服务退出并删除。数据库卷 `finrun-s4-pgdata-42b9b2009476` 与工件卷 `finrun-s4-artifacts-42b9b2009476` 保留供核查；当前网页服务已关闭，需按启动说明再次运行。

## 当前产品限制

报告限于程序核验的结构化合并报表、固定规则与有限补充量；未自动阅读全部公告附注，不输出买卖建议、综合风险分数或违约概率。来源缺失和不可比项目需明确展示，模型不能补造。

当前部署为本机单 controller、单执行位。可信 Go 控制器持有 Docker socket；Worker 无该 socket。容器政策与数据库角色隔离有实测依据，但不等同于生产多租户或 MicroVM 隔离。

模型 SDK 的网络 await 结束证明本地请求结束，不证明供应商服务端推理立即停止；模糊失败禁止无界重发。公开来源可用性与模型结果质量仍影响单次研究成功率，失败应保留稳定代码与证据，不能自动切成样例或放松验证。
