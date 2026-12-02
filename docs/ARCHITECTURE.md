# FinRun 总体架构设计

> 2026-10-21 最新范围调整：新多市场历史数据成为默认完整 Agent 输入；旧入口转为归档，未移除真实证券旧订阅按新数据重建基准并保留启停。此前 K1 双入口为历史决定，当前以 [主流程统一记录](implementation/history-primary-integration.md) 为准。原阶段证据保留。

> 2026-10-16重构审查：本文件保留初始设计与阶段演进，部分目录/cron/迁移工具/内部端口描述与当前代码不同。当前拓扑、已确认差异及重构顺序以[源码架构审查](refactor/ARCHITECTURE_REVIEW.md)为准。

版本：v0.1｜设计日期：2026-10-14｜依据：[PRD](PRD.md)  
状态：设计基线与实施记录；S0～S7项目基线已实现并验证工具、在线数据、持久任务/两用户API、动态Worker、LangGraph/DeepSeek、正式报告、网页控制、同快照恢复与只读检查点。S6监测与S7独立失败任务冻结版本重试已交付，AC组合场景按本机受控/真实证据范围验收，性能基准未建立，当前事实见STATUS与VALIDATION。

## 1. 已确定的架构决策

| 决策 | 本版选择 | 目的 |
| --- | --- | --- |
| 首版环境 | 本机Docker Desktop，Linux containers / WSL2 | 与用户现有环境一致，不依赖云主机和KVM |
| 沙箱后端 | 官方Moby Go SDK，自写有限的管理模块 | 复用容器原语，自主展示生命周期与恢复协调 |
| 系统结构 | 一个模块化Go Runtime、一个可信Python数据服务、一个PostgreSQL | 控制常驻服务数量，保持职责明确 |
| 研究执行 | 每个attempt动态创建可信Python Worker容器，同一时刻一个研究任务 | 可确认执行退出，便于恢复和故障实验 |
| 工具执行 | 每次调用创建禁网、受限的固定计算容器 | 将取数/模型凭据与计算工具分开 |
| 跨语言协议 | HTTP JSON + 共享JSON Schema，OpenAPI记录端点 | 易调试，不引入gRPC/消息中间件 |
| 工作流 | LangGraph + PostgreSQL checkpointer，同步持久化 | 复用图状态恢复，不重复编写图引擎 |
| Python执行方式 | Python 3.12基线（实测3.12.13）；服务用异步有界HTTP、AsyncOpenAI、AsyncPostgresSaver，图仍串行 | 工具/数据服务已在S1/S2验证，S4模型与图依赖独立锁定并实测，不增加研究并发 |
| 数据队列 | 自己的PostgreSQL任务表和事务 | 避免队列库与Runtime维护两套任务状态 |
| 工件 | Go独占Docker named volume，保存不可变快照与结果 | 避免Windows宿主路径与Linux daemon路径混用 |
| 网页 | Go同源内嵌HTML、本地CSS和少量JS | S4提供研究/任务/报告，无独立前端服务；监测视图S6接入 |
| 监测 | cron触发 + 数据库订阅/版本/去重 | 时间库负责触发，产品语义由本项目实现 |

前两项由用户本轮明确选择，其余是基于PRD作出的实现决定。P0不使用Redis、Celery、Temporal、完整OpenSandbox平台或Kubernetes；它们不属于当前有限规模的必要依赖。

## 2. 总体拓扑

```mermaid
flowchart TB
    UI[浏览器：研究 / 任务 / 报告 / 监测] --> G[Go Runtime：唯一业务控制入口]
    G --> DB[(PostgreSQL：任务 / 事件 / 监测)]
    G --> A[(named volume：快照 / 工具结果 / 报告)]
    G --> F[Python数据服务：来源适配与归一化]
    F --> S[公告与财务数据来源]
    G --> E[Docker Engine API]
    E --> W[可信Python Worker：每attempt一个]
    W -->|内部HTTP：控制 / 数据 / 工具 / 候选结果| G
    W -->|checkpointer专用角色| CP[(PostgreSQL：LangGraph schema)]
    W --> L[DeepSeek API]
    E --> T[固定计算容器：每工具一次]
    G -->|有界JSON stdin| T
    T -->|JSON stdout / 诊断stderr| G
```

**Go负责“任务是否可以执行和结果是否可以发布”；Python Worker负责“财报工作流执行到哪里”；数据服务负责“来源返回了什么”。**

浏览器不直接访问数据服务、Worker、数据库或Docker。Python Worker不能自行创建容器、改任务终态或推进监测基准。计算容器不能联网或接触凭据。

## 3. 进程与部署单元

