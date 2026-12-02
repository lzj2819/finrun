# 新数据层接入项目：交接文档

日期：2026-10-20。状态：独立数据层已完成；本文为下一轮建议方案，不代表产品接入已经实施或方案已获用户确认。

## 1. 新对话的目标与第一步

把已实现的多市场历史数据服务接到现有FinRun产品中，让用户能够在现有工作台使用这些数据，并在口径可靠的前提下逐步用于计算、Agent报告和监测。

**第一步不是直接改接口，而是读代码核实边界、向用户确认本轮范围，再冻结接入合同。** 用户明确要求：不明确的内容和需要作出的决策都要提问，不得自行判断。本文中的“建议”不构成用户批准。

建议路线：先打通数据展示和版本冻结，再接确定性指标与报告，最后接监测。用户也可以选择一次完成，但仍应分阶段验收。

## 2. 已经确认的需求，不要重复询问

- Go负责Runtime，Python负责金融数据/Agent；本机Windows/WSL2、Docker部署方向，现有Docker SDK沙箱管理方式。
- 数据覆盖沪深金融及非金融、港股、美股；不是少数股票白名单，但不保证任意证券均可获取。
- 免费来源。沪深三表直接调用AKShare；港股用AKShare发现报告期，原币金额用东方财富薄适配；美股使用EdgarTools与SEC。
- 17字段；展示最近12个实际报告期，允许超过三年；最多获取20期供后续计算依赖。不得把港股半年报强行补成季度数据。
- 原币，不自动换汇。不等价、不适用、无法确认或未返回的字段留空并解释，不能补零、不能让模型猜数。
- 缓存24小时，可强制刷新；刷新失败明确失败，旧版本只允许显式查看；保留原始响应和观察到的版本。
- 大型美股用SEC证券映射及财务事实确定身份/期间，不取全文公告或完整提交历史；新入口原始响应合计上限12MiB，封装结果上限24MiB。
- 用户已经批准SDK直接接入，之前也已完成克隆和官方样例验证；不要重新设计一套取数SDK。
- 上一轮只授权数据获取、标准化、缓存和验证，明确暂不接计算/Agent/网页/监测。现在用户提出下一轮接入，但具体交付范围尚待确认。

## 3. 当前实物、证据与使用方式

工作目录：`E:\pythonproject\金融agent实习项目`。先读根目录AGENTS.md、[STATUS](../STATUS.md)、[数据层说明](history-data.md)、[独立证据](../evidence/d1-history-20261020.json)，再读本文涉及的源码。该目录此前没有根Git元数据；先核实，不擅自初始化或回滚。

| 已有组件 | 路径与职责 |
| --- | --- |
| 标准模型 | `python/finrun_data/history_model.py`：17字段、期间、原币、来源绑定和hash |
| 取数/标准化/重放 | `python/finrun_data/history_provider.py`：HistoryProvider、replay、专用SEC配置读取 |
| SDK执行 | `python/finrun_data/sdk_worker.py`、`sdk_acquire.py`：隔离子进程、限流、限量、取消和退出 |
| 缓存 | `python/finrun_data/history_cache.py`：HistoryService、24小时、不可变版本、显式历史读取 |
| 独立命令 | `python/finrun_data/history_cli.py` |
| 数据服务入口 | `python/finrun_data/app.py`、`operations.py`、`sources.py`：新增`history_bundle`，沿用鉴权、实例、终态、取消和ACK |
| 合同 | `contracts/schemas/history-envelope.schema.json`；`history-envelope.1.0`包含`financial-history.1.0` |
| SDK依赖 | `deploy/requirements-history-sdk.txt`；Windows Python3.14完整依赖快照另存，不等于Linux锁文件 |
| 回归 | `tests/python/test_history_data.py`；`scripts/validate_history_api.py`、`validate_history_delivery.py` |

在项目根PowerShell中：

