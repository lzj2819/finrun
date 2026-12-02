# 历史数据接入 I0：源码核查与待确认设计

日期：2026-10-20。状态：源码静态核查完成；范围已确认，关键设计待确认，尚未实施产品接入。

## 已确认决策

- 本轮范围 C：网页历史数据查看、确定性指标、Agent 报告、监测。
- 沪深、港股、美股非金融企业均接分析报告；金融股先只展示数据，不套用旧非金融规则。
- 沿用此前已经确认的数据层约束：17 字段、12 个实际展示期/最多 20 个依赖期、原币、缺失解释、24 小时缓存、强刷失败不回退、显式旧版本、免费来源与 SDK 直接复用。
- 交接文档中的其他建议仍待确认。已有明确决策不重复提问。

## 实际链路和缺口

现有产品：网页 → Go taskapi/taskstore → Runtime fetch → dataapi.Begin(kind=bundle) → Python 旧封套 → FreezeOnline → 六字段两期快照 → 指标/Agent/报告；监测经 BeginCheck(kind=check_version) 使用旧版本与基准。

独立数据层：CLI 或 Python operations(history_bundle) → HistoryService → HistoryProvider/SDK → history-envelope.1.0（financial-history.1.0）→ 本机不可变缓存。尚无 Go 产品入口。

| 边界 | 本轮核查依据 | 缺口 |
| --- | --- | --- |
| 历史操作 | `python/finrun_data/app.py`、`operations.py`、`sources.py` | Python 已有入口；Go `internal/dataapi/client.go` 仍只发 bundle，`monitor.go` 只发 check_version；需沿用实例、终态、取消、退出及 ACK 协议接入新合同。 |
| 封套冻结 | `internal/artifacts/freeze.go` | 只接受 0.2.0、旧 snapshot、A 股模板 4 和旧来源绑定；无法接收跨市场历史合同。缓存不是 owner/run 冻结收据。 |
| 大小限制 | `internal/snapshot/canonical.go`、`internal/artifacts/store.go`、`python/finrun_data/operations.py` | Go 通用解码/HTTP/工件当前为 32MiB；Python 旧结果为 16MiB、新历史结果为 24MiB；旧冻结原始响应单份 1MiB/合计 8MiB，历史原始合计 12MiB。必须逐层核算外层 operation、JSON/Base64 和落盘，不能误认 Go 旧上限为 16MiB，也不能直接全局放宽。 |
| 身份与持久化 | `internal/taskstore/types.go`、`monitor_types.go`、`internal/taskapi/api.go` | 任务和订阅以 CompanyCode/交易所提示及旧合同组织；无历史查看 API。需确认新旧入口、合同版本、幂等键及迁移策略。 |
| 暂停恢复/重试 | `internal/runtimeapp/runtime.go`、`agent.go` | fetch 冻结旧 snapshot，工具和 Agent 按 SnapshotRef 读取。新路径需保证同 run 恢复仍用同一冻结历史，不能重新查询最新替换输入。 |
| 指标 | `python/finrun_tools/protocol.py`、`metrics.py`、`supplemental.py` | 当前六字段、current/previous、CNY/yuan、自然年累计校验。同比和比率不能通过删除校验直接推广。新指标清单、公式、期间匹配及缺失状态待确认。 |
| Agent/报告 | `python/finrun_agent/workflow.py`、`reports.py`、`contracts/schemas/report.schema.json` | 旧证据 ID、指标绑定、claims 和导出投影均需版本化适配；不能只改提示词。 |
| 行业识别 | `python/finrun_data/history_provider.py` | CN 有 company_type/industry；HK 保存模板；US sector_template 来自 submissions.sic 或 not_classified。需明确可靠的金融/非金融资格判定；当前字段不能视为三市场已具备统一行业分类。 |
| 监测 | `internal/runtimeapp/monitor_loop.go`、`monitor_inputs.go`、`monitor_api.go` | 仍走旧快照、财务有效 hash、完整基准与规则。需确认变更范围、修订及 partial 的新语义；不能以每次观察时间或 HTTP hash 变化自动触发报告。 |
| 网页 | `internal/runtimeapp/web/index.html`、`app.js` | 只有财报研究/监测，研究明确沪深非金融；缺市场选择、历史查看和版本/缓存/缺失原因投影。 |
| 部署 | `deploy/Dockerfile.data`、`compose.runtime.yaml`、`scripts/stage7_services.py` | 镜像只装 requirements-data.lock；未包含新 SDK 环境。实际 S7 数据容器只读、512MiB/64 PID、32MiB tmpfs，无历史持久缓存挂载/SEC 专用注入。Linux 锁、非 root 权限及资源预算需验证和确认。 |

## 待确认事项与后续顺序