| 单元 | 生命周期 | 权限与连接 | 保存什么 |
| --- | --- | --- | --- |
| `runtime` | Compose常驻，单实例 | 用户API、内部API、业务数据库、Docker socket、工件卷 | 业务状态与工件，唯一正式发布者 |
| `finance-data` | Compose常驻 | 可信内部API、预定义公开来源；无模型Key/无Docker socket | 短时请求operation状态，权威业务记录/结果交给Go保存 |
| `postgres` | Compose常驻 | 内部网络；不向宿主暴露端口 | `app`和`langgraph`两个schema |
| `worker` | Go动态创建，一个attempt一个；`restart=no` | 内部attempt凭证、checkpointer数据库角色、DeepSeek Key | 检查点；其他结果经Go API保存 |
| `tool` | Go动态创建，一次调用一个；`restart=no` | stdin/stdout；`network=none`；无卷/无凭据 | 只产生受控输出，Go保存结果 |
| `worker inspect` | 按需短时运行，同一Worker镜像的只读子命令 | 只读checkpointer角色、无模型Key、无图执行权限 | 输出检查点摘要，用于恢复核查 |
| 初始化任务 | 启动时一次性执行 | 受控迁移权限 | Goose业务迁移、LangGraph表初始化 |

`worker inspect`是读取图状态的管理命令，不是另一个常驻服务。Go不直接解析LangGraph内部表格式；此命令使用框架的状态读取接口返回检查点ID、冻结快照引用、版本、待执行节点与中断标记。构图与模型客户端初始化分开；只读命令不要求模型Key、不执行迁移、来源请求或图节点。

### 3.1 网络和存储

- Compose创建名称明确的业务网络，常驻可信服务、Worker和inspect容器连接它；计算容器不连接该网络。
- 用户入口只绑定宿主`127.0.0.1:8080`；内部接口单独监听容器内部端口，该端口不发布到宿主。
- PostgreSQL和财报数据服务不发布宿主端口。镜像中的服务地址使用Compose DNS，不使用宿主`localhost`访问同伴容器。
- `pgdata`保存数据库，`artifacts`只挂载到Go，静态资源构建进Go镜像。
- 只有Go挂载Linux Docker socket。socket的`:ro`挂载不能把Docker API变成只读，Go仍是可信管理层。
- Worker/工具不挂载项目目录或宿主任意路径。源码在构建时进入镜像；镜像与配置版本记入attempt。
- 用户配置中的DeepSeek Key只留在可信组件，经Go创建Worker时注入；不进入检查点、模型上下文、工具环境或日志。

