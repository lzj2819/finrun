# FinRun 逐功能开源复用与自主实现边界

核查日期：2026-10-14｜依据：[PRD](PRD.md)｜配套：[总体架构](ARCHITECTURE.md)  
状态：2026-10-14源码核查基线；2026-10-15 S0～S2完成Go SDK/固定工具、FastAPI/httpx来源服务与Go工件实际集成和容器验收，Agent/数据库等尚待后续阶段。当前事实见[STATUS](STATUS.md)。S2公司资料改为实际核实的官方CompanySurvey/PageAjax，替换未返回预期字段且连接不稳定的push2，见[S2记录](implementation/s2-finance.md)与[许可归属](../THIRD_PARTY_NOTICES.md)。

2026-10-20新增独立历史数据层：用户要求优先直接复用项目，已克隆AKShare与EdgarTools，在独立环境直接安装并调用AKShare 1.19.1/EdgarTools 5.62.0。7个官方SDK样例及8证券完整数据入口已实测；沪深三表、港股报告期及SEC财务事实直接调用SDK，保留原币金额所需的港股薄适配、标准化/缓存/校验。后文旧P0映射描述原六字段路径，不代表新入口也仅参考AKShare；详见[具体复用](implementation/history-data.md)与[证据](evidence/d1-history-20261020.json)。

## 1. 结论与采用方式

每个基础层都有现成实现可用，但未找到一个无需修改就能满足本PRD全部要求的完整项目。首版采用 **官方Docker/Moby SDK + LangGraph PostgreSQL检查点 + AKShare局部来源适配 + 通用Web/数据库库**，自己实现任务控制与发布协调、金融数据语义和监测事务。

| 标记 | 含义 | 对本项目的要求 |
| --- | --- | --- |
| 直接采用 | 调用上游稳定公开API，不复制内部实现 | 锁定兼容版本，接入并验证 |
| 局部改用 | 小范围复制并修改已核查的源码 | 保留原许可证/归属，记录提交和具体修改 |
| 参考 | 借鉴结构或实验，不作为运行依赖 | 不宣称已经复用了源码或拥有上游能力 |
| 自主实现 | 没有找到满足本PRD语义的即用模块 | 写本项目代码并通过对应AC，不能用库名替代验收 |

源码基线证明“有实现可读可用”，不证明第三方金融接口当前可访问、依赖可共同安装或Docker限制已生效。真实数据、真实模型与故障实验分别验收。

## 2. P0逐功能映射

