# S6 监测公开 API 与网页

日期：2026-10-15。范围：`internal/taskapi/monitors.go`、路由注册、现有网页三份资源及独立受控验证。监测数据源、定时调度、数据库去重、版本水位和发布比较由可信 Runtime/账本实现；本模块不执行网络抓取、模型、调度或发布。

## 公开合同

保持现有任务与 S5 控制 Store 不变，通过可选 `taskapi.MonitorStore` 接入。没有该能力的 task-only 部署返回 404。所有路径继续使用现有会话、精确 Host、写请求 Origin/CSRF 检查；服务端从 session 派生 owner，不能从请求自填身份。

| 方法与路径 | 严格输入 | 返回与行为 |
| --- | --- | --- |
| POST `/v1/monitors` | `{code,source_mode,request_key}` | 新建201；已有/幂等重放200；`{monitor,replayed}`及Location。公司范围由Runtime验证，不在API伪造已通过来源核验 |
| GET `/v1/monitors` | 可选 `include_removed=true/false` | `{monitors,capacity_used,capacity_limit:10}`；列表最多100条，默认不含移除记录 |
| GET `/v1/monitors/{id}` | 无query | `{monitor,versions}`；最近版本最多20条，软移除后历史仍可读取 |
| GET `/v1/monitors/{id}/events` | `after>=0`、`limit=1..100` | `{events}`；读空列表前也核对归属；事件seq游标单调 |
| POST `/v1/monitors/{id}/check` | `{}` | 202 `{monitor,check}`；只登记后台检查，不将接收请求说成无更新 |
| PATCH `/v1/monitors/{id}` | `{enabled:bool}` | 200 `{monitor}`；暂停/恢复后续检查，不取消已有研究任务 |
| DELETE `/v1/monitors/{id}` | `{}` | 200 `{monitor}`；软移除，保留事件与报告 |

股票输入沿用研究入口的六位代码与SH/SZ前后缀归一化，矛盾交易所提示拒绝。样例仅允许无交易所前缀的`000000 + sample`，有独立可见入口。未知字段、错大小写、重复键、null/错误类型、额外JSON、超长body或未约定query均拒绝。公开接口不接受owner、URL、基准ID、版本序号、private fixture cursor或模型配置。

`MonitorStore.CreateMonitor`的bool与现有Submit约定一致：true表示重放/已有；下层账本若使用created语义，由Runtime适配反转。容量包含暂停订阅，不含已移除订阅；精确10上限和60秒公司级手动冷却由数据库/Runtime强制，页面禁用仅用于反馈。

错误固定为409 `monitor_limit_reached/monitor_paused/monitor_removed/monitor_conflict`，503 `monitor_unavailable`，以及429 `monitor_cooldown`。冷却回复附`Retry-After`、`retry_after_seconds`，可附`next_manual_check_at`；API不回显底层异常、DSN或凭据。无权对象与不存在对象统一404。

## 水位与页面

使用既有`app.js/index.html/style.css`，增加“财报研究 / 财报监测”页签，没有新增框架、静态路由或服务。原S5研究DOM id、提交、任务控制、报告与下载流程保留。报告的“开启财报监测”只发送该报告的code/source_mode与新request key，基准选择由服务端完成。

监测详情同时展示`latest_discovered_version`和`latest_successful_version`；后者专指complete比较基准。partial成功报告仍可在版本列表查看，不推进完整基准。较旧的已发布版本依据报告期/期内版本序号显示为历史，不改变当前完整基准；未取得有效数值时不显示虚构的“数据版本0”。生成时比较基准与事件发布时实际比较基准分别展示，口径无法比较明确不能视为信号解除。

页面区分最近检查、最近成功检查和最近失败；数据源失败不显示无更新。待数据、修订待确认、队列等待、关联研究、partial与迟到历史均使用中文状态。关联研究按钮切回原研究视图，继续使用既有S5任务控制；移除后的历史可通过“显示已移除记录”访问。来源/公司/事件字符串只以textContent渲染，不作为HTML、脚本或Markdown执行。

