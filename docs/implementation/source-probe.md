# S2 前置：公开财报来源可用性探针

记录日期：2026-10-14｜阶段：S2前置探针，不代表S2完成  
入口：[probe_sources.py](../../scripts/probe_sources.py)｜需求：[PRD](../PRD.md)｜方案：[实施计划](../IMPLEMENTATION_PLAN.md)

## 本次做了什么

加载web-access与agent-reach技能：公开原响应使用curl，固定GitHub源码使用gh。CDP前置检查显示Chrome未连接；本次不需要登录或浏览器，没有读取Cookie或模型Key。

先按已核查的AKShare MIT提交`fe10d1decb705e5f43cc8ca3339ca39e580fb8f4`读取请求参数，再实现独立探针，不安装AKShare，不调用模型，不下载全量历史三表。只允许600519、000858、300750三个代码，固定公开端点；无任意URL输入。

每次请求总时限15秒、最多1MiB响应、自动重试0次；默认最多24次请求、全程240秒。公告只查2025-01-01～2026-10-14的**半年报类别、第一页**。三表只取来源报告日期列表中本次观察到的2026-06-30和2025-06-30，未将其声明为经过所有公告类别核查的最新报告。巨潮源码使用HTTP，本探针改用同域HTTPS；这项传输差异已经实际验证，不默认为等价。

## 已执行的检查与证据

| ID | 实际执行与预期 | 结果 | 证据 |
| --- | --- | --- | --- |
| SOURCE-CLI-01 | 标准库脚本加载、受限参数与帮助入口 | pass，Python3.14；尚未证明目标Python3.11镜像兼容 | 脚本入口及下方运行命令 |
| SOURCE-SANDBOX-01 | 沙箱权限下最多一次公开请求 | blocked，curl DNS解析失败；9条记录包含依赖未验证/预算限制，不代表9次发送 | [sandbox manifest](../../artifacts/validation/source-probe-20261014T121356Z-sandbox-fa6e3d/manifest.json) |
| SOURCE-CONNECTIVITY-01 | 主机权限下验证公开接口响应、公司字段和请求期间行 | pass，22次真实请求；22条检查通过，无重试、无后备请求 | [host manifest](../../artifacts/validation/source-probe-20261014T121431Z-host-e17eef/manifest.json) |
| SOURCE-HASH-01 | 独立重新计算22份原响应SHA256并比较 | pass，0份不一致 | [hash audit](../../artifacts/validation/source-probe-20261014T121431Z-host-e17eef/hash-audit.json) |
| SOURCE-PDF-600519-01 | 另有限读取1份官方PDF，渲染人工核对合并利润表，再以Decimal对原JSON金额 | pass，4字段×2期间共8个金额一致；只覆盖这一公司/报表 | [field audit](../../artifacts/validation/source-probe-600519-field-audit.json) |

主机执行时间为2026-10-14 20:14:31～20:14:39（北京时间），约8秒，仅代表此次有限探针，不是成功率或性能基准。每条manifest保存UTC时间、provider、HTTP状态、实际耗时、响应字节数/hash、端点参数和观测字段；SHA审计另记脚本hash。

| 公司 | 实际信息字段 | 巨潮半年报候选 | 来源companyType | 三表接收结果 |
| --- | --- | --- | --- | --- |
| 600519 | 贵州茅台；白酒Ⅱ | 4条，包含2026/2025全文及摘要 | 4 | 各接收2026-06-30、2025-06-30两行 |
| 000858 | 五 粮 液；白酒Ⅱ，空格按原响应保留 | 8条，包含英文版、摘要和旧报告期更新稿 | 4 | 各接收2026-06-30、2025-06-30两行 |
| 300750 | 宁德时代；电池 | 4条，包含2026/2025全文及摘要 | 4 | 各接收2026-06-30、2025-06-30两行 |

22次构成为：1次巨潮证券目录、3次公司信息、3次公告查询、3次公司类型页面、3次可用报告期列表、9次三表请求。公司名称/行业字段接收成功不等于支持证券宇宙与金融行业排除映射已完成。目录、公告与三表原响应位于host manifest同目录，读取前可按记录hash复核。

## 已发现的问题与下一步验证

