# 独立多市场历史财务数据层

> 现行跨财年核实、SEC 公司资料压缩与行业版本见[取数与财务期间核验](market-source-reliability.md)。下文为最初独立数据层的记录。

日期：2026-10-20。用户确认本轮只交付数据获取、标准化、缓存与验证；新数据尚未接入Go研究流程、Agent、网页报告和监测。既有六字段研究入口仍只接受原范围的沪深非金融公司。

## 已确认的范围

- 沪深非金融及银行/保险/证券等金融股；港股；美股。按沪深金融、港股、美股顺序实施。
- 每市场展示最近12个实际可取得的财务报告期，允许超过3年；最多获取20期作后续指标依赖，不编造缺报、不补齐季度。
- 17个标准字段；无法确认等价映射、来源未返回或金额为空时留空并保留原因。金融专属指标不在本轮。
- 保留来源原币，不换汇，不把现金等价物自动等同于货币资金，不把母公司利润等同于含少数股东损益的合并利润。
- 默认缓存24小时，支持强制刷新；刷新失败明确失败，旧版本仅可显式读取；保留原始响应与观察到的版本。
- 优先直接复用SDK：AKShare 1.19.1负责沪深三表和港股报告期发现；EdgarTools 5.62.0负责SEC证券映射、公司识别及财务事实。港股原币三表是必要的薄适配。
- 用户另行确认大型美股优化：不收集完整提交历史，以官方证券映射及总资产财务事实的结束日期确定期间。新入口原始响应合计上限12MiB；Base64封装后结果上限24MiB。旧操作仍为原16MiB结果上限。

## 具体复用与组件边界

```mermaid
flowchart TD
    CLI[独立命令行] --> SERVICE[HistoryService：24小时缓存/强制刷新/版本]
    API[既有数据服务：新增history_bundle] --> SERVICE
    SERVICE --> PROVIDER[HistoryProvider：身份/来源编排]
    PROVIDER --> SDK[独立SDK子进程：固定入口/有界输出/取消等待退出]
    SDK --> AK[AKShare：沪深三表与港股报告期]
    SDK --> EDGAR[EdgarTools：SEC映射与财务事实]
    PROVIDER --> HK[港股原币三表薄适配]
    PROVIDER --> CN[巨潮公告与最新期核对]
    AK --> RAW[原始JSON/HTML响应与SHA256]
    EDGAR --> RAW
    HK --> RAW
    CN --> RAW
    RAW --> NORMALIZE[Decimal十七字段/原币/期间性质/来源绑定]
    NORMALIZE --> CACHE[不可变本机版本文件]
    CACHE --> OUTPUT[JSON封套/CSV/摘要]
```

SDK函数未修改。在所属子进程中包装HTTP调用以保留原始响应、设置超时、禁止重定向和限制请求。沪深报告日期在交给SDK分批规划前裁剪到目标20期；金额不取自浮点DataFrame，而从同一请求的原始JSON以Decimal提取。SDK只在隔离子进程中使用包装，不修改主服务的requests/httpx全局状态。

源代码：[标准模型](../../python/finrun_data/history_model.py)、[来源编排与标准化](../../python/finrun_data/history_provider.py)、[SDK进程入口](../../python/finrun_data/sdk_worker.py)、[进程退出管理](../../python/finrun_data/sdk_acquire.py)、[缓存](../../python/finrun_data/history_cache.py)、[命令行](../../python/finrun_data/history_cli.py)。合同：[history-envelope.schema.json](../../contracts/schemas/history-envelope.schema.json)。

## 股票输入与支持边界

| market | 代码示例 | 当前处理方式 |
| --- | --- | --- |
| CN | `600036`、`600036.SH`、`SH600036` | 巨潮目录、公司概况和独立报表身份交叉验证；支持已确认的沪深模板1证券/2保险/3银行/4一般企业 |
| HK | `700`、`00700`、`00700.HK` | 归一为5位代码；AKShare查报告期，原币接口再次核对SECUCODE、报告期和币种 |
| US | `AAPL`、`JPM` | 用SEC官方证券/CIK/交易所映射，EdgarTools读取同一CIK财务事实；不凭代码猜CIK |

这些是通用按代码取数，**不是七只或八只股票的白名单**。真实验证过的样本不等于全市场每只股票均成功。北交所、基金/ETF、债券、无相应结构化财务数据的证券不在本轮保证范围；未知行业/身份/模板/币种停止而不猜测。美股标准字段当前映射us-gaap；其他taxonomy及不等价字段保留原始数据并留空，不能称为完整IFRS标准化。

