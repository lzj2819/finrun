# S2 财报来源、公告选择与归一化实现记录

根层集成更新：三公司真实Docker数据服务→Go工件→固定工具已全部通过，完整记录见[S2验收](s2-validation.md)与[阶段证据](../evidence/s2-20261015.json)。下述模块局部执行与冻结记录保留为过程。

记录日期：2026-10-15。此记录覆盖可信 Python 来源适配器；operation 服务与 Go 不可变工件在各自模块记录中验收。联网任务的最终结果以根层验收记录为准，下面的单元测试没有调用真实来源或模型。

## 已实现的行为

`FinanceProvider.run(kind, {code, snapshot_id?})` 原生异步执行 `company`、`discover`、`bundle`、`check_version` 四种固定操作。`bundle` 和 `check_version` 始终重新确认最新公告，不能指定任意来源 URL、旧报告期或代码执行内容。数据服务不落盘、不调用 DeepSeek、不读取模型 Key。注入的 `httpx.AsyncClient` 由调用方关闭；适配器自己创建的客户端随操作结束关闭。每个 operation 应有自己的 Provider；同一实例只允许顺序复用。

公司校验同时要求巨潮成功取得的证券目录及 `category=A股`、东财 `CompanySurvey/PageAjax` 返回的代码/证券类型/交易市场/行业、报表页面的 `companyType=4` 与两项唯一且相互一致的 `secuCode123`、`sCode123` 身份标记。前缀只用于查询路由和支持范围限制，不能单独证明身份。银行、证券、保险、多元金融等被拒绝；完整 `EM2016` 行业路径原样保存，叶级分类使用版本化明确允许表，未知行业停止并等待扩展映射。目录请求失败与成功目录中未发现股票是不同错误。

公告按一季报、半年报、三季报、年报、补充更正五个来源类别分别查询，时间窗为上年 1 月 1 日至当次查询日。只有全部必要分页完成、总数一致、证券身份匹配后才确认“来源已确认的最新报告”。先比较报告期，再比较该期全文的披露时间；英文、摘要、快报、预告、相关董事会意见不作为全文。支持“报告全文”后缀。识别了新报告期但全文格式未知时停止，不能回退到更旧报告并声称最新。

同一最新报告期发现更正/更新后/修订时，保留相关公告 ID，`bundle/check_version` 返回 `REVISION_DATA_UNCONFIRMED`。无法绑定期间的财务报表更正、会计差错、追溯调整通知，若披露日期在最新报告期末当日及以后也保守停止；若早于最新报告期末，则不可能修订尚未结束的该期报告，仅保存 `historical_unbound_revision_ids` 历史元数据。一般章程修订不触发该条件。明确属于旧报告期的修订不取代较新报告。`UPDATE_DATE` 晚于公告不被当作已同步更正的证明。

三表只请求已选最新期和上年同末日，不下载全量财务历史。输入快照沿用 S1 `snapshot` 0.1 结构，不改变现有固定工具协议；外层来源封套版本为 0.2.0。六字段映射如下：

| 快照字段 | 来源表 / 字段 | 含义 |
| --- | --- | --- |
| revenue | income_statement / OPERATE_INCOME | 合并营业收入，非营业总收入 |
| parent_net_profit | income_statement / PARENT_NETPROFIT | 归母净利润 |
| net_profit | income_statement / NETPROFIT | 合并净利润 |
| operating_cash_flow | cash_flow / NETCASH_OPERATE | 经营活动现金流量净额 |
| total_assets | balance_sheet / TOTAL_ASSETS | 该报告期末总资产 |
| total_liabilities | balance_sheet / TOTAL_LIABILITIES | 该报告期末总负债 |

每行校验代码、`SECUCODE`、报告期、报告类型和 `CURRENCY=CNY`；同一证券/期间重复行、未经请求的期间、币种/单位/合并范围冲突会停止。来源协议与版本化字段字典定义人民币元、合并报表和本年累计口径；资产负债证据单独标记 `point_in_time`。本期营业收入或归母净利润缺失返回 `LATEST_DATA_PENDING`，不借用比较期。其他字段或比较期缺失形成 `partial` 并逐字段记录缺失原因。