| PRD | 已核查的GitHub实现与代码入口 | 采用方式 | FinRun需要完成的工作 |
| --- | --- | --- | --- |
| FR-01 股票/公司校验 | AKShare：[沪深证券列表](https://github.com/akfamily/akshare/blob/fe10d1decb705e5f43cc8ca3339ca39e580fb8f4/akshare/stock/stock_info.py)、[个股信息](https://github.com/akfamily/akshare/blob/fe10d1decb705e5f43cc8ca3339ca39e580fb8f4/akshare/stock/stock_info_em.py) | 局部改用，MIT | 代码规范、沪深A股支持集合、行业映射/排除金融、未知与来源失败分类；不能整用含北交所列表 |
| FR-02 最新定期报告发现 | AKShare：[巨潮公告](https://github.com/akfamily/akshare/blob/fe10d1decb705e5f43cc8ca3339ca39e580fb8f4/akshare/stock_feature/stock_disclosure_cninfo.py)、[东财个股公告](https://github.com/akfamily/akshare/blob/fe10d1decb705e5f43cc8ca3339ca39e580fb8f4/akshare/stock_fundamental/stock_notice.py) | 局部改用，MIT | 保留原公告ID/链接；识别报告期和修订、排除摘要/预告/快报；有界分页、来源后备和最新性说明 |
| FR-03 三表/不可变快照 | AKShare：[按报告期三表](https://github.com/akfamily/akshare/blob/fe10d1decb705e5f43cc8ca3339ca39e580fb8f4/akshare/stock_feature/stock_three_report_em.py)；[Pydantic](https://github.com/pydantic/pydantic) | 来源局部改用；类型库直接采用，MIT | 限定最新/上年同期取数；保留原JSON，验证累计期间、币种、单位、合并归属，Decimal归一化；冻结hash；修订无法绑定就等待 |
| FR-04 六项指标/四规则 | Python Decimal标准库；FinRobot：[纯计算模块](https://github.com/AI4Finance-Foundation/FinRobot/blob/2717499b8e30f242640af08c4ad9afd1113c2d45/finrobot_desktop/finrobot/engine/compute/operators/data_processor.py) | Decimal直接采用；FinRobot参考，Apache-2.0 | 六指标及两补充工具按PRD自行实现；同比配对、零/负基数、缺失与unknown规则状态、计算公式和来源引用。上游CAGR不是本项目指标成品 |
| FR-05 有界Agent工具决策 | LangGraph：[StateGraph](https://github.com/langchain-ai/langgraph/blob/ccb851effb7b4c6255add86dbeed577061475aff/libs/langgraph/langgraph/graph/state.py)、[AsyncPostgresSaver](https://github.com/langchain-ai/langgraph/blob/ccb851effb7b4c6255add86dbeed577061475aff/libs/checkpoint-postgres/langgraph/checkpoint/postgres/aio.py)；[openai-python](https://github.com/openai/openai-python) | 直接采用；LangGraph MIT，SDK Apache-2.0 | DeepSeek适配、两轮/两工具白名单、稳定tool_call_id消息链、Go step许可、跨attempt模型预算、结果台账；不启用SDK隐藏重试 |
| FR-06 报告/证据 | [Pydantic](https://github.com/pydantic/pydantic)；FinRobot：[NumericClaim](https://github.com/AI4Finance-Foundation/FinRobot/blob/2717499b8e30f242640af08c4ad9afd1113c2d45/finrobot_desktop/finrobot/engine/models/numeric_claim.py)、[数字叙述警告](https://github.com/AI4Finance-Foundation/FinRobot/blob/2717499b8e30f242640af08c4ad9afd1113c2d45/finrobot_desktop/finrobot/engine/compute/operators/audit/narrative_numeric_grounding.py)；Go模板 | 类型/模板直接采用；FinRobot参考 | 事实claim引用与数值/方向校验、假设标识、complete/partial；结构化JSON与固定Markdown/HTML渲染；正式报告发布事务。数字regex并不核对证据真假 |
| FR-07 任务列表/过程 | [pgxpool](https://github.com/jackc/pgx/blob/v5.11.0/pgxpool/pool.go)；Go标准库net/http、embed | pgx采用MIT；S3/S4实际实现使用标准路由与内嵌静态资产，未引入chi/Bulma | owner过滤、最近50项、事件序号与当前步骤、2秒详情轮询；数据库队列上限20、并发1。页面及CSS自写，监测视图S6接入 |
| FR-08 暂停/恢复/取消 | LangGraph图中断/checkpointer；Moby：[Inspect](https://github.com/moby/moby/blob/21a2258cf01135bdd0f2b06f3e2de538f00dc29f/client/container_inspect.go)、[Stop](https://github.com/moby/moby/blob/21a2258cf01135bdd0f2b06f3e2de538f00dc29f/client/container_stop.go)、[Kill](https://github.com/moby/moby/blob/21a2258cf01135bdd0f2b06f3e2de538f00dc29f/client/container_kill.go) | 直接采用原语，MIT/Apache-2.0 | 固定gate与新attempt许可、旧执行退出确认、同thread恢复、数据operation取消、资源清理、时间水位记账、迟到回调拒绝；完整状态机自行实现 |
| FR-09 容器工具约束 | Moby：[HostConfig/Resources](https://github.com/moby/moby/blob/21a2258cf01135bdd0f2b06f3e2de538f00dc29f/api/types/container/hostconfig.go)、[Attach](https://github.com/moby/moby/blob/21a2258cf01135bdd0f2b06f3e2de538f00dc29f/client/container_attach.go)、[Wait](https://github.com/moby/moby/blob/21a2258cf01135bdd0f2b06f3e2de538f00dc29f/client/container_wait.go)、[stdcopy](https://github.com/moby/moby/blob/21a2258cf01135bdd0f2b06f3e2de538f00dc29f/api/pkg/stdcopy/stdcopy.go)；OpenSandbox回收源码 | SDK直接采用；OpenSandbox参考，Apache-2.0 | 固定镜像/schema/entrypoint、禁网与资源策略、JSON帧和流量上限、超时回收、标签对账；工具无凭据；实际限制实验 |
| FR-10 财报更新监测 | cron：[时区option](https://github.com/robfig/cron/blob/ccba498c397bb90a9c84945bbb0f7af2d72b6309/option.go)、[进程内防重入](https://github.com/robfig/cron/blob/ccba498c397bb90a9c84945bbb0f7af2d72b6309/chain.go)；pgx事务 | 直接采用时间/事务原语，MIT | 订阅与检查持久化、初始完整基准、两水位、数据版本hash、analysis slot、冻结比较基准、partial规则、乱序发布与事件去重自行实现 |
| FR-11 最小任务权限 | [Go HTTP/crypto标准库](https://github.com/golang/go/tree/master/src)、chi中间件 | 直接采用原语，BSD-3-Clause | 两组配置演示token→签名会话→服务端owner；对象查询/控制/下载授权、同源写检查；用户与内部attempt身份分开 |
| FR-12 故障诊断 | [Go slog](https://github.com/golang/go/tree/master/src/log/slog)、Python logging；[pytest](https://github.com/pytest-dev/pytest)、[testcontainers-go](https://github.com/testcontainers/testcontainers-go) | 日志/测试基座直接采用 | 统一关联字段、持久业务事件、时间/预算/清理证据、来源/模型分类、脱敏；编写能够验证竞态和故障窗口的实验 |

金融来源/Agent详细证据见[金融复用核查](research/architecture-finance-reuse.md)，容器流程见[Runtime复用核查](research/architecture-runtime-reuse.md)，页面/事务/权限见[平台复用核查](research/architecture-platform-reuse.md)。

## 3. 支撑模块、版本与兼容门槛

以下是**候选锁定基线**，不是已经生成的go.mod或Python锁文件。release、子模块tag与main源码版本分开记录；共同安装/构建通过之后才能确定实际依赖集合。

| 模块 | 仓库、许可与核查基线 | 实施门槛 |
| --- | --- | --- |
| Docker客户端 | [moby/moby](https://github.com/moby/moby)，Apache-2.0；`client/v0.6.2`，API `v1.56.1`；固定提交见上表 | Go≥1.24；使用新`client.New`/options API，先测试当前Linux Engine协商，不混用旧docker/docker SDK教程 |
| HTTP路由 | [go-chi/chi](https://github.com/go-chi/chi)，MIT；`v5.4.0` | 只使用路由/中间件，不将其当认证授权产品 |
| PostgreSQL驱动 | [jackc/pgx](https://github.com/jackc/pgx)，MIT；`v5.11.0` | 真实PostgreSQL验证事务；连接池不是业务任务队列 |
| 业务迁移 | [pressly/goose](https://github.com/pressly/goose)，LICENSE为MIT；`v3.29.0` | 采用独立迁移CLI或pgx stdlib桥接`database/sql`，不能把pgxpool直接传给goose |
| 时钟 | [robfig/cron](https://github.com/robfig/cron)，MIT；`v3.0.1` | 成熟、更新低频；显式Asia/Shanghai与tzdata；不依赖内存防重入完成持久去重 |
| 网页样式 | 原候选 [jgthms/bulma](https://github.com/jgthms/bulma)，MIT；S4最终未引入 | 实际使用本地自写CSS，内嵌资产无CDN依赖；不把候选调研计为实际开源依赖 |
| 数据HTTP服务 | [fastapi/fastapi](https://github.com/fastapi/fastapi)，MIT；公开仓库确认async/Pydantic集成 | 首个依赖验证步骤再锁发布版本；operation任务生命周期、取消/ACK自行实现，不用BackgroundTasks伪装持久任务平台 |
| Python类型 | [pydantic/pydantic](https://github.com/pydantic/pydantic)，MIT；`v2.14.1` | Python 3.11候选；金融Decimal字符串与业务语义额外校验 |
| 来源适配 | [akfamily/akshare](https://github.com/akfamily/akshare)，MIT；`fe10d1de...`源码version `1.19.1` | 不默认安装完整AKShare；局部HTTP异步适配、限定报告期、原响应保留。源码version不自动等同PyPI发布 |
| 图/检查点 | [langchain-ai/langgraph](https://github.com/langchain-ai/langgraph)，MIT；core `1.2.15`与checkpointer-postgres `3.1.3`源码基线 | 包分别锁；异步连接autocommit与dict_row；初始化迁移；sync持久化和固定interrupt实验 |
| 模型客户端 | [openai/openai-python](https://github.com/openai/openai-python)，Apache-2.0；release `v3.31.0`，main源码基线`86cae507...` | 仅调用公开AsyncOpenAI接口配置DeepSeek base_url/model；`max_retries=0`。该版本使用httpx2，不能注入旧httpx传输；Worker与数据服务分镜像验证依赖 |
| 共享Schema | [santhosh-tekuri/jsonschema](https://github.com/santhosh-tekuri/jsonschema)，Apache-2.0，`v6.0.3`；[python-jsonschema/jsonschema](https://github.com/python-jsonschema/jsonschema)，MIT，`4.26.0` | JSON Schema 2020-12；本地加载同一Schema；跨语言相同正反例，不任意联网解析引用 |
| API描述 | [OAI/OpenAPI-Specification](https://github.com/OAI/OpenAPI-Specification)，Apache-2.0 | 选择OpenAPI3.1兼容Schema方言；文档不会自动生成权限检查 |
| 验证框架 | [pytest-dev/pytest](https://github.com/pytest-dev/pytest)，MIT `9.1.1`；[testcontainers/testcontainers-go](https://github.com/testcontainers/testcontainers-go)，MIT `v0.44.0` | 普通go test/pytest＋真实测试数据库；Testcontainers可选，与测试Compose二选一；不替代真实工具隔离实验 |

Python服务分镜像的目的之一是允许来源客户端与模型SDK各自锁HTTP依赖；共享业务类型包不引入网络SDK。DeepSeek模型名称是配置项，实施时以其官方可用模型/API为准，不在设计文档中保证旧型号长期存在。[DeepSeek工具调用协议](https://api-docs.deepseek.com/guides/tool_calls)

## 4. 可以改什么、不能直接照搬什么

### 4.1 AKShare：复用请求映射，改执行与保真

现有公告DataFrame转换会丢失部分原ID/链接，多个请求没有timeout，三表函数倾向取得全历史。FinRun只改用目标端点的参数、字段映射与必要解析，改为可取消的有界异步HTTP，保留请求参数、响应字节、时间、hash与原始身份。

三表按最新公告已确定的报告期与上年同期读取；从原JSON直接Decimal解析，避免先float再转Decimal。字段协议/实际财报不能证实的币种、累计期间或会计归属返回未知。公告更正与数值版本不自动绑定。自有adapter需要真实三家公司样本核对；MIT源码复用不替代来源网站的使用条件。

### 4.2 LangGraph：复用图恢复，自己协调进程

直接采用StateGraph与官方Postgres saver。图中仅保存快照/结果引用、稳定逻辑步骤和版本；密钥、旧attempt许可、DataFrame不进入图状态。固定gate每次interrupt；正常由driver取得Go许可并自动继续。恢复副作用节点必须重新取得当前attempt许可。

LangGraph不负责停止Docker工具、证明旧Worker已死、累计模型调用数、两用户权限或正式报告发布。外层控制与图状态由本项目桥接，P0不自动失联接管。

### 4.3 Docker/OpenSandbox：用管理API，借鉴回收

直接使用Moby Create/Attach/Start/Wait/Inspect/Stop/Kill/Remove。官方CLI [start顺序](https://github.com/docker/cli/blob/5c8bfb2844dc69430055313c175c80a09dc9d187/cli/command/container/start.go)仅参考，不导入终端实现。

OpenSandbox参考点：[启动恢复扫描](https://github.com/opensandbox-group/OpenSandbox/blob/d87a5c9ce4ebfc19df2a21f84617759696eeac92/server/opensandbox_server/services/docker/docker_service.py#L426)、[超时回收](https://github.com/opensandbox-group/OpenSandbox/blob/d87a5c9ce4ebfc19df2a21f84617759696eeac92/server/opensandbox_server/services/docker/docker_service.py#L336)、[删除集成测试](https://github.com/opensandbox-group/OpenSandbox/blob/d87a5c9ce4ebfc19df2a21f84617759696eeac92/server/tests/test_docker_delete_integration.py)。P0不运行其server/execd/sidecar；FinRun需按自己的DB意图与Docker标签交叉对账。

恢复保存工作流检查点和不可变工件，重新启动Worker。它不是Docker进程内存快照；暂停不用Docker pause，工具tmpfs退出后不能用来恢复结果。

### 4.4 FinRobot：参考证据结构，不采用完整业务引擎

参考NumericClaim、计算/解释分离与引用台账。其数据归一化包含USD/TTM/float等设定，不能直接用于A股累计同比；其数字文案警告也不证明模型数字与来源一致。FinRun自行实现固定claims、数值与方向匹配、假设标记及确定性报告渲染，不增加FinRobot整套依赖。

## 5. P1/P2也有候选，但不计入一个月首版

| PRD | GitHub候选 | 能复用的能力 | 仍需设计/验证 |
| --- | --- | --- | --- |
| FR-13 跨语言Trace | [opentelemetry-go](https://github.com/open-telemetry/opentelemetry-go)、[opentelemetry-python](https://github.com/open-telemetry/opentelemetry-python)，Apache-2.0 | Trace Context、span与exporter API | HTTP注入提取、Collector、容器父span关联；未集成不声称已有跨语言Trace |
| FR-14 自动失联接管 | [River事务/唯一任务例子](https://github.com/riverqueue/river/blob/f18e3922254a166be5fc281691bd17076c5710f1/example_unique_job_test.go)，MPL-2.0，仅参考；LangGraph持久状态 | 队列/检查点原语 | 全路径租约、epoch、旧容器与checkpointer写入保护；单Go token不能阻止旧Python直接写库，没有现成即用组合 |
| FR-15 Kubernetes或MicroVM | [kubernetes-sigs/agent-sandbox](https://github.com/kubernetes-sigs/agent-sandbox)，Apache-2.0；[TencentCloud/CubeSandbox](https://github.com/TencentCloud/CubeSandbox)，Apache-2.0，既有核查见Runtime报告 | 前者CRD/controller与生命周期；后者MicroVM基础设施参考 | 二选一做SandboxBackend；K8s编排把底层隔离交给RuntimeClass；MicroVM须Linux/KVM验证，不能假设Windows Docker直接支持 |
| FR-16 原文/段落证据 | [jsvine/pdfplumber](https://github.com/jsvine/pdfplumber)，MIT | 原生文本PDF页对象、文本/表格提取 | 安全下载/大小限制、报告匹配、段落/页码定位、抽取质量；不提供OCR，扫描件另定方案 |
| FR-17 批量/北交所/更多模型 | AKShare证券与来源代码；openai-python公共接口 | 来源/模型客户端基础 | 排队公平、BSE支持集合/公告/字段验收、模型兼容与预算；不是添加开关即可完成 |

仅核查P1候选公开能力，不在本轮锁定其完整生产依赖。原文PDF能力不反向成为P0三表的必需来源。

## 6. 验收责任到模块

| PRD验收 | 主要负责模块 | 核查上游后仍需实际证明 |
| --- | --- | --- |
| AC-01～04 | finance-data、Agent、Go快照/发布 | 三家真实在线闭环、范围错误/来源故障区分、最新季报与修订待确认，不借旧/样例数据成功 |
| AC-05～07 | 计算工具、Agent决策/证据验证 | 累计口径、缺失/不适用、两工具轨迹、错误claim/Key失败拒绝正式发布 |
| AC-08～10 | Go executor、图driver/checkpointer | 暂停边界、旧执行与数据operation退出、重复恢复仅一个attempt、旧快照不漂移 |
| AC-11～12 | Go控制/发布/工件 | 取消与成功竞态唯一终态、候选不公开、重复发布/故障窗口无重复报告和事件 |
| AC-13～14 | auth、仓储层、sandbox | A/B权限、实际联网/越界/超限阻止与清理，配置项本身不是验收证据 |
| AC-15～16 | monitor、来源operation、发布事务 | V1/V2/V3乱序、partial保留基准、等待/失败重试、重启当前版本去重 |
| AC-17 | runs、operations、预算记账、对账 | 20队列/并发1、请求去重、跨attempt预算、时间片只计一次、残留资源识别 |
| AC-18 | 样例入口、网页/导出 | 明确online/sample；受控演示与真实财报新披露分别说明 |

## 7. 本月自有成果与交付边界

适合最终简历展示的自有代码是：Go状态机/动态执行协调、Docker固定工具管理、有界模型操作台账、跨attempt恢复和预算、不可变输入/正式发布、监测版本和事件事务、来源口径与证据验证，以及可复现故障实验。

LangGraph图引擎、Docker容器引擎、PostgreSQL、HTTP/类型库以及上游金融接口明确列为复用。简历数字只能来自最终实验记录；本轮未获得吞吐、启动时延、恢复成功率或实际覆盖率，不能预先填写这些结果。

实施从三个验证门槛开始：当前Docker Linux Engine与SDK工具闭环；三家公司真实来源快照/口径；Python依赖兼容与DeepSeek真实工具调用。任何门槛不通过时保留失败证据并调整对应adapter/版本，再进入完整状态机，不用模拟结果替代在线闭环。