当前检查尚未结束、旧执行退出或回执尚未确认时，`current_check_error_code`保留对应诊断，页面显示“检查仍待核对”，也接受`checking_recovery`状态。此时不称无更新或已失败结束，不能通过再次点击启动重复检查；数据源最终失败与未完成的恢复核查分开展示。

每天北京时间09:00及服务启动后检查当前版本由后台实现；浏览器每3秒只读取列表/详情/增量事件，关闭页面不触发或取消后台工作。事件客户端保留最近200条并按seq去重；不会因重复轮询生成新检查。停止主机/服务期间不保证持续监测。

监测使用独立generation、AbortController、计时器和每对象pending命令锁。接受列表/详情/创建/命令响应前核对身份代际、导航代际及当前订阅；切换页签或退出停止请求和计时器，旧owner的401不能清除新身份，迟到创建结果不能把用户切离当前订阅。中止浏览器请求不被解释成后台检查或研究已经取消。

## 已执行验证

本模块没有启动真实服务、浏览器、来源请求或模型。

- `artifacts/validation/s6-taskapi-20261015T110215Z/manifest.json`：含未完成检查诊断字段的当前API，5个新增Go顶层测试及vet通过。覆盖代码/来源归一化、精确输入、owner/Origin/CSRF、软移除历史、分页及20/100上限、空事件归属、429冷却字段、容量错误/异常脱敏和可选Store；这是HTTP仓储替身验证，不是实际数据库或Docker验证。此前`105539Z`记录保留为增加诊断字段前的版本。
- `node scripts/check_stage6_web.cjs`：28项监测受控DOM/API断言通过，记录`artifacts/validation/s6-web-dom-20261015.json`。包含两水位、partial/迟到/缺基准、版本待确认、不可比较、增量事件去重、失败不能冒充无更新、未完成退出/回执核查不误报终态、冷却、容量、启停/软移除、关联研究、创建与命令迟到隔离、旧身份401、CSRF及退出清理。
- 同一脚本在隔离VM中运行旧S5控制探针，重定向写入`artifacts/validation/s6-web-s5-compat-20261015.json`，19项S5控制全部通过。首次直接执行旧探针曾写入原S5输出路径；已恢复为原始字节并重新确认原SHA-256，随后独立核对最终S5索引全部45份raw均未改变。后续兼容验证只写S6新路径。

真实PG/Runtime接线、在线与显式样例版本序列、实际浏览器、每日/启动调度、容量/冷却并发及最终退出清理，由S6独立集成验收给出；不能由这些替身测试提前标pass。前端/API生产源码已经冻结供Runtime镜像构建，最终镜像与全量回归必须继续绑定这些文件的hash。

## 最终交付与历史证据保全

新增`scripts/check_stage6_delivery.py`，截至本文只做AST语法检查，尚未执行。它要求最终S6精简证据为pass，当前source、delivery与raw三个hash map均非空并逐项匹配；核对失败历史manifest、所有Python（含fixtures）AST、全局/S6文档与唯一ADR0008的本地链接和围栏。模型Key仅在程序内存中扫描共享文件，不打印值、片段或Key的hash。

S5精简索引固定SHA-256为`fdd9ad295f12615722fe7ca2c2d99adf021acbe7fe75d2cb2bc67361f2f4add7`，其原始45份raw逐项保全。继续验证S4原始索引`8ec3f033eeb606dafdf2477b89abb2076abdfa5d28106f7cff04d604cd1b1435`、所有旧raw及DOM原件`190411c13ee99dd00c9d80d748b78cb26465031ccebe5178f8a75dab56be0358`。历史阶段source不与S6新代码比较，也不通过重跑旧交付脚本覆盖历史记录。

## 根层实际联调补充

正式镜像最终实际浏览器24项通过，详情和截图见[S6验收](s6-validation.md)。在线partial不显示完整水位，公开字段取完整baseline_version_id；内部最近成功水位允许partial，不能直接拿来显示完整基准。浏览器复用owner已有完整报告创建seed，前后run/模型预留均不变；API/DOM模块计数与实际浏览器分别保留。