```powershell
$env:PYTHONPATH = 'python'
python -m finrun_data.history_cli --market CN --code 600036
python -m finrun_data.history_cli --market HK --code 00700
python -m finrun_data.history_cli --market US --code JPM
```

输出：`artifacts/history/<market-code>/<唯一目录>/envelope.json`、`fields.csv`、`summary.json`。缓存：`.cache/history-data`，可通过`FINRUN_HISTORY_CACHE_DIR`指定。

新数据服务使用`POST /v1/operations`、`kind=history_bundle`，payload含`market/code/refresh`或显式`version`，不是另建了一个公开Go股票接口。具体协议以app、operations及说明为准。

现有验证：7个SDK样例；8家公司完整取数/20期/12展示期/schema/离线重放；3例真实本机TCP；银行正式PDF8个金额核对；Python192项发现、191通过、1因主机缺PG saver依赖跳过。8家公司均为partial，不能称17字段全部齐全。未验证新SDK的Linux镜像、产品页面或模型报告接入。

## 4. 接入障碍：已从代码确认

| 边界 | 当前实现 | 下一轮必须处理的问题 |
| --- | --- | --- |
| Go取数客户端 | `internal/dataapi/client.go`的Begin发送`kind=bundle`；`monitor.go`发送`check_version` | 新增独立历史调用与限量分支，保留实例校验、取消、退出确认和ACK；不能只换kind |
| Go冻结工件 | `internal/artifacts/freeze.go`的FreezeOnline验证旧`source-envelope 0.2.0`与snapshot | 新历史封套不能传入旧FreezeOnline；需版本化冻结合同与来源校验 |
| 大小/解码 | `internal/dataapi/client.go`、`internal/artifacts/store.go`依赖旧snapshot限量；旧原始响应校验合计8MiB | 从HTTP外层operation包装、JSON解码、Base64到磁盘逐段核查；历史结果24MiB不等于外层HTTP响应24MiB；不能全局放宽旧限制 |
| 任务身份 | `internal/taskstore/types.go`、`internal/taskapi/`、`internal/runtimeapp/`围绕旧CompanyCode | 市场+代码+交易所身份、持久化、幂等、旧任务读取及迁移必须一起设计 |
| Runtime入口 | `internal/runtimeapp/runtime.go`的fetch；`agent.go`的冻结输入读取 | 数据必须先冻结再供工具/Agent使用，恢复和重试不能改为重新查询最新 |
| Python计算 | `python/finrun_tools/protocol.py`、`metrics.py`、`supplemental.py` | 六字段current/previous旧快照，校验CNY/yuan/consolidated、自然年累计值；不能直接吃历史封套 |
| Agent/报告 | `python/finrun_agent/workflow.py`、`reports.py`、`contracts/schemas/report*.json` | 输入、工具证据ID、claims校验和导出都是旧合同；多期趋势不能只改提示词 |
| 监测 | `internal/runtimeapp/monitor_*.go`、`internal/taskstore/monitor_*.go`、`internal/dataapi/monitor.go` | 市场身份、刷新语义、财务有效hash、完整基准、版本变化及旧订阅兼容 |
| 网页 | `internal/runtimeapp/web/`、`internal/taskapi/` | 需要市场选择、数据来源、12期原币数据、缺失原因、观察时间及版本；现有网页仍是旧研究流程 |
| 部署 | `deploy/Dockerfile.data`、`deploy/compose.runtime.yaml`、`scripts/build_data_image.py`、`stage7_services.py` | 旧数据镜像无新SDK；只读文件系统下需要可写SDK临时目录与缓存卷、UID权限、SEC配置、资源验证 |

注意：`deploy/compose.data.yaml`是历史S2入口；实际应用启动以S7部署说明及脚本为准，不要假设存在`deploy/compose.yaml`。

## 5. 第一轮必须问用户的问题

建议先问前两项，随后随阶段澄清；能从当前代码或已有决策确定的内容不重复问。