1. 指标清单：沿用六项还是增加流动比率、应收/存货、TTM 等；随后逐项确认公式、非正分母及不规则财年处理。
2. 兼容策略：旧任务/报告/订阅的保留、旧入口并存与否、是否迁移。
3. 首次分析是否接受 24 小时有效缓存；“最新”与监测是否强刷。既有 TTL 和失败规则不变。
4. 监测：触发字段及展示/依赖期范围、频率/冷却、partial 和完整基准、跨币种重述。
5. 行业识别缺失时行为及是否补充身份来源；新报告的金融资格必须可验证。
6. 部署：缓存/冻结存储、容量/清理策略、SDK 临时空间与资源预算。
7. 真实模型验收的调用/成本上限。

范围确认后继续逐阶段提问；以上不作默认批准。待关键决策明确，再形成可评审设计及验收表，请用户确认后实施。

## 本阶段验证与证据

- 已阅读 AGENTS.md、交接/启动提示词/数据层说明、STATUS、PRD、现有进度文件及 D1 索引，并核查上述源码。根目录 `.git` 不存在；未初始化 Git。
- 本轮只做静态核查与追加记录；未运行测试、Docker、数据库、真实来源或模型，未启动/停止服务，未读取私有配置。D1 与 S2～S7 数字仅是历史证据，不能作为本轮验收。
- PowerShell profile 首次读取触发 conda 编码错误，之后用 login=false 及 UTF8 重读；搜索中猜测的 server.go/monitor_checks.go 不存在，已改从 rg --files 定位实际 api.go/monitor_loop.go。均为核查工具问题，无产品变更。
- 独立源码 hash 索引：`docs/evidence/history-integration-i0-20261020.json`。本文件只记录事实与未决项，不是已批准设计。


## 2026-10-20 用户确认 M2、TTM、K1

- 用户原文：M2，加入 TTM，K1。已确认十项M2指标、加入TTM，以及旧功能/旧合同继续可用、新流程独立版本且不迁移旧数据。
- 新增docs/implementation/history-integration-design.md待确认草案；TTM字段/同比、逐期计算范围、异常政策等尚未确认。未将候选方案整体追认为批准。
- 本次只更新设计和决策记录，无产品源码/数据库/服务变更，无新增测试、联网来源或模型调用。


## 2026-10-20 TTM与严格计算政策确认

- 用户原文：五项加同比、逐期计算、同意严格政策。确认五项TTM及各自同比，对12展示期逐期计算，最多20期依赖；采用已提议累计法、实际财年核对及非正分母/不可比处理。
- 已更新当前设计状态；新增docs/implementation/history-integration-monitor-options.md，F1刷新/V1触发/S1调度均为待确认候选，规则/基准及部署等后续确认。
- 此次仅源码静态核查与文档记录，无产品改动，host/PG/Docker/浏览器/来源/模型测试均未运行；未覆盖旧证据。


## 2026-10-20 刷新与监测行为确认

- 用户对上一轮三项答复“同意三项”，确认F1有效缓存作为普通查看/新研究输入、强制最新/监测强刷；V1首次订阅及新报告期/12展示期17字段/实际依赖有效变化自动研究；S1启动/每天北京时间09:00检查、手动60秒冷却。
- 已同步设计与候选文档；规则阈值和partial基准尚未确认。源码确认旧publishMonitor在整体partial时提前返回，不推进基准；新流程提供逐规则B1与整份B2的可评审取舍，不自动变更旧语义。
- 此次仅静态核查、决策和设计记录，无产品源码或服务/数据库变更，无新增来源/模型或回归验证。显式猜测的测试文件不存在，不据此声称已有对应测试覆盖。


## 2026-10-20 四条规则与B1确认

- 用户原文：启用四条，B1。确认新版最新一期四条演示规则与逐规则基准，明确允许整体partial时证据完整且可比较的规则独立更新/解除；K1旧订阅保持原行为。
- 已同步设计及监测文档；新增docs/implementation/history-integration-operations-options.md，O1必要行业/财年元数据、O2部署容量、O3真实模型验收预算均待确认。
- 本次仅源码读取和设计记录，无产品/服务/数据库变更，无新增host/PG/Docker/来源/模型/浏览器测试。旧证据保留，新的候选不当成已实现。


## 2026-10-20 O1/O2/O3确认与完整设计提交

- 用户原文：同意三组。批准必要行业/财年元数据有界补充；数据容器1CPU/1GiB/128PID、临时256MiB；新缓存2GiB/新冻结3GiB、达到上限拒写不自动删；新版每owner10订阅与旧独立计数；三市场各1个live run/累计18次发送预留，失败未知计数，不自动追加。
- 已创建docs/implementation/history-integration-contract.md（review-1），统一公开API、v7增量迁移、合同路由、可信冻结/限量、严格指标证据、B1事务基准、部署和I0～I5验收。具体技术设计等待用户最终确认后实施。
- 新核查发现schema.sql到v6、Migrate仅version<6执行，runs和monitors有六位CN硬CHECK；旧工具schema锁定0.1.0，Agent/Worker/模型边界各不相同，均在主设计列明。
- 产品源码未改；本轮功能测试/PG/Docker/浏览器/实时来源/模型均not_run。只验证文档链接、设计工件hash及被检源码未变，历史证据不覆盖。
