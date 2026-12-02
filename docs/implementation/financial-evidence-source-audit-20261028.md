# 财报原文研究：接手核对与实施清单

2026-10-28。本记录为本次实施追加；历史发布、审批、失败及证据索引不覆盖。

## 源码与工件核对

- `sdk_worker.py:35,43` 仍限制旧结构化采集12MiB，拒绝 `/Archives/` 与历史submissions分页。新增原文入口必须独立实现。
- `history_provider.py:374` 起的 `sec_objects` 会从Assets事实合成报告期，返回的recent只有form/reportDate/filingDate，不含真实accession或primaryDocument；不能用它拼接公告地址。
- `research_v28/profile.py` 固定必需槽位；`catalog.py` 预生成option；`compiler.py` 通过render_statement生成正文；`prompts.py` 主要发送指标/事实/目录。目前不存在完整原文研究闭环。
- `research_v28/prompts.py:41` 将序列化字节数与MAX_OUTPUT_TOKENS相加。新流程必须独立校验字节和token，保留旧版本精确重建行为。
- `history_monitor_loop.go:66` 固定 `finrun-history-agent.1.0`。本轮不升级监测。
- reading3网页和Go导出以既有阅读对象及数值依据为核心；新Claim需要独立版本的证据定位合同。
- 已读取指定七份文档及 `reading3-final-delivery-20261026.json`。历史索引包含3run/10发送及旧12run/4批冒烟证据；其质量边界仍有效，不能称为新研究质量或当前服务健康证据。

## 依赖顺序

1. 冻结样本、公司级拆分、50题目标、标注规则、评价分母及新合同草案；原文答案待真实文档后补。
2. 独立SEC submissions发现/限定历史分页与两份HTML获取；固定身份、期间、accession、primary document及hash，保留失败。
3. 先用两家公司四份真实公告验证，再解析DOM位置、段落/表格与章节；未对齐结构化数据明确降级。
4. 关键词检索、章节/表格读取和覆盖日志通过人工证据题后，再推进开放研究与模拟风险验证。
5. 准备公平A/B/C评测；真实模型先形成冻结载荷、新scope及具体额度的可审阅对象。质量与成本支持后才接入Go正式任务/阅读页；部署前另核即时状态、备份和回滚。

## 当前验证性质

当前为本机源码核对。未调用付费模型，未操作数据库、容器、服务或旧验收scope。web-access前置检查显示Node24可用、Chrome未连接；公开静态SEC来源可按该技能的curl路径探测，不需要用户登录态。后续网络访问结果另存，不将连接准备当成已取得原文。

## 追加：独立工件与来源探针

- 历史最终索引94项全部逐文件SHA256一致，核查产物 `artifacts/validation/financial-evidence-takeover-20261028/historical-index-audit.json`。该核查发生在本轮状态文档追加之前；后续追加不覆盖原历史hash。
- `scripts/probe_financial_evidence_source.py` 固定最多两次submissions请求、单响应4MiB、45秒目标。沙箱首次ConnectError，未收到HTTP响应，失败保留于 `financial-evidence-source-probe-20261028T071045Z`；经授权的外部网络执行后两次HTTP200，完整raw/hash/元数据保留于 `artifacts/validation/financial-evidence-source-probe-20261028T071102Z/result.json`。这是元数据可达性证据，未下载公告正文，不能算阶段1通过。
- Apple CIK0000320193、Microsoft CIK0000789019均有2023、2024、2025财年10-K记录，可从官方返回的accession和primaryDocument构造正式归档路径。Microsoft的accession由第三方申报代理开头，不能误用“accession前缀必须等于公司CIK”的验证。
- 本机常规Python没有edgar模块；仓库 `.cache/sdk-evaluation-venv` 有EdgarTools5.62.0，安装源码中的 `download_entity_submissions_from_sec` 调用官方submissions URL。运行时import探针挂起，已中断，不能宣称SDK适配成功。独立入口采用可观察、可计账的限定transport，保留旧SDK不变。
- SEC官方访问说明已核对：固定申报身份User-Agent、当前最多10请求/秒；新入口计划4请求/秒且串行，不进行自动站点遍历。来源：[Accessing EDGAR Data](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data)。

## 追加：真实来源阶段结果与独立复核

两家公司四份原文已取得：`artifacts/validation/financial-evidence-development-20261028T073040Z/`。首次独立审计直接比较英文显示日期与ISO日期而失败，保留 `independent-document-audit.json`；显式解析英文月/日/年后 `independent-document-audit-r2.json` 四份通过。所有文件、manifest、原始submissions及HTML DEI公司CIK/10-K类型/实际期一致；不是模型分析准确率。

其余三家公司六份原文取得于 `artifacts/validation/financial-evidence-expansion-20261028T074134Z/`，同目录 `independent-document-audit.json` 六份通过。五家公司均由既有 `history_analysis.classify_us` 按官方submissions SIC确认为非金融公司；对应元数据探针目录中的 `nonfinancial-eligibility.json` 保存结果。独立冻结清单 `docs/evaluation/financial-evidence-20261028/document-corpus.v1.json` 包含10份原件、各自来源/期间/申报版本/文件及manifest哈希，总原始字节29,024,711。Amazon/Costco只做来源身份核查，不参与检索调参或查看测试答案。

SDK后续实际运行探针成功，不能再将前述单独import挂起当成SDK不可用结论。原 `sdk_acquire` / `sdk_worker` 完全未修改，Apple结果 `financial-evidence-existing-sdk-20261028T074722Z/result.json`、Microsoft结果 `financial-evidence-existing-sdk-20261028T074859Z/result.json`，均通过EdgarTools5.62.0取得目录和companyfacts、各2请求；仍遵循旧12MiB和Archives禁令。Apple记录的原始事实含真实accn，可进一步与HTML数值/单位/期间逐项对齐；这一步的取数成功本身还不是全部财务口径验证通过。

主代理独立离线/模拟测试 `artifacts/validation/financial-evidence-independent-tests-20261028-r1/result.json`：新采集、解析、检索、实验工作流、比较及既有history_metrics共36项，0失败/错误/跳过。未运行Go、PG、Docker或生产验收，不把上述测试计数当作独立公司样本数。全部付费模型调用仍为0。