1. **本轮交付范围**：A先接现有网页的多市场历史数据查看；B同时接确定性指标和Agent报告；C还包含监测。建议先A，再分阶段推进B/C。选择A时不要为页面展示改造全部研究任务。
2. **报告市场顺序与行业范围**：是否先沪深非金融接通分析，再港美股；金融股先只展示数据还是同时设计银行/保险/证券专属分析？不要直接复用旧非金融风险规则。
3. **新增指标清单与公式**：同比、TTM、流动比率、应收/存货、自由现金流等分别是否需要，适用行业、分母为负/为零、缺失依赖及期间不规则如何呈现？旧“购建长期资产支付额”不天然等于严格资本支出或自由现金流。
4. **首次查询时效**：是否接受24小时内缓存作为新研究输入并显示观察时间；手动“最新”和监测检查是否必须强刷？原缓存规则已确认，不能擅自改变TTL或用过期数据冒充最新。
5. **旧任务兼容**：旧报告/任务/订阅是否保留可读，旧入口是否并存，是否需要历史任务迁移？建议旧数据保持原合同，新输入显式版本化，但需用户确认。
6. **监测语义（选C时才问）**：按哪些字段/展示期/依赖期变化触发研究，刷新频率和冷却、partial的处理、跨币种重述如何处理？继续保持partial不解除风险的旧规则，除非用户明确修改。
7. **部署存储运维**：缓存/冻结工件共享方式、容量与清理策略、SDK临时空间、Linux资源预算。不可静默删除历史版本、数据库或原证据。

## 6. 分阶段实施建议（顺序待用户确认）

### I0：核实、问答与冻结设计

- 读最新源码和本交接，输出“当前链路→目标链路”及差异；先更新本文快照，不盲信历史测试数字。
- 记录用户选择与明确排除范围，给出API/数据合同、数据库迁移与兼容策略、组件变更清单。
- 交付建议文件：`docs/implementation/history-integration-design.md`、决策记录及验收表。未确认的部分标pending，继续做无依赖的只读核查。
- 完成条件：本轮范围与关键决策已确认，接口输入/输出、失败状态与验收方法可评审。

### I1：Docker中的数据能力与Go可信接入

- 在Linux目标Python版本核验SDK依赖，生成可复现锁；Windows依赖快照不可直接当Linux锁使用。
- 适配SDK解释器、非root缓存和临时目录、专用SEC识别配置及必要资源。镜像/日志不得包含私有配置；禁止传入模型密钥给SDK子进程。
- 按确认的范围实现Go历史操作客户端、历史结果解码/校验/存储；沿用操作许可、归属、取消、退出确认和ACK。
- 设计历史冻结记录：证券身份、数据/映射版本、原币、观察时间、input/effective hash、来源对象、任务关联；“缓存”不能替代任务冻结。
- 验收：真实Docker三市场取数/缓存；强刷失败不回退；子进程取消退出；结果大小边界（含外层包装）；重启后缓存/冻结对象仍可核对；未授权/跨owner/篡改/未知终态负例。

### I2：工作台历史数据查看（选择A的交付终点）

- 增加市场及代码输入、异步状态、12期字段表、原币与起止日、缺失原因、观察时间、来源/版本、缓存状态和强刷/显式历史查看。
- 页面仅展示用户授权的数据对象；隐藏原始大响应和私有SEC联系信息，提供必要的来源追溯或受控导出。
- 保留原有研究入口的清晰适用范围；“数据可查看”不能显示为“该市场已支持完整研究”。
- 验收：真实浏览器完成三市场查询、刷新失败、缺失字段、跨owner拒绝、刷新页面与导出；无意外模型调用。

### I3：确定性分析输入与指标（选择B时）

