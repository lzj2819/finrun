# 当前架构审查与逐组件重构路线

日期：2026-10-16。用户选择：工程质量和金融业务都提升，由代码证据决定顺序。R0为静态源码审查，不代表运行诊断或全部缺陷扫描；S0～S7是已有业务/故障场景基线，不等于生产工程成熟。

2026-10-20顺序调整：用户明确先优化数据获取与处理。数据D0审查及用户范围已确定，先推进[数据组件D1～D4](DATA_PIPELINE_REVIEW.md)，本文件原R1～R6作为组件待办保留，不再表示当前执行先后。

## 当前实际部署与调用

```mermaid
flowchart TB
    UI[浏览器：本机口令/研究/监测] --> API[Go net/http：公开与内部回调共用服务]
    API --> APP[runtimeapp：调度/许可/预算/对账/发布/监测]
    APP --> STORE[taskstore：PostgreSQL事务]
    STORE --> PG[(app schema：业务账本)]
    APP --> FILES[(artifacts：内容寻址工件卷)]
    APP --> DATA[Python FastAPI：来源operation]
    DATA --> CN[巨潮公告/东方财富结构化数据]
    APP --> DOCKER[Docker Engine：可信Go持有socket]
    DOCKER --> WORKER[每attempt一个可信Python Agent Worker]
    WORKER -->|动作回调/请求许可| API
    WORKER -->|同步checkpoints| CP[(langgraph schema)]
    WORKER --> MODEL[DeepSeek SDK调用]
    DOCKER --> TOOL[每工具一次：禁网固定Python计算/复核]
    APP -->|JSON stdin/stdout| TOOL
```

实际常驻进程为Go Runtime、Python finance-data、PostgreSQL；网页由Go内嵌。Worker可联网调用模型并获最小用途检查点角色；工具容器禁网、无模型凭据。模型发送由Python SDK执行，Go先登记许可与预算。工件仅Go写。业务状态以app账本为准，图进度由LangGraph保存，不能混为一个状态源。

当前主要入口为scripts/stage7_services.py；通用deploy/compose.runtime.yaml标注S3，未配置S7所需Agent/monitor/model/checkpointer开关与初始化流程。新启动脚本使用随机部署ID/卷名，cleanup保留卷，后续start另建环境。用户日常stop/start恢复同一环境的部署体验尚未交付。真实代码使用标准库time固定日程，迁移为嵌入schema.sql与版本门槛；原ARCHITECTURE中的cron、Goose、建议目录和独立内部监听端口不能当当前事实。

## 组件职责、问题与目标

| 组件 | 当前入口 | 已确认事实/限制 | 重构目标 | 验证门槛 |
| --- | --- | --- | --- | --- |
| 启动与配置 | cmd/runtime/main.go、scripts/stage7_services.py、deploy/compose.runtime.yaml | 业务启动和阶段验证共用脚本；随机环境、三处配置/镜像版本；Compose仍S3；两组本机口令 | 稳定部署清单、显式profile，分离app与validation命令；start/stop/status保留同环境，reset另行明确操作；配置集中验证 | 同环境停止/再启动保留报告/订阅/会话语义，端口/镜像/角色检查；示例和日志无秘密 |
| Go执行协调 | internal/runtimeapp/runtime.go、agent.go、controls.go、control_lifecycle.go | Runtime依赖具体Store/Manager/pool；包含HTTP动作、来源调用、资源协调；历史S3和Agent路径并存 | 按用例拆RunService/ExecutionController/ActionService/Reconciler，明确状态转换与窄接口；保留事务边界 | 原许可/预算/退出/暂停/唯一发布契约；可注入时钟与副作用适配器，真实Docker回归 |
| 数据库账本 | internal/taskstore | 任务/监测/报告同包；内嵌整份schema门槛升级；SQL与状态规则交织 | 有序增量迁移；事务用例与SQL读取边界；状态/错误语义统一；必要的锁序规范 | v5/v6旧行升级、回滚、并发发布/重试、owner/幂等/满队列；不在拆包时拆散发布原子事务 |
| Worker与工具执行 | internal/worker、internal/sandbox | 两套Manager分别管理Docker生命周期；每attempt/工具新容器；仅Docker后端；Go持socket | 共用窄的执行后端接口，Worker/Tool策略分开；配置化限额，规范退出证据/取消/未知创建 | 保留真实禁网/只读/资源限额，丢失create响应/重复stop/部分清理/Engine失联实验；先记录启动/执行/清理耗时再优化 |
| 财务来源 | python/finrun_data | 来源访问路径固定；operation/tombstone为进程内状态且有生命周期ID上限；实例消失无法证明旧执行已退出 | company/disclosure/statements provider接口；稳定operation/receipt恢复方案；类型化来源封套/字段字典/修订绑定 | Provider契约、重启/断网/修订/未收录/精度负例，原响应可复核；恢复不能将404当退出证明 |
| 金融语义与工具 | python/finrun_tools、finrun_data/normalization.py | 六核心字段/六指标、两固定补充工具；负债明细/现金收支缺失明确partial | 先建版本化字段注册表与期间/单位/归属模型；再增加流动性、应收、存货、负债期限等有来源字段；每个结论记录依赖 | 单位/累计/同比/重述/负基数/缺字段的金标准数据；扩展样本原文核对，禁止用aggregate推断明细 |
| Agent与模型 | python/finrun_agent/workflow.py、model.py、reports.py | 单个串行图；每步Go许可；两轮补充决策/两个工具/六发送；结构化解释受约束 | 拆步骤/状态/控制端口/模型适配/工具目录/报告验证；先保证相同输入可回放，再扩展研究问题与解释质量 | gate前后与副作用窗口故障，未知模型不重发，结构/语义负例；按相同样本评估正确性、覆盖、成本而非只数单测 |
| 监测 | runtimeapp/monitor_*.go、taskstore/monitor_*.go | 固定9点，检查循环串行执行；多处失败写入/入队错误被忽略；可靠性优先导致unknown待核对 | Scheduler/CheckService/VersionPolicy/BaselinePublication分开；错误可观测、限额内公平调度与人工对账入口 | 旧hash再现/迟到/partial/不兼容；检查长期占用、公平性、重启/单检查证明；发布仍一个事务 |
| 工件与证据 | internal/artifacts、internal/snapshot | 内容寻址/校验/owner注册已实现；named volume本机保存 | ArtifactStore接口、引用清单、备份/恢复与孤儿对象策略；一般JSON与财务Canonical类型隔离 | 损坏/缺失/并发排他写、引用完整性、备份恢复；不能把来源同值hash等同包含run身份的hash |
| API与网页 | internal/taskapi、runtimeapp/web/app.js | 前后端同源；单JS维护研究/控制/监测/身份异步状态；接口DTO手写 | 按session/research/monitor/report拆原生模块或再选框架；集中API client/类型契约、清晰状态和错误恢复 | owner/Origin/CSRF、迟到响应/切换身份/重复点击、刷新/下载/移动端；先迁移一视图，保留操作行为 |
| 可观测性与验证 | run_events、scripts/check_stage*.py | 持久事件和证据较完整，但无独立统一Trace/指标模块；62个Python脚本约9174行，部分新脚本缩进/结构不符合仓库约定 | 通用实验runner、秘密处理与环境/资源fixture；结构化诊断/耗时分解/Trace关联；产品启动与实验工具分开 | 不覆盖历史raw；单元/契约/PG/Docker/live分别报告；每次优化提供同条件前后测量 |

