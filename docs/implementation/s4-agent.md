# S4 串行 Agent 图、模型边界与依赖验证

日期：2026-10-15。范围：可信 Python Worker；Go 负责权限、副作用台账、累计预算、容器执行和正式发布。本模块不直接写 `app` schema，不调用第三方财报来源，不读取 `.env` 或把密钥放入图状态。

## 当前实现

`python/finrun_agent/workflow.py` 通过 LangGraph `StateGraph` 组织固定的串行 `gate → effect → gate`：取数冻结、基础指标、最多两轮补充工具决策、最多两种补充工具、结构化解释、纯确定性 claims 验证、提交候选。合法决策可以不选补充工具。每轮决策及解释各最多纠正一次，最多六个模型发送许可，最终预算以 Go 持久台账为准。没有默认并行 ToolNode、隐藏 SDK 重试或任意模型代码执行。

每次副作用之前的 `gate` 固定执行 `interrupt({step_id,input_hash})`；driver 在每个中断后自动向 Go 申请当前 attempt 的许可，再用只含 `continue: true` 的 `Command(resume=...)` 继续。崩溃检查点已经越过 gate、仍有 `effect` 待执行时，driver 同样重新申请当前许可，不能沿用旧 attempt 的内存权限。全部 `ainvoke` 显式使用 `durability="sync"`；每个 run 固定映射一个 `thread_id`。

`AttemptContext` 只在内存中持有 Go 客户端、SDK 对象和当前许可。Bootstrap 的 attempt token、模型 Key、PostgreSQL DSN、代理地址也只在进程内存和 stdin 首帧，不进入 graph state、config metadata、数据库业务事件或输出日志。图状态只保存稳定 logical step、冻结快照、业务计算、真实模型消息和工件引用；短期许可不能成为恢复凭证。

SDK 使用公共 `AsyncOpenAI(base_url="https://api.deepseek.com", max_retries=0, timeout=45)`，实际模型名来自配置，普通模式显式设置 `thinking.type=disabled`。仅使用 SDK 公共选项，没有注入旧版 httpx transport。原始响应规范化为 `model/message/finish_reason/usage` 四键，去掉 `reasoning_content`。模型请求 canonical JSON 的 SHA-256 作为输入身份；请求发生前由 Go `model_begin` 原子登记并计数，回复先经 Go 保存，随后节点才更新同步检查点。若 Go 已保存回复而 Worker 没收到确认，重放先读取同逻辑请求已保存结果，不重新发送。

工具参数仅有 `reason_code/evidence_ids`；股票、快照、镜像和真实执行权限由 Go 绑定。模型返回多个调用时整批检查工具名、去重、数量、理由代码和证据，再串行执行。消息链保留真实 assistant `tool_calls`，每个工具结果使用原 `tool_call_id`，不伪造固定基础计算的模型调用。错误结构或 claims 先有界纠正，仍错误则失败，不提交正式报告。

## 内部接口

统一调用 `POST /internal/v2/attempts/{attempt}/actions/{action}`，使用当前 attempt 的独立认证和 epoch。业务 action 附带内存中的 `step_id/step_token`。

| action | 作用 |
| --- | --- |
| `permit` | `{step_id,input_hash}` 取得当前 attempt 的 step token |
| `fetch` / `metrics` | 返回冻结快照 / 基础业务计算和 Go 工件引用 |
| `tool` | 仅现金流质量或负债结构固定工具 |
| `model_begin` | 查询已保存模型结果，或原子消耗一次新发送预算 |
| `model_finish` / `model_error` | 保存真实规范响应，或保存本地 await 已结束的稳定错误代码 |
| `propose` | 发送 claims、模型引用、补充工具引用和实际决策轨迹，Go 隔离复核并条件发布 |

步骤名为 `fetch`、`metrics`、`decide_1[_retry]`、`decide_2[_retry]`、`tool_cashflow_analysis`、`tool_debt_analysis`、`explain[_retry]`、`propose`。Worker 不自己生成正式报告文件或终态。

## 初始化与只读检查

`python -m finrun_agent checkpoint.setup` 从 stdin 读取一行 `{checkpoint_dsn: ...}`，以独立迁移管理员执行官方 `AsyncPostgresSaver.setup()`，不需要模型 Key。部署脚本随后向普通 Worker 角色授予 `langgraph` schema 的 USAGE 与表 DML；正常运行不执行 setup、不获得 app 写权限。