- 设计版本化analysis输入，可引用冻结历史的20期，输出显示12期；不要把非CNY或非自然年数据伪装成旧snapshot。
- 指标由确定性代码计算；逐字段检查币种/单位、instant/duration、起止时间、合并口径和可比性。按已确认公式选择去年同报告期、TTM依赖，不用相邻一行冒充同比。
- 美股年度/季度/累计事实、52/53周财年、港股半年报、金融行业不适用及缺失数据分别有明确状态和解释。无法可靠推导时返回不可计算。
- 交付新schema/fixtures、计算与证据绑定；保留旧路径回归。
- 验收：手算golden fixtures及反例（缺期/重述/重复/零负分母/币种不同/银行/不规则财年），抽样对照正式财报；不是仅测试代码自身输出。

### I4：Runtime、Agent和报告（选择B时）

- 新任务引用冻结数据及指标版本；更新工具协议、证据ID、Agent可见目录、claims校验、报告schema及JSON/Markdown/网页投影。
- 优先复用现有LangGraph、工具执行、预算、发布事务，不重建Agent框架。模型只解释可验证证据，不能自行填财务数值或生成未确认行业风险结论。
- 保持同run暂停/恢复使用同一冻结数据；冻结失败重试、新run关系、唯一发布、未知模型结果阻止重复发送及旧任务兼容。
- 验收：先mock端到端与故障注入，再有界真实DeepSeek验证（需按用户确认的次数/成本上限执行），区分模型替身和真实模型证据。

### I5：监测、兼容与最终交付（选择C时）

- 对市场/代码/交易所身份、订阅唯一键和迁移共同处理；按确认刷新策略获取版本。
- 区分input hash、财务effective hash、来源抓取时间和报告观察版本；不能因每次HTTP/SHA变化就触发研究，也不能误过滤已确认应触发的修订。
- 保持partial、迟到旧期、完整基准、风险解除、重复检查和发布事务的原有正确性；新版指标/规则需要显式版本隔离。
- 验收：同值重复、真实字段变化、来源顺序变化、修订、partial、旧期迟到、重启、强刷失败、旧订阅和旧报告读取，最后实测网页与清理所属测试资源。

## 7. 全程验证与记录要求

- 每阶段记录：修改原因/文件、输入输出、运行命令、成功/失败/skip、证据路径、未完成项和下阶段阻塞；更新`task_plan.md`、`progress.md`、`findings.md`、`docs/STATUS.md`、`docs/VALIDATION.md`。
- 建议建立`docs/evidence/history-integration-<日期>.json`，记录代码/镜像/原始证据hash。旧S2～S7及本轮D1证据只读保存，不改成新源码验证。
- Python：`python -m unittest discover -s tests/python -p 'test_*.py'`（设置PYTHONPATH）；Go：`./scripts/go.ps1 build ./...`、`test ./...`、`vet ./...`。运行与变更相称的数据库、Docker和浏览器检查，不把主机通过当容器通过。
- 当前环境可能仍有PG saver依赖skip；清楚区分主机/mock/真实PG/真实Docker/真实来源/真实模型，不复用历史数字冒充新结果。
- 冻结数据的来源重放和hash不是财务口径的充分证明；另需字段定义、期间依赖和正式财报抽查。
- SEC识别只从本机专用`.env.sec.local`或进程变量读取，不展示邮箱；模型配置不输出、不写示例；不得发送消息给外部人员。
- 不停止用户服务，不删除数据库/报告卷，不修改系统代理；测试只清理自己创建且确认归属的资源。服务和Docker环境可能变化，执行前重新核实。

## 8. 完成定义

按用户确认的A/B/C范围验收，而非默认全部实现。至少需要：入口实际可用、版本与来源可追溯、错误明确、没有金融口径伪装、旧功能回归、证据与进度文档对应当前代码。未选范围明确列为后续；不能因数据接口成功就宣称完整跨市场金融Agent完成。

新对话可复制的完整启动提示词见[history-integration-prompt.md](history-integration-prompt.md)。