## 严重性与证据边界

明确可复现的工程问题：启动环境无法默认复用、当前Compose与S7入口不一致、总体架构文档与实现漂移。已确认设计限制：进程内来源operation、单执行位、固定金融字段/工具、缺少统一可观测模块。维护风险：具体组件耦合、大方法/状态机混杂、忽略部分控制循环错误。LOC只用于定位审查，不证明程序存在功能错误。

待实验验证：多订阅串行检查的延迟/公平性、每次建工具容器的实际成本、重启后的来源对账可用性、图状态与工件的重复体积、真实样本解释覆盖度。没有先测，不承诺性能提升比例。

## 重构顺序与阶段记录

| 阶段 | 内容 | 状态 | 完成条件 |
| --- | --- | --- | --- |
| R0 | 当前架构/债务/源码基线、区分历史设计 | complete | 本审查、静态源码清单，原S7索引/raw保全 |
| R1 | 稳定启动/配置、日常部署与验收分离、最小诊断 | planned | 用户能复用环境启动停止、数据持久；诊断指明配置/来源/执行层；独立验证环境 |
| R2 | Go执行核心与账本边界、迁移/错误/窄接口 | planned | 保留现有生命周期契约与原子发布，有可控故障测试 |
| R3 | 来源provider与金融字段/口径模型 | planned | 扩展字段前有来源证据和金标准，重启协议明确 |
| R4 | 计算工具与报告质量、Agent模块拆分/可回放评估 | planned | 相同样本对比数值/覆盖/模型预算；分离纯重构与新增分析能力 |
| R5 | 监测调度、工件恢复、执行后端与度量优化 | planned | 乱序/partial仍正确，有故障恢复及耗时/容量数据 |
| R6 | 网页模块、测试基座整理、集成部署与材料更新 | planned | 主流程真实浏览器、权限/故障/金融样本回归，形成新版本证据 |

每阶段单独设计、实现、回归、记录；只在相关契约/实现变更时重复适当实验。先保留单机模块化结构，在证据要求下扩展并发/网络/沙箱后端。增加Kubernetes、Redis或多Agent不会自动解决上述职责与语义问题。

## 代码定位

- [Runtime](../../internal/runtimeapp/runtime.go)、[Agent动作](../../internal/runtimeapp/agent.go)、[账本](../../internal/taskstore/store.go)、[来源](../../python/finrun_data/sources.py)、[图](../../python/finrun_agent/workflow.py)、[金融工具](../../python/finrun_tools/supplemental.py)。
- [当前部署脚本](../../scripts/stage7_services.py)、[历史Compose](../../deploy/compose.runtime.yaml)、[S7阶段证据](../evidence/s7-20261016.json)。
- 静态源码清单由scripts/audit_architecture.py生成，位于artifacts/refactor/architecture-baseline-20261016.json，不读取私有配置、不会访问网络或启动/停止服务。