`python -m finrun_agent checkpoint.inspect` 读取 `{checkpoint_dsn,run_id}`，使用只读连接和官方 `aget_state`，输出阶段、快照、next 和 interrupt 摘要，不执行图、模型、工具或业务写操作。S5 的用户暂停、取消和正式恢复流程另行接入，不能仅凭 next 为空推断报告成功。

Bootstrap protocol v2 通过 stdin 注入 run、attempt、epoch、独立 token、固定 Go URL、模型 Key/名称、检查点 DSN，以及可选的模型代理。正常 stdout 保持 S3 七键完成摘要兼容；stderr 只有稳定错误代码，没有异常正文或堆栈。Go 回调用直接 HTTP 连接，不读取模型代理环境。

## 依赖与实测

2026-10-15 从官方包索引核对：LangGraph `1.2.15`、PostgreSQL checkpointer `3.2.0`、OpenAI SDK `3.31.0`、psycopg `3.3.6` / pool `3.3.3`、Pydantic `2.14.1`。相较架构调研时，checkpointer 从 `3.1.3` 更新。完整 45 个 Linux CPython 3.12 wheel 在 `deploy/requirements-agent.lock` 固定版本与 SHA-256，独立于数据服务锁。

`scripts/build_agent_image.py` 校验本地固定 Python 3.12.13 基础镜像内容，只复制 allowlist Python 源文件、锁文件及已检查 wheel。隔离的禁网构建容器完成 `pip install --no-index --require-hashes` 和 `pip check`，确认退出后 commit 并删除自己带唯一 label 的构建容器。初始 Docker Desktop 未启动及随后把 config ID 用作 Dockerfile FROM 的失败均保留原始记录；当前已改用 verified config ID 的 create/copy/install/commit，未修改系统代理、注册表或 Docker 配置。

`scripts/probe_agent_dependencies.py` 已在真正的 PostgreSQL 16 和 Linux SDK 中通过八项门槛：固定 interrupt 在副作用前持久化；gate 已恢复而 effect 尚未完成的受控崩溃；关闭重开连接仍区分 pending effect 与中断；新 attempt 重新授权；context 秘密不在状态或 metadata；最终检查点持久；独立 schema 角色不能读写 app 表；SDK 以零自动重试构造且不发送模型请求。独立容器、匿名卷及网络退出清理已确认。原始记录：`artifacts/validation/s4-dependencies-gate-20261015T073922Z.json`。

受控 workflow 测试在最终 Linux Agent 镜像、`network none` 下实际执行 **17 项，全部通过、零跳过**，覆盖不选工具、两轮真实消息链、整批拒绝未知工具、六发送上限、错误 claims 阻止提交、回复落盘/检查点间隙的重用与新许可、模型鉴权错误结算、严格 JSON、公共 SDK 关闭自动重试、CoT 字段剥除、异常信息脱敏、解释条数超限的具体反馈、错误数值的精确路径和期望值、按初筛线索生成具体研究问题、SDK 传输 metadata 规范化后的完整工具执行、额外业务参数仍被拒绝、工具后最新引用目录及完整命名空间纠正，以及具体参数/理由/次数限制反馈。可复现入口为 `scripts/check_agent_workflow.py`：只挂载测试与合成 fixture，import 的是镜像内打包源码，并先核对镜像 source manifest 与当前源码一致。原始记录：`artifacts/validation/s4-agent-workflow-20261015T083318Z/manifest.json`。

最终 Agent 镜像为 `sha256:5175a1f8cad08a88cdb00a9e0c9c2963d69e6b3a5435e79aab3ca2d07f3bd284`，构建记录为 `artifacts/validation/s4-agent-image-20261015T083307Z.json`。Host 未安装独立 Agent 依赖时，这十七项 host discovery 会显式跳过；不得把该跳过计为通过，应使用上述已实际执行的 Linux 记录。真实模型和三公司完整验收由 S4 集成记录统一给出，这些受控测试不计入真实 API 成功次数。

## 首次真实模型失败与修复

首个现金流受控样例真实调用三次模型后，以 `MODEL_CORRECTION_EXHAUSTED` 失败，没有发布报告。读取该 owner 有权访问的已保存模型工件后，发现两次解释都输出 21 条 observation，而验证器明确限制 1 至 12 条。旧提示只写“至少一项”，没有把上限告诉模型；旧纠正反馈又将程序的精确错误弱化为通用代码，模型因而重复超限输出。仅用于诊断的本地副本保留前十二条时，其余原数值、方向、证据和假设全部通过原验证；生产路径没有截断或放宽验证。