Docker Desktop的daemon处于Linux环境，不能把Windows`E:\...`或Go容器`/var/lib/...`当作同伴容器的宿主bind路径。P0用stdin/stdout传计算数据，Go named volume保存结果。[Docker bind说明](https://docs.docker.com/engine/storage/bind-mounts/)

### 3.2 启动顺序

数据库健康 → 业务迁移与checkpointer初始化 → 数据服务健康 → Go初始化与旧资源对账 → 开始接收提交、排队和监测。

迁移失败、数据库不可用或旧资源状态无法确认时，相关写操作不开放。Go服务仅运行一份；数据库锁用于防止误启动，不把它解释成对Docker外部副作用的分布式fencing。控制实例失去必要连接时停止调度，重启后重新对账。

2026-10-15实施核查：Docker Desktop Linux Engine/API1.56已连接，真实固定工具传输、退出和清理通过；固定基础镜像与构建路径见[ADR-0003](adr/0003-verified-python-base.md)。S3三常驻服务完整Compose与动态Worker已部署验证，当前只到基础分析检查点，阶段结果见[STATUS](STATUS.md)。

## 4. 模块与代码职责

| 模块 | 建议代码位置 | 自主职责 | 复用基础 |
| --- | --- | --- | --- |
| 网页与公共API | `internal/httpapi`、`web` | 四视图、输入校验、分页、操作反馈 | net/http、chi、html/template、Bulma |
| 用户身份 | `internal/auth` | 两组配置演示身份、对象归属、用户与内部身份分开 | Go HTTP/cookie/crypto原语 |
| 任务状态与队列 | `internal/runs`、`internal/store` | 状态转换、20个待运行上限、并发1、事务与幂等 | pgxpool、PostgreSQL |
| 执行协调 | `internal/executor` | 创建意图、attempt、控制操作、退出核查、重启对账 | Moby SDK |
| 沙箱管理 | `internal/sandbox` | 固定工具模板、输入输出、限额、超时和清理 | Moby SDK；参考OpenSandbox局部源码 |
| 工件与发布 | `internal/artifacts`、`internal/reports` | digest、不可变引用、正式报告与事件发布事务 | Go文件/JSON/模板、PostgreSQL |
| 监测 | `internal/monitor` | 版本/水位、占位、冷却、检查与基准推进 | robfig/cron时间触发 |
| 数据服务 | `python/finrun_data` | 沪深身份、公告发现、三表取数、原响应与归一化 | FastAPI/Pydantic；改用AKShare少量MIT源码 |
| 研究Worker | `python/finrun_agent` | 图、边界控制、工具决策、模型副作用台账接入 | LangGraph、checkpointer、模型SDK |
| 计算工具 | `python/finrun_tools` | 六项指标、现金流/负债分析、可比性与缺失处理 | Python Decimal、固定纯函数 |
| 证据校验 | `python/finrun_agent/validation` | 引用、数值、方向、原因假设、质量判定 | Pydantic/JSON Schema；FinRobot只作参考 |
| 诊断与实验 | `internal/observability`、`experiments` | 统一字段、预算/清理记录、故障复盘 | slog、Python logging、测试基座 |

数据模型与金融归一化代码放在Python共享包，供数据服务、Worker和工具按需导入；工具镜像只打包计算所需代码，不把模型/数据库/来源客户端一起安装进去。

财务数字规范为十进制字符串或显式null，包含币种、单位、会计归属、期间与缺失原因。计算使用Decimal；如果上游SDK已把数字转为float，再用Decimal不能恢复此前丢失的精度，所以优先保留原响应并直接按十进制解析。

## 5. 状态与数据的唯一归属

| 信息 | 权威持有者 | 其他层怎么用 |
| --- | --- | --- |
| 任务/控制状态、预算、当前attempt | Go的`app`表 | Worker查询控制状态，不能直接改业务表 |
| 工作流节点状态/中断 | LangGraph的`langgraph`schema | Go存引用和业务投影；inspect命令读取真实图状态 |
| 原响应、归一化输入与快照 | Go保存的不可变工件与snapshot记录 | Worker和工具通过授权引用读取 |
| 模型/工具已经产生的有效结果 | Go的operation台账和工件 | 节点重跑时先查可复用结果 |
| 正式报告、监测基准与事件 | Go的发布事务 | Worker只提交候选，网页只读正式引用 |
| 当前容器是否运行 | Docker Inspect/Wait证据 | 心跳仅提示失联，不能替代退出确认 |

`run_id`固定映射到LangGraph `thread_id`，恢复不换thread。运行中的attempt ID、内部凭证和模型Key放在执行上下文，不固化进图状态，避免恢复后沿用过期身份。

Worker使用仅可访问checkpointer schema的角色；Go拥有业务表的写权限。P0的图写入安全来自“旧执行确实结束后才恢复”的单写者约束，而不是Go token能够拦截Python直接写数据库。

## 6. 正常研究执行时序

```mermaid
sequenceDiagram
    participant U as 浏览器
    participant G as Go Runtime
    participant P as PostgreSQL
    participant E as Docker Engine
    participant W as Python Worker
    participant F as 数据服务
    participant L as DeepSeek
    U->>G: 提交股票代码 + 请求幂等键
    G->>P: 校验身份/队列上限，创建queued run
    G-->>U: 202 + run_id
    G->>P: 原子领取执行位，创建attempt与启动意图
    G->>E: 创建并启动可信Worker
    W->>G: 按attempt身份请求公司/公告/三表数据
    G->>F: 有界来源请求
    F-->>G: 原响应 + 归一化数据 + 来源证据
    G->>P: 保存并冻结snapshot引用
    G-->>W: 输入快照
    W->>G: 请求基础指标或白名单补充工具
    G->>E: 创建工具，stdin输入，收取stdout
    G-->>W: 已验证工具结果引用
    W->>G: 申请模型调用预算
    G-->>W: 当前attempt的调用许可
    W->>L: 工具决策/解释请求
    W->>G: 保存模型结果与候选报告
    W->>P: 同步保存图检查点
    G->>P: 条件校验后正式发布 + succeeded + 事件
    G->>E: 核查退出与清理
    U->>G: 轮询任务/读取报告
```

接受任务后的执行由服务生命周期管理；浏览器请求结束不取消后台任务。数据库事务只用于短状态操作，不能持有行锁等待数据源、模型或Docker。

### 6.1 图节点

`validate_company → discover_report → fetch_and_freeze → compute_basics → decide_tools → execute_selected_tools → explain → validate_report → propose_publish`。

关键副作用节点前设置独立control gate：gate始终在固定位置调用`interrupt`，没有外部副作用。Worker driver收到已持久化的gate后向Go申请下一步许可；正常运行由driver自动`Command(resume=...)`，有暂停/停止意图则不再授权下一步。每一完整步骤使用`durability="sync"`保存检查点后才继续。不能在恢复时因pause标志已清除而跳过原interrupt，造成恢复值与中断顺序不一致。[同步持久化](https://docs.langchain.com/oss/python/langgraph/checkpointers)、[中断恢复](https://docs.langchain.com/oss/python/langgraph/interrupts)

gate中断是内部执行协议，正常自动继续不对用户显示为已暂停。Go在事务中签发当前step许可，暂停请求之后只允许已经获批的当前步骤有界收尾，不允许新步骤；操作/模型预留携带该step许可。用户无需逐步批准。只有用户请求暂停且Worker/工具/数据操作已经停止，才对外确认paused。

图状态只保存稳定logical_step_id，step许可与attempt凭证留在driver执行上下文。若崩溃发生在gate已经恢复、下一个副作用节点尚未完成之间，新attempt的driver在执行任何待副作用节点前必须向Go为同一logical_step重新取得当前attempt许可；旧许可失效。不能因图next已越过gate直接沿用旧许可。有interrupt时也先取得当前许可再Command resume，结果复用仍按稳定operation身份完成。

模型最多两轮补充工具决策、两个不同补充工具；全过程模型请求（含显式重试）最多6次。每次读取已有结果与预算后执行，不使用SDK隐藏重试绕过预算。

### 6.2 发布与资源清理的关系

Go可以先持久化经过验证的正式报告，但只有发布事务允许才能改为succeeded。执行名额在Worker和所属工具退出确认前不释放；资源清理状态单独记录，不把succeeded自动解释成容器已经删除。正常Worker提交完成后退出；若未按时退出，Go执行有界停止与回收。

对于Worker退出但成功回调丢失，启动对账读取已保存候选和图状态，只能经同样的发布校验完成；退出码0、图`next`为空或日志出现“完成”都不能直接推导正式成功。

## 7. 暂停、恢复、取消和重启

### 7.1 暂停

用户请求 → Go事务记录`control_intent=pause`并追加`pause_requested`事件 → Worker完成已获step许可的当前有界步骤并同步checkpoint → 下一固定gate中断，Go不再授权继续 → Worker发送中断摘要并退出 → Go核查所属工具/Worker/数据操作不再运行 → 状态paused并释放名额。

暂停回调丢失时，Go用退出证据和inspect子命令确认持久化中断。未确认前不能显示已暂停。一次暂停不是Docker pause，也不保持进程内存。

### 7.2 恢复

1. 校验身份、当前状态、恢复阻止原因和累计活跃时限；重复恢复通过任务行锁/CAS幂等，无额外恢复幂等键。模型次数仅在申请新发送时检查；已经保存有效模型结果、无需新调用的任务，即使用满6次仍可继续校验与发布。
2. 检查该run所有旧Worker/工具容器；仍运行或Docker不可达时拒绝开始新执行。
3. 确认旧执行退出并清理，读取框架检查点，验证snapshot、图/工具/规则/提示词版本兼容。
4. 在admission事务中检查队列容量并CAS恢复到queued；同一run只排队一次，此时不创建attempt或占执行位。后续调度事务领取执行位、递增attempt并注入新身份。
5. 同一thread中若有gate interrupt，以`Command(resume=...)`继续；崩溃留下的待执行节点按框架状态恢复，不随意更新图节点。
6. 先查operation有效结果，再执行必要重试；冻结输入与累计预算不变。

没有检查点且输入尚未冻结时，可继续原任务的早期步骤；检查点仍在fetch而账本已冻结时只读取原快照，不重新取最新。不得把不存在的快照伪装成已冻结版本。已failed且有冻结快照的“重试该版本”按PRD创建关联新run，S7已实现该入口；已paused/interrupted的恢复保持run不变。

S5同时固定Worker/工具镜像、workflow/prompt/rules、模型配置及Runtime执行模式版本。只读inspect不迁移数据库、不初始化模型，输出安全摘要。graph=done但未发布时，Go校验同版本候选和全部引用后重绑新attempt，不直接修改图节点。具体决定见[ADR-0007](adr/0007-safe-control-and-recovery.md)。

### 7.3 取消与超时

Go先记录停止意图并停止新step/工具/发布授权，然后取消本地等待、显式取消数据服务operation、停止所属工具与Worker。宽限结束后必要时kill，检查实际退出并清理。确认后，用户取消进入cancelled；预算超限进入failed/TASK_TIMEOUT。无法确认时保留cancel_requested/stopping，名额不释放。

取消和发布使用同一个任务行的条件事务决定结果。旧attempt、过期控制命令或停止后的迟到结果不能改写终态。Go HTTP context取消本身不会终止Docker容器，必须调用管理API并检查结果。

### 7.4 Go重启对账

- 先从数据库恢复启动意图、attempt、operations、预算和监测检查，再按项目/部署/run/attempt标签列出管理容器。
- 容器创建使用确定性名称，处理“create成功但保存ID前崩溃”；只有label、镜像和数据库意图匹配才对账处理。
- 区分created未启动、running、exited等状态。当前实现停止并确认旧Worker/副作用退出后记interrupted或落实已有控制意图；不重新接入旧Worker，也不立即创建第二个Worker。
- 已退出且有未完成run，读取检查点和候选结果后分类为paused/interrupted/可对账发布；恢复仍由明确操作触发。
- 数据库没有对应意图的自己所属容器先隔离/清理；不删除用户其他容器。Docker不可达时不推断所有容器都已死。
- Dynamic Worker/工具不使用Docker自动重启；唯一控制者是Go。

## 8. 副作用台账与预算

| 操作 | 稳定身份 | 恢复/重试语义 |
| --- | --- | --- |
| 用户提交 | owner + 请求幂等键 | 相同请求返回同一run |
| 数据快照冻结 | run + 数据冻结逻辑操作ID | 已成功冻结就读原快照；未成功冻结可重新查询 |
| 计算工具 | run + 节点/决策序号 + 工具 + 输入hash | 有有效结果可复用；执行状态未知时先检查旧工具再重试 |
| 模型请求 | 逻辑操作 + 每次真实发送许可 | 发送前原子消耗预算，响应保存后才确认；UNKNOWN不等于未请求 |
| 正式发布 | run唯一报告 | 文件与候选可多份，正式引用只一份 |
| 监测任务/事件 | 订阅 + 版本 + 分析配置 / 事件类型 | 持久占位与唯一键保护 |

模型SDK的内部自动重试设为0，有界纠正的新发送由本项目计数。真实发送前Go原子登记调用许可与预算；Worker退出后无已保存回复的调用标记MODEL_RESULT_UNRECORDED，不退款并阻止Resume重发。外部服务可能已计费或完成调用，不能承诺外部恰好一次。

工具结果、有效模型响应和候选报告先通过Go保存，再写入图检查点。若在“结果已保存、checkpoint未写”窗口崩溃，重跑节点先按稳定逻辑ID/输入hash找已验证结果，避免不必要的重复调用。每次工具物理容器有单独执行ID，逻辑去重身份保持稳定。

run累计活跃执行时间和6次模型发送预算跨attempt持久化。每个attempt保存已结算执行区间及accounted_through水位；Go定期在同一事务推进水位并增加run累计值，重启只补已确认启动/退出证据中未结算的区间，不能把StartedAt到FinishedAt全段再加一次。活跃区间包括该attempt的步骤与边界核查等待；排队、paused、已确认中断等待时间排除。无法确认是否仍运行时先停止/核查，不能借恢复重置预算。

调度/恢复不因模型次数已用满一概拒绝；申请新的真实模型请求才检查次数。活跃时限仍约束剩余执行，正式发布检查有效结果和终态资格，模型计数恰好等于6不是失败理由。

## 9. Docker工具协议与资源边界

工具只接受服务端注册的固定镜像digest、entrypoint与schema。P0注册`financial_metrics`、`cashflow_analysis`、`debt_analysis`；用户/模型不能提供镜像、任意命令、宿主路径或代码。

1. 校验attempt和状态，Go从已冻结快照构造一条UTF-8 JSON + 换行，最大1MiB。
2. 创建非TTY容器，先Attach并启动stdout/stderr读取，再注册`next-exit`等待，然后Start。
3. stdin只写一帧；工具不依赖EOF判断输入结束。`CloseWrite`返回nil不作为完成证据。
4. stdout只写结果JSON，stderr写诊断；Go用SDK stdcopy分流，一边读取一边限制总输出1MiB。
5. 等待退出与输出完成，校验exit code、OOM标记、JSON schema、工具/输入身份和业务状态。
6. Go保存不可变结果、记录operation，再停止/删除并确认；失败有明确错误与回收记录。

等待条件使用场景必须区分：新容器启动前等待next-exit，不能用not-running把created当完成；重启检查先Inspect，不能对已经退出的容器等待未来next-exit。实现按已锁定SDK与官方CLI时序测试。[SDK与源码依据](research/architecture-runtime-reuse.md)

| 约束 | 首版配置 |
| --- | --- |
| 身份/提权 | 固定非root UID；cap_drop ALL；no-new-privileges；默认seccomp |
| 网络/挂载 | network none，无端口、无宿主目录、无Docker接口、无Key/DSN/attempt token |
| 文件系统 | 只读rootfs；只在明确tmpfs写临时文件 |
| CPU/内存/PID | 1核配额、512MiB、64个进程；限制工具内部数值库线程 |
| 总可写空间 | 64MiB预算内分配/tmp和/dev/shm，避免默认shm额外超预算 |
| 时限/输出 | 30秒执行；输出与日志合计1MiB；daemon日志禁用或有限轮转 |

这些参数是待实测的约束，CPU配额不等于独占CPU。HTTP请求结束、断开Attach、退出137都不足以分别证明取消、回收或OOM。固定计算容器提供本地受控隔离，不能把Docker共享内核边界称为MicroVM。

## 10. 财报数据与Agent证据链

### 10.1 数据服务采用局部适配

参考AKShare的沪深列表、个股行业、公告和三表请求/解析源码，保留MIT归属，按本项目HTTP客户端与响应模型改造。P0优先保留原始响应中的公告ID、链接、披露/更新信息和字段；不只保存DataFrame。

来源访问只接收已校验股票代码和限定期间，不能接收用户任意URL。明确单次超时、重试、总时限、响应上限与来源并发限制，取消在适配器中传播。第三方封装若内部requests无timeout或全历史分页，不能原样声称满足PRD的15秒与取消能力。

只获取本次分析所需最新/上年同期及有限补充期间；先查可用报告期，避免每次抓全部历史。来源公告与数值更新分开记录，无法证明更正版同步时返回待确认，而不是让模型判断。

公告与三表的原响应作为工件，规范化有效字段形成数值hash。有效hash排除抓取时间/无关元数据，包含实际用到的比较期、币种、单位与归属。公告修订身份独立保存。

### 10.2 Worker与模型

模型客户端封装DeepSeek Chat Completions，模型名配置，P0采用能完成工具调用的普通模式与应用侧schema校验。使用模型SDK公共接口，禁用隐藏重试；不依赖beta strict模式替代验证。

采用`AsyncOpenAI`和`AsyncPostgresSaver`，Worker图异步串行运行，不启用并行工具节点。数据服务与Worker分别锁定依赖；已核查SDK正式v3.31.0依赖httpx2，不能混用旧httpx自定义transport教程。SDK只用公共timeout/max_retries等选项，实际安装兼容性仍需验证。[金融层源码与版本](research/architecture-finance-reuse.md)

输入模型的是已冻结的指标、可用字段与证据索引。补充工具名单固定，最多两种。输出保存工具选择、简短理由和证据ID；未知工具、越界快照、无效参数在Go/Python边界均拒绝。

报告的数值表由确定程序生成。模型解释采用结构化claims与引用，数值/方向与指标核对；不能把具体经营原因写成没有证据的事实。FinRobot有类似组织和校验思想，但其中“文字是否含数字”的告警并不等于数值对证据核验，本项目仍需自写EvidenceValidator。

正常研究必须有真实来源和真实DeepSeek；fixture/mock显式标记，不在失败时静默切换。模型失败进入failed且中间指标可读；partial只用于真实模型完成但部分数据不足。

### 10.3 数据服务operation生命周期

Go在`operations`登记数据请求的物理operation_id、run/attempt或monitor_check、deadline与数据服务instance_id。数据服务使用受控异步请求协程，不靠线程包装无timeout请求。

| 数据服务端点 | 约束 |
| --- | --- |
| `POST /v1/operations` | 有限company/discover/bundle/check_version类型、预定义来源、operation_id幂等、deadline与大小/并发上限；返回接收或已完成结果 |
| `GET /v1/operations/{id}` | 返回running/completed/failed/cancelled、来源请求是否已退出、结果与instance_id |
| `DELETE /v1/operations/{id}` | Go服务认证；取消协程、关闭本地HTTP流，等待协程结束后确认cancelled |
| `POST /v1/operations/{id}/ack` | Go持久化结果/退出证据后确认接收；服务在受控保留期后才回收终态记录 |

单次来源请求默认15秒，全operation受deadline和有限分页约束；退出/失败/取消状态都要可核查。Worker断开Go请求不等于数据服务已取消，Go追踪并显式停止对应operation，迟到响应再次验证run/attempt/check仍有效。

数据服务终态至少保留到Go持久ACK，未ACK记录在容量限额内保留且拒绝超额接收；ACK后保留有界去重tombstone，operation_id不得复用。数据服务重启丢失短时状态时，404只算UNKNOWN；Go核查原服务代际/进程容器退出再确定本地请求结束。同代际404、deadline到期或客户端断开都不能证明来源协程已停。无法确认则保留停止处理中。数据服务不写业务终态，原响应回Go后才成为持久化结果；向第三方已送达的请求不能承诺被撤回。

## 11. 逻辑数据模型与原子事务

### 11.1 表与约束

| 表 | 关键字段/约束 | 写入者 |
| --- | --- | --- |
| `runtime_meta` | 单实例执行位、队列admission锁、部署标识 | Go |
| `runs` | owner、origin、source_mode、status、control_intent、snapshot_ref、版本、comparison_baseline_report_id、active_elapsed、model_budget_used、report_ref；提交幂等唯一键 | Go |
| `attempts` | run+epoch唯一、token_hash、启动意图、worker_id、执行区间与accounted_through、exit_proof、stop_reason | Go |
| `run_events` | run+单调seq，事件键去重，安全payload | Go |
| `snapshots` | 原响应引用、有效数值hash、公告信息、期间/单位/归属、冻结时间 | Go |
| `operations` | 逻辑key、物理执行ID、attempt、input_hash、status、预算许可、result_ref | Go |
| `artifacts` | 不可变hash、类型、run/attempt归属、大小、校验状态、文件引用 | Go |
| `reports` | UNIQUE(run_id)，quality、snapshot、候选/正式引用、生成时比较基准 | Go |
| `monitors` | owner+company+source_mode唯一有效订阅、enabled、两个水位、完整基准、最后检查/成功时间 | Go |
| `monitor_checks` | 订阅+检查ID，只有一个未结束检查，错误/发现版本 | Go |
| `monitor_versions` | 报告身份、数值hash、period、period_seq、已发现/数据待确认状态 | Go |
| `monitor_analysis_slots` | 订阅+版本+图/规则版本唯一占位、active_run、成功报告 | Go |
| `monitor_events` | 类型+版本+实际基准+规则唯一键 | Go |
| checkpointer表 | 官方迁移与thread/checkpoint/pending writes | Python框架 |

正式SQL字段与索引将在接口/数据库详细设计中补齐；不复制上游一份相互矛盾的任务状态表。JSON类型校验不能替代业务唯一键与权限。

### 11.2 事务规则

- 队列上限的“计数+插入”和执行位领取由数据库锁保护，不能先在内存count再插入。
- 控制操作检查状态/attempt后CAS更新；恢复事务只完成admission检查与queued转换，调度事务另行原子领取执行位并创建attempt/启动意图。
- 对涉及多表的动作规定统一锁序：admission（需要时）→monitor→version/slot→run→attempt/operation。先无锁读取不变归属定位，再按顺序加锁并复核；避免发布/取消/监测交叉死锁。
- 正式报告记录、run终态、监测完整基准和内部事件在同一发布事务提交。停止意图存在或attempt不匹配时拒绝。
- 文件系统与数据库无分布式事务：先写有界staging、校验hash、fsync/原子rename为不可变候选，再登记/发布DB引用。启动扫描无引用候选与悬空引用并对账，不能将临时文件暴露为正式报告。

## 12. 监测执行与去重

cron显式使用Asia/Shanghai，Go镜像携带tzdata；每天09:00触发只是唤醒器，每次从DB读取订阅。手动、日常与启动检查统一走相同入口。

### 12.1 创建订阅与冻结基准

创建订阅事务检查owner、最多10个及同模式公司唯一性。有该owner同公司同source_mode的完整有效报告时，选择版本排序最新的一份作为初始完整基准；原子保存其snapshot/版本、已发现与已成功两个水位、对应成功analysis slot，避免首次检查对同版本重复研究。此动作不补发历史关注事件。样例报告不成为online订阅基准，partial或没有完整报告时创建待建立基准状态，通过正常admission入口安排首次研究。

每个监测run在创建事务中冻结comparison_baseline_report_id（初次可为null）和分析身份，bootstrap把该引用与不可变基准数据交给Worker；恢复沿用它。正式报告记录生成时基准，发布事件使用届时当前完整基准进行确定性比较，两种引用都保留。

### 12.2 检查、分析与发布

1. 短事务锁定订阅，校验enabled、60秒冷却与是否已有检查；创建check并释放锁。
2. 经数据服务查询当前公告与有效财务版本，不在事务中联网。
3. 短事务核对check仍有效，保存发现水位；公告新但数据未收录/修订未确认保留等待。
4. 同一报告期与已见hash复用顺序，不用取数时间制造新版本。
5. 版本就绪后开始短事务，先锁admission，再按monitor→version/analysis slot顺序加锁并复核；检查去重与队列容量后原子冻结比较基准、创建一次监测run及占位。满队列保持待分析。
6. queued/running/paused/interrupted/清理中都占位；成功（含partial）也阻止同版本自动反复研究。failed/cancelled在退出清理确认后才可关联重试。
7. 正式complete报告比当前基准更新时，按发布时当前完整基准进行确定性规则比较并原子推进。生成时基准仍保留在报告；迟到旧版本只作为历史报告，不能倒退基准。
8. partial可展示有效信号，但不改完整基准或生成解除事件；第一份complete只建立基准。发现/分析/信号事件分别用稳定键去重。

重启对启用订阅检查一次当前版本，不补造停机每个09:00。检查接口失败要保存失败和最后成功时间，不能当作无更新。数值hash的本地发现顺序只是本项目排序，不证明官方更正的先后关系。[监测复用与事务核查](research/architecture-platform-reuse.md)

## 13. 跨语言与用户API契约

P0使用共享JSON Schema 2020-12描述Snapshot、ToolRequest/Result、ModelDecision、ReportCandidate和Error；OpenAPI 3.1描述HTTP端点。金额是字符串，时间明确UTC/北京时间展示，缺失值为null+reason，schema_version必须存在。不接受JSON NaN/Infinity。

模型事实解释采用固定claim字段：观察类别、方向、来源/指标引用和允许的数值插槽。数字表由程序渲染；验证器核对引用存在、值/单位/期间与方向一致。未经来源支持的经营原因只能标hypothesis，不能仅凭数字regex把自由文案认定为已证实事实。

| 用户端点 | 语义 |
| --- | --- |
| `POST /v1/sessions`、`DELETE /v1/sessions`、`GET /v1/me` | 配置的两组本地演示身份登录/退出、会话查询 |
| `POST /v1/runs` | 代码与source_mode、请求幂等键；202接收 |
| `GET /v1/runs`、`GET /v1/runs/{id}` | owner过滤、状态与步骤投影 |
| `GET /v1/runs/{id}/events` | 持久事件，不从容器日志推导业务状态 |
| `POST /v1/runs/{id}/pause`、`resume`、`cancel` | 空JSON、CSRF与同源检查；幂等控制，不合法状态返回409 |
| `GET /v1/runs/{id}/checkpoint` | 只读安全摘要与当时恢复条件，实际恢复再次核查 |
| `POST /v1/runs/{id}/retry` | 有快照时新建同版本run；无快照只允许重新查询 |
| `GET /v1/runs/{id}/report` | 仅返回正式报告；候选与基础分析不冒充正式报告 |
| `GET /v1/runs/{id}/report?format=markdown\|json` | Markdown/JSON下载，归属验证 |
| `POST/GET /v1/monitors`（S6设计） | 创建/列出订阅，最多10个/用户 |
| `POST /v1/monitors/{id}/check`、`PATCH/DELETE ...`（S6设计） | 检查、暂停/恢复、移除；检查冷却与占位 |

内部API使用独立attempt凭证，服务端根据run和epoch确定范围；调用者自填owner无效。包括bootstrap/control、数据请求、快照冻结、operation预留/查询/结果、工具执行、候选报告和checkpoint摘要。数据服务只接受Go服务身份，公开接口没有通用“转发URL”功能。

双身份采用配置的高熵演示登录token，Go映射owner并签发带过期时间的随机HttpOnly、SameSite cookie，服务端PostgreSQL只保存会话和CSRF摘要；写请求检查精确同源及CSRF。此功能仅用于本地演示，不建设注册/SSO。Worker凭证只授权内部端口的当前attempt，不复用用户cookie。实际S3决策见[ADR-0005](adr/0005-durable-task-checkpoints.md)。

网页直接按结构化报告模板转义渲染；模型文本不作为HTML执行，JS使用textContent等安全入口。Markdown只作附件下载；P0不需要Markdown→HTML解析库。详情轮询约2秒，列表约5秒；浏览器轮询不是Worker心跳。

online是默认模式，sample只从明确的样例入口创建。source_mode随run/快照/报告/监测不可变并显示在页面和导出；样例监测只读受控本地版本序列，样例与在线基准、版本、去重及水位不得混用。在线取数失败不自动切换。受控样例真实调用模型与纯mock实验分别标识，不计入真实在线验收。

## 14. 目录、依赖与验证顺序

以下是总体目标目录；当前已有实现与验证范围见STATUS，其他目录按后续阶段生成：

```text
cmd/finrun/                         Go入口
internal/{httpapi,auth,runs,store}/  API与业务状态
internal/{executor,sandbox}/        Worker及工具管理
internal/{artifacts,reports}/       工件与发布
internal/{monitor,observability}/   监测和诊断
web/{templates,static}/             HTML/JS/本地Bulma
python/finrun_data/                 数据服务和来源适配器
python/finrun_agent/                图、模型、控制客户端、验证
python/finrun_tools/                禁网计算入口
python/finrun_shared/               协议与金融类型
contracts/{openapi,schemas,fixtures}/ 跨语言规范与正反例
migrations/                        app schema迁移
deploy/                            Compose/镜像/初始化
third_party/                       局部改用源码与LICENSE记录
experiments/                       故障、资源和基准实验
docs/                              PRD/架构/复用/ADR/验收
```

当前实际复用pgx、Moby client/api、FastAPI/Pydantic、LangGraph checkpointer、模型SDK与有限来源适配器；HTTP路由、schema迁移与本地样式使用项目的小型实现，没有引入设计候选chi/goose/Bulma。cron留S6核实接入。具体源码、许可证、版本与修改边界见[逐功能复用表](OPEN_SOURCE_REUSE.md)，不能把上游功能算成自主研发。

首先验证：Linux Engine/SDK协商→stdin/stdout工具闭环→Go事务与动态Worker→三家真实来源快照→真实模型工具调用→暂停/退出确认/恢复→发布故障窗口→监测去重与迟到版本→资源和权限实验。

跨语言契约用相同正反例验证两端；数据库竞态用真实PostgreSQL验证；Docker限额/取消需实际容器实验；真实DeepSeek与取数独立在线验收。测试工具只辅助验证，不代替故障证据。

S0～S6已有本机工具隔离、在线数据、Go工件、PostgreSQL持久任务、动态可信Worker、真实模型、正式发布和公开恢复控制实测；三公司口径在S2核验，三公司在线模型报告在S4验证，S5证据独立保存，见STATUS。模块验证会临时发布PostgreSQL loopback端口；数据服务保持内部访问，网页为Runtime宿主loopback8080。S3的checkpoint_ready不是正式研究报告；正式性由数据库发布行决定。发布与恢复取舍分别见[ADR-0006](adr/0006-agent-claims-and-publication.md)及[ADR-0007](adr/0007-safe-control-and-recovery.md)。

S6版本、冻结输入、完整基准、发布时比较与未知检查恢复采用[ADR-0008](adr/0008-monitor-versions-and-baselines.md)，实现及实验证据见[S6验收](implementation/s6-validation.md)。一般输入封套用JSON编码，财务快照/hash仍采用受限Canonical；公开完整水位取baseline_version_id，不混用允许partial的内部最近成功水位。

S7关联新run重试与独立预算、旧来源归属/新快照身份采用[ADR-0009](adr/0009-frozen-retry-new-run.md)。实际执行中pause、来源变化后冻结恢复、正式发布后kill和1active+20queued/真实十分钟实验见[S7验收](implementation/s7-validation.md)。