## 十七字段与口径

| 字段 | 沪深原字段 | 性质 |
| --- | --- | --- |
| revenue 营业收入 | OPERATE_INCOME | 累计流量；金融企业保留其来源定义，不能直接和一般企业比较 |
| parent_net_profit 归母净利润 | PARENT_NETPROFIT | 累计流量 |
| net_profit 合并净利润 | NETPROFIT | 累计流量，含少数股东损益 |
| operating_cash_flow 经营净现金流 | NETCASH_OPERATE | 累计流量 |
| total_assets 总资产 | TOTAL_ASSETS | 期末余额 |
| total_liabilities 总负债 | TOTAL_LIABILITIES | 期末余额 |
| operating_cost 营业成本 | OPERATE_COST | 累计流量；不把银行营业支出合计硬映射到此字段 |
| monetary_funds 货币资金 | MONETARYFUNDS | 期末余额；不将其他市场现金等价物强行替代 |
| short_term_borrowings 短期借款 | SHORT_LOAN | 期末余额 |
| long_term_borrowings 长期借款 | LONG_LOAN | 期末余额；不把全部长期债务等同借款 |
| noncurrent_liabilities_due_one_year 一年内到期非流动负债 | NONCURRENT_LIAB_1YEAR | 期末余额 |
| current_assets 流动资产 | TOTAL_CURRENT_ASSETS | 期末余额 |
| current_liabilities 流动负债 | TOTAL_CURRENT_LIAB | 期末余额 |
| accounts_receivable 应收账款 | ACCOUNTS_RECE | 期末余额 |
| inventory 存货 | INVENTORY | 期末余额 |
| capital_expenditure 购建长期资产支付现金 | CONSTRUCT_LONG_ASSET | 累计支出金额；并非严格企业自由现金流定义 |
| total_equity 总权益 | TOTAL_EQUITY | 期末余额，含少数股东权益 |

跨市场映射采用精确来源标签/标准XBRL tag，不模糊匹配、不用模型填数。`source_field_absent`在跨市场还可能表示当前等价映射未命中，**不能单独据此断言公司没有披露该项目**。17字段是输出合同，并不承诺所有公司17项都有数值。所有当前在线样本为partial，来源取数和重放通过并不把partial改成complete。

每金额保留`value_decimal`、缺失原因、原始响应SHA256、原字段/标签、币种、单位、起止日期和`instant/duration`性质。新模型不再把资产负债余额称为年初累计。`amount_unit=native_currency_unit`表示相应ISO币种的基本金额单位。

港股常用`*_PC`报表样本存在金额折算问题；因此金额使用`RPT_HKF10_FN_BALANCE`、`RPT_HKF10_FN_INCOME`及`RPT_CUSTOM_HKSK_APPFN_CASHFLOW`，以`CURRENCY_CODE/CURRENCY_ABBR`核对原币，不把摘要币种直接贴到PC金额上。

美股`period_selection=sec_assets_fact_ends`：从总资产标准事实选择最近的不同报表结束日；`report_type`注明`XBRL context`，是事实来源的表单上下文，不宣称已经另行验证该期首次披露的表单。保留实际财年日期，不能把美国财政季度直接当中国自然季度。若缺少可确认总资产事实则报`HISTORY_PERIOD_UNCONFIRMED`。

## 使用

在仓库根目录PowerShell执行。当前已准备独立SDK评估环境；不会替换原有Python依赖。

```powershell
$env:PYTHONPATH = 'python'
python -m finrun_data.history_cli --market CN --code 600036
python -m finrun_data.history_cli --market HK --code 00700
python -m finrun_data.history_cli --market US --code AAPL
```

如果换机器，建立SDK环境并指定解释器：

```powershell
python -m venv .venv-data
.venv-data/Scripts/python.exe -m pip install -r deploy/requirements-history-sdk.txt
$env:FINRUN_SDK_PYTHON = (Resolve-Path '.venv-data/Scripts/python.exe').Path
```

顶层SDK版本已固定；本机完整依赖快照另见[Windows Python3.14依赖记录](../../deploy/requirements-history-sdk-windows-py314.txt)，不将其当Linux依赖锁。现有S7数据镜像未增加这些SDK；在容器中调用新入口需另行准备SDK环境、可写缓存卷和SEC识别配置，不能把主机验证当成Docker部署完成。