提示词 `financial-claims-0.2.0` 明确建议 3 至 6 条、硬上限 12 条，不复制全部 subjects；假设最多 3 条；纠正给出准确错误代码、程序说明、收到条数、错误字段路径、期望值、被拒对象及完整证据。工具描述同时说明适用的通用初筛线索和工具尚未提供的补充量，禁止模型心算替代固定计算，仍允许有依据地不选工具。两项回归直接覆盖这次遗漏与具体数值纠正反馈。失败原始记录、模型工件及定因见 `artifacts/validation/s4-live-20261015T075907Z/manifest.json` 与 `artifacts/validation/s4-live-diagnostic-20261015T075907Z/{responses.json,diagnosis.json}`。

随后 v0.2 的真实样例已通过全部严格报告校验并正式发布，但模型仅认为基础证据已充分而没有选补充工具，未达到演示两种工具轨迹的阶段验收。该事实保留在 `artifacts/validation/s4-live-20261015T080808Z/manifest.json`，不能把“报告成功”记为“工具轨迹验收通过”。v0.3 首轮 user 消息加入明确研究请求，并按冻结 R-03 / R-04 生成现金利润差额与现金流可比性、同期负债率变化与未覆盖结构等实际研究问题；只有基础复核问题时允许有据停止。模型仍自主选工具，没有自动执行、强制 tool_choice、公司特判或规则放宽。新增回归核对现金流、负债、中性输入的具体目标及合法 stop 路径。

v0.3 真实任务的首轮模型已经正确选择 `cashflow_analysis`，但 SDK 保留了 provider 的 `index: 0` 扩展传输字段；原本要求三键的业务 call 验证器因此误拒外壳。随后通用纠正提示又要求只返回 JSON，模型转为 stop。不能将这一失败解释为模型没有选择合适工具；原始工件与定因保留在 `artifacts/validation/s4-live-diagnostic-20261015T081543Z/{responses.json,diagnosis-v04.json}`。

v0.4 在 SDK 边界投影可信传输响应为 `id/type/function{name,arguments}`，只去除 index 等元数据，arguments 字符串原样保留，白名单、精确业务参数和证据校验保持严格。工具选择证据枚举进一步与 Go 基础 metrics/evidence 目录一致，派生 absolute_change subject 仍可用于最终 claims。纠正提示区分工具决策和解释：前者允许真实 tool_calls 或有据 stop，后者要求完整 claims JSON，不伪造 assistant 工具消息。新增 SDK 到完整 workflow 的回归覆盖 provider index 接纳及越权业务参数仍被拒绝。

v0.4 的真实样例已经完成模型选择与现金流工具执行，但第二轮 stop 引用了工具 raw result 的局部 metric 名，省略了正式 subject 的工具命名空间；旧决策上下文仅保留初始基础 catalog，没有在工具执行后给出最新完整目录，泛化错误代码也没指出具体错误 ID。该失败保持严格引用拒绝，见 `artifacts/validation/s4-live-diagnostic-20261015T082543Z/{responses.json,diagnosis-v05.json}`。

现行 `financial-claims-0.5.0` 每轮工具决策都添加由最新 state 确定生成的完整证据目录，明确分开 stop 可引用的当前 ID、工具参数可引用的基础 ID、已完成工具和最新 subjects。纠正反馈给出错误 ID 的准确路径、可匹配的完整目录 ID、允许 ID 清单、工具次数/批量限制和参数键/理由详情；没有自动补前缀，也没有宽松接受局部 metric 名。解释步骤仍每次附最新完整证据，并明确完整 subject key 与底层 evidence_ids 的区别。新增回归覆盖真实局部名被拒、最新目录和具体反馈可见、模型纠正为完整 ID 后通过，以及非法工具参数得到具体反馈。

官方依据：[固定中断及同 thread 恢复](https://docs.langchain.com/oss/python/langgraph/interrupts)、[持久检查点](https://docs.langchain.com/oss/python/langgraph/checkpointers)、[DeepSeek 工具消息链与普通模式](https://api-docs.deepseek.com/guides/tool_calls/)、[OpenAI Python SDK 公共异步接口](https://github.com/openai/openai-python)、[LangGraph 包元数据](https://pypi.org/pypi/langgraph/json)、[checkpointer 包元数据](https://pypi.org/pypi/langgraph-checkpoint-postgres/json)。