1. **营收字段有区别，需要明确指标定义。**600519利润表同时返回`OPERATE_INCOME`与`TOTAL_OPERATE_INCOME`，本次响应中两者数值不同。补充原文核对已证明该样本分别对应营业收入和营业总收入；S2仍需核对其余公司，并明确产品采用的指标名称与版本化字段字典，不能对某公司缺失字段随意替换另一口径。`NETPROFIT`和`PARENT_NETPROFIT`是两种利润归属，不能互换。
2. **发布时间晚不等于报告期新。**000858候选包含“2025年半年度报告（更新后）”，其披露时间在2026年，另有2026半年报英文版。后续选择器须先识别报告期，再排除摘要/翻译重复并处理同报告期修订；此次没有运行该选择器。
3. **CNY/中报不自动证明所有字段语义。**所读600519行含`CURRENCY=CNY`、`REPORT_TYPE=中报`；该样本利润表已核对元/人民币/合并/半年累计，但其余公司、资产负债表/现金流及比较期是否重述仍待验证，不能推广为全局口径已确认。
4. **更正绑定尚未验证。**公告ID/adjunctUrl与数值版本是不同证据；同报告期、抓取时间晚或`UPDATE_DATE`晚都不足以证明已覆盖更正稿。
5. **生产行为尚未实现。**异步来源operation、取消/ACK、admission与快照冻结需要S2/S3接入；本脚本只证明有限公开端点当时可访问，未验证生产取消能力。

仍为`not_run`：所有定期报告类别的latest筛选、来源失败/数据待收录/修订未确认负例、字段精度与单位归一化、其余公司及三表原文核对、不可变业务快照、线上完整Agent报告。AC-01～05不能因这次探针整体标pass；S2保持未完成。

## 一份官方原文的有限核对

在加载pdf/web-access技能后，另一次公开请求取得[600519对应巨潮官方PDF](https://static.cninfo.com.cn/finalpage/2026-08-15/1225475868.PDF)：HTTP200，832,321字节，网络时限15秒、文件上限5MiB。原文110页；仅从目录定位财务报告并局部读取，渲染[第30页](../../artifacts/validation/source-probe-600519-profit-030.png)和[第31页](../../artifacts/validation/source-probe-600519-profit-031.png)后人工目视核对，未新增全文解析系统。这1份PDF请求与前述22次API探针分别记录。

原文合并利润表标明2026年1～6月、元、人民币，列分别为2026与2025半年度。下表四字段的两期金额与东财原JSON逐项相同（原JSON以Decimal解析）。第5页主要会计数据也用“营业收入”列示，两个营收项目应保持独立。

| 来源字段 | 原文项目 / 页码 | 2026半年（元） | 2025半年（元） |
| --- | --- | --- | --- |
| `OPERATE_INCOME` | 营业收入，第30页；主要会计数据第5页 | 90,703,260,964.48 | 89,389,354,416.84 |
| `TOTAL_OPERATE_INCOME` | 营业总收入，第30页 | 92,278,072,083.21 | 91,093,762,553.97 |
| `NETPROFIT` | 合并净利润，第31页 | 46,033,330,566.78 | 46,986,681,449.24 |
| `PARENT_NETPROFIT` | 归属于母公司股东的净利润，第31页 | 44,516,880,421.86 | 45,402,962,298.10 |

这次确认的是一个未审计半年度报告样本的字段对应、单位与期间；不证明更正绑定、所有公司通用字段字典或全部财务分析正确。PDF/hash及逐条Decimal比较结果保存于field audit，S2后续据此明确指标口径。

## 可复现入口

在项目目录运行，`--label`只记录执行环境，不改变工具权限。需要可访问公开网络；失败必须读取manifest分类，不能据此判断股票不存在。默认日期使用本机北京时间；以下固定日期用于复现本次查询条件。

```powershell
python scripts/probe_sources.py --companies 600519 000858 300750 --as-of 2026-10-14 --max-requests 24 --time-budget 240 --label manual
```

脚本每次新建`artifacts/validation/source-probe-<UTC时间>-<label>-<随机尾缀>/`，保存原响应与manifest，未全部通过返回非零。传输失败/403/429不会循环重试或绕过；同host已发生传输阻塞时停止重复请求。巨潮失败时整个probe最多对第一家公司尝试一次已核查的东财公告后备，明确记录新provider；本次未触发该路径，后备仍未实测。

## 上游依据与归属

请求参数和字段入口基于AKShare的[个股信息源码](https://github.com/akfamily/akshare/blob/fe10d1decb705e5f43cc8ca3339ca39e580fb8f4/akshare/stock/stock_info_em.py)、[巨潮公告源码](https://github.com/akfamily/akshare/blob/fe10d1decb705e5f43cc8ca3339ca39e580fb8f4/akshare/stock_feature/stock_disclosure_cninfo.py)、[按报告期三表源码](https://github.com/akfamily/akshare/blob/fe10d1decb705e5f43cc8ca3339ca39e580fb8f4/akshare/stock_feature/stock_three_report_em.py)及[东财公告后备源码](https://github.com/akfamily/akshare/blob/fe10d1decb705e5f43cc8ca3339ca39e580fb8f4/akshare/stock_fundamental/stock_notice.py)。公开源码证据与[对应MIT许可证](../../artifacts/validation/source-probe-akshare-LICENSE.txt)已保存。独立有限探针与原响应留存由本项目编写，不能计为自研财报数据源。