美股专用识别配置使用仓库根目录`.env.sec.local`或进程变量`SEC_USER_AGENT`，格式为`项目名 联系邮箱`。配置不打印、不写入封套，不读取模型`.env`。用户本机已配置。模板见[.env.sec.local.example](../../.env.sec.local.example)。

```powershell
# 强制刷新：失败不会返回旧数据当作成功
python -m finrun_data.history_cli --market CN --code 600036 --refresh

# 列出本机当前映射版本下已保存的数据版本
python -m finrun_data.history_cli --market CN --code 600036 --list-versions

# 显式查看某个旧版本（将占位符替换为上一步返回的SHA256）
python -m finrun_data.history_cli --market CN --code 600036 --cached-version <input_hash>
```

输出在`artifacts/history/<市场-代码>/<唯一目录>/`：`envelope.json`含标准数据及原始响应，`fields.csv`包含12期展示数据及缺失原因，`summary.json`含版本/质量/缓存情况。缓存默认位于`.cache/history-data`，可用`FINRUN_HISTORY_CACHE_DIR`指定可写目录。旧版本不自动删除；自动清理策略未获用户确认，因此未实现。

缓存保留原始`observed_at`。`request_count`是该版本首次获取时的来源请求数；判断本次是否联网应看`cache.requests_this_call`，命中时为0。旧数据版本仅代表系统观察到的历史来源状态，不还原过去某日可见数据。

## 数据服务入口

使用现有数据服务的鉴权、实例身份、操作终态、取消和ACK协议，新增`kind=history_bundle`，不修改旧`bundle/check_version`返回格式。

```json
{
  "operation_id": "history-example-001",
  "kind": "history_bundle",
  "payload": {"market": "HK", "code": "00700", "refresh": false},
  "timeout_seconds": 120
}
```

创建`POST /v1/operations`，查询`GET /v1/operations/{id}`，取消`DELETE`同一路径，收妥后`POST /v1/operations/{id}/ack`携带`receipt_sha256`。请求必须带`X-FinRun-Token`及`X-FinRun-Instance`；不在公开Go研究API上开放跨市场任务。新入口结果类型为`history-envelope.1.0`，不是原计算工具的snapshot。

如需单独启动本机接口，可在配置`FINRUN_DATA_TOKEN`后执行：

```powershell
$env:PYTHONPATH = 'python'
python -m uvicorn finrun_data.app:create_app --factory --host 127.0.0.1 --port 18091 --no-access-log
```

不要把真实服务令牌写入文档或聊天。

## 验证与限制

- 直接SDK示例：银行/保险/证券、腾讯/汇丰、苹果/摩根大通7例成功，原始响应及SDK表格均保存；不能据此证明全市场覆盖。
- 独立数据入口：4只沪深（含3类金融及1非金融）、2只港股、2只美股，均取得20期、展示12期并通过离线重放；各字段可用数量另见[证据索引](../evidence/d1-history-20261020.json)。
- 缓存/API：真实本机TCP服务三例，鉴权拒绝/创建/命中缓存/0次新来源请求/退出确认/ACK通过；只清理所属测试服务，未修改用户原有服务。
- PDF：招商银行2026半年报，物理页84/85/88/92，单位人民币百万元，目视核对8个金额并Decimal比较通过；资本支出按支付额比较，PDF括号表现金流出。其余新增字段与市场没有全部逐份PDF核对，不夸大为完整财务审计。
- 不含新指标计算、交易建议、财报全文解析、新网页或监测接入；缓存过期/跨任务生命周期不等于Runtime暂停恢复。后续按用户决定推进指标和产品接入。

上游：[AKShare](https://github.com/akfamily/akshare)、[EdgarTools](https://github.com/dgunning/edgartools)、[SEC API文档](https://www.sec.gov/search-filings/edgar-application-programming-interfaces)。代码许可及归属见[第三方声明](../../THIRD_PARTY_NOTICES.md)。


## 2026-10-21 实施状态补充

“可以实施”的批准记录为 docs/evidence/history-integration-approved-20261020T125331Z-b8317a.json；本文早期待批准/仅独立数据层状态作为历史记录保留。后续主要接入和mock验证已实施，当前结果、镜像与逐阶段证据见 [实施记录](history-integration-implementation.md)。港股收入新映射及外部模型指定payload/目的地两项仍待用户决定；旧金额映射未改，live未发送，不能宣布全轮验收完成。