金额从原始 JSON 以 `parse_float=Decimal` 解析，拒绝非有限数、重复键和经过 float 转换的金额。规范值移除十进制末尾零并将正负零统一为 `0`，非零精度不会舍入；原响应保留源数字的字面量。这样 `1`、`1.0`、`1.00` 不制造有效数值版本变化。`input_hash` 覆盖完整快照；`effective_hash` 仅覆盖来源模式、公司和两期财务内容，排除快照 ID、抓取时间和证据引用。

## 复用与独立验证

请求端点和固定参数来自已保存的 AKShare MIT 提交 `fe10d1decb705e5f43cc8ca3339ca39e580fb8f4`：[证券信息](https://github.com/akfamily/akshare/blob/fe10d1decb705e5f43cc8ca3339ca39e580fb8f4/akshare/stock/stock_info_em.py)、[巨潮公告](https://github.com/akfamily/akshare/blob/fe10d1decb705e5f43cc8ca3339ca39e580fb8f4/akshare/stock_feature/stock_disclosure_cninfo.py)、[按报告期三表](https://github.com/akfamily/akshare/blob/fe10d1decb705e5f43cc8ca3339ca39e580fb8f4/akshare/stock_feature/stock_three_report_em.py)。本实现不安装整库，独立实现有界异步请求、身份验证、完整分页、公告选择、字段字典、证据和错误处理。公开 HTTPS 传输变体已在前置探针验证，当前生产调用仍需真实集成验收。

原文审计见 [六份官方 PDF、48 项金额核对证据](../evidence/s2-source-audit-20261015.json)：600519、000858、300750 各 2026/2025 半年度报告。300750 原文金额单位为千元，但结构化 API 已为元，不能再乘 1000；其余两家公司原文为元。2026 原文资产负债比较列通常是 2025 年末，审计另用 2025 半年度原文核对 2025-06-30 期末。同期利润/现金使用本次查询时来源提供的重述版本，不承诺历史无前视数据。

## 请求与取消边界

| 项目 | 实现上限或行为 |
| --- | --- |
| 单请求时限 | 15 秒，`asyncio.timeout` 覆盖整个响应体读取；非仅 HTTP 分阶段 timeout |
| 单份原响应 | 解压后最多 1 MiB |
| 原响应累计 | 8 MiB，外层 base64 开销仍受服务整体结果 16 MiB 限制 |
| 请求总预算 | 每 operation 最多 32 次，含失败重试 |
| 公告分页 | 五类别累计最多 8 页；不能完整取得时停止最新性确认 |
| 重试 | 只对传输异常有限重试一次；401/403/429/非成功 HTTP 不重试、不切换绕过 |
| 并发 | 来源流程串行；外层服务限制 operation 数量和整体 deadline |
| 取消 | 不捕获 `CancelledError`；关闭正在读取的 HTTP 流后才向外传播 |
| 诊断 | `DataError.details` 与 `safe_diagnostics()` 保留已完成的公开原响应、请求次数及已选公告；不含密钥/调用栈 |

每份原响应保存固定请求元数据、开始/结束时间、HTTP 状态、内容类型、base64、原字节长度和 SHA256。证据 ID 与 snapshot `source_ref` 对应；证据引用原响应 SHA256，并记录表、原字段、报告期、来源更新时间、口径和规范值。服务返回后由 Go 验证、持久化和冻结；此模块不决定业务 run 状态。关闭本地客户端不代表第三方撤回已经收到的请求。

## 实际测试与当前局限

本模块拥有的测试已通过 34 项：公告选择 12、归一化 7、异步来源 15。来源测试使用本地 `httpx.MockTransport`，覆盖正常三表、五类别查询、分页不完整、身份/行业拒绝、限流不重试、单响应超限、最新期缺失、修订停止、传输重试上限、整请求慢流超时、取消时实际关闭异步流及保留已完成响应，并包含四种已实际取得的主板/创业板/科创板资料的小型事实提取。纯函数测试包含旧期晚修订、未知全文格式阻止回退、无法绑定期间的会计更正及时间边界、尾零同值规范化和不损失非零 Decimal 精度。受限 Windows 沙箱中 Python 3.14 事件循环初始化会挂起；异步测试在主机权限下执行，纯 MockTransport，无网络和 Key；挂起的该测试进程已清理。

```powershell
python -m unittest discover -s tests/python -p test_data_selection.py -v
python -m unittest discover -s tests/python -p test_data_normalization.py -v
python -m unittest discover -s tests/python -p test_data_sources.py -v
```

待根层真实验证：调整公司资料来源后的 Docker 完整闭环、实际服务取消/ACK 与 Go 原响应校验/不可变落盘。这里只报告本模块实际取得的结果，不把单元测试当作网络来源成功率。字段字典已用三个非金融公司的 H1 样本验证，不代表逐家审计了全部 A 股或所有 Q1/Q3/FY 原文；新行业、来源格式/口径变更会保守停止。原文审计是实现阶段验证，本模块没有自动 PDF 阅读或页码定位功能。正式 Agent 报告、模型选择、任务恢复与监测发布仍属后续阶段。

## 真实集成暴露的身份字段问题与修复

初稿错误地假定 push2 `f13` 会返回市场字段；主机真实响应证明请求该字段后仍没有该项，mock 未覆盖来源实际行为。随后 Docker 中同一 push2 主机出现传输失败，不能反复重试或降级为只靠代码前缀。修复保留这些失败记录，将公司资料主来源固定改为官方 `CompanySurvey/PageAjax`，每次仍为目录、公司资料、FinanceIndex 三个请求，不经过已确认不稳定的 push2。

使用 web-access/agent-reach 既定公开读取路径，进行了七次有界 GET：官方公司概况页、其明确引用的加载器、加载器定位的页面模块、四家公司基本资料。官方页面模块第 48–52 行指定 `GET ../CompanySurvey/PageAjax`，参数 `code` 来自 `#sCode123`。全部 HTTP200；每次 15 秒/1MiB、零自动重试、零跳转，没有访问登录态、Cookie 或 Key。原响应和 SHA256 链见 [公司身份来源证据](../evidence/s2-company-identity-20261015.json)。

| 实际公司 | SECURITY_TYPE | TRADE_MARKET | EM2016 完整路径 |
| --- | --- | --- | --- |
| 600519 | 上交所主板A股 | 上海证券交易所 | 食品饮料-饮料-白酒 |
| 000858 | 深交所主板A股 | 深圳证券交易所 | 食品饮料-饮料-白酒 |
| 300750 | 深交所创业板A股 | 深圳证券交易所 | 电气设备-电源设备-储能设备 |
| 688981 | 上交所科创板A股 | 上海证券交易所 | 电子设备-半导体-集成电路 |

三家公司既有真实 FinanceIndex 响应也已经局部复核，两项隐藏标记分别为 `600519.SH/SH600519`、`000858.SZ/SZ000858`、`300750.SZ/SZ300750`。688981 仅新增公司类型/市场/行业来源验证，没有因此声称完成它的财务三表或完整研究验收。公司身份映射版本升为 `cninfo-companysurvey-finance-index.3`；行业叶级映射为 `eastmoney-em2016-leaf-nonfinancial.1`，储能设备、集成电路两项依据本次实际资料加入允许表。

## 真实旧更正导致的过度阻断与日期边界

初稿把时间窗内全部无法绑定期间的财务更正都当作当前最新期修订，000858 真实公告暴露了这一过度阻断：`1225273122`《关于前期会计差错更正的公告》披露于 2026-04-30，而最新 2026 半年度期末为 2026-06-30，全文 `1225531252` 披露于 2026-08-29。4 月公告不可能修订尚未结束且尚未发布的 6 月财报，因此应保留为历史来源信息，不能永久阻止其后所有新报告。

修复使用通用日期关系，不含证券代码例外。严格早于期末的未知期更正归历史，期末当日或以后仍保守待确认；明确属于最新期的更正仍停止。最新结构化数据和比较期继续采用本次查询提供的版本，不能因此宣称已证明它与历史更正逐项对应。新增测试复现真实公告 ID/日期关系及期末当日边界，并回归验证较晚未知期修订仍阻断。完整真实闭环的最终结果以根层后续重建镜像后的记录为准。
