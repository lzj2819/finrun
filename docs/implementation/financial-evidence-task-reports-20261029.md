# 单公司单任务财报候选构建

依据[目标对齐方案](financial-evidence-goal-alignment-20261029.md)实施；人工评测不是前置条件。范围为Apple/Microsoft、各两份已冻结2024/2025财年10-K。只读取本地真实来源工件，无新网络、付费模型或生产操作。保留AMZN/COST测试集和历史r1检索诊断，不按测试题号硬编码报告。

## 报告目标与本轮边界

在一个任务内复用三项已对齐数值、组织共享原文、补查证据缺口，并产出中文报告候选及同源HTML/Markdown/ZIP。模型节点仍为Planner、Analyst、Reviewer；本轮全部使用代理编写的确定性fixture，不能证明真实模型的选题、理解、审查质量或金融分析准确率。

新增任务取证缓存按文档/块/hash保存来源，复用已有搜索、中心块及作为邻接上下文读过的块。复用邻接块时明确返回原读取包，不冒称重新读取了完整新窗口。未找到候选、预留预算导致延后和预算耗尽后未执行请求均记录，不静默丢弃。8次搜索/12次读取/32工具共享同一会话及账本；6模拟发送和600秒不增加。

## 已保留的构建轮次

- `financial-evidence-task-report-20261029-r1`：两家各3次模拟发送、6搜索/6读取/12工具，6条主张。Apple解释全unknown，Microsoft仅现金流解释可转述，不作为有用研究已经完成的证明。r1最初没有执行前源码freeze；runner源码后来有局部补丁，反向重建的快照只能标注reconstructed，不能称当时源码独立精确匹配。
- `financial-evidence-task-report-20261029-r2`：执行前保存真实源码字节/hash与语料/索引/对齐输入清单；Planner→共享取证→Analyst请求补查→实际取证→同进程状态重建→Analyst→Reviewer，共4模拟发送。Apple为7搜索/6读取/13工具、18实读块，有一次原读取包缓存命中；Microsoft为7/7/14工具、21块。未扩额。

r2局部公司解释只有实际已读来源支持的内容：Apple产品毛利额增长的成本、组合和关税抵消，明确不等于归母利润原因；Microsoft服务器/云服务局部收入驱动及经营现金流收款、供应商员工付款和所得税的抵消。整体收入、归母利润等未充分确认的解释仍以待核实保留，不从相关数值推导因果，不以此前20题候选补填原文。

r2 Planner的search_requests虽进入mock trace，但执行仍取自fixture闭包，是固定场景原型。不能称开放Planner合同已经接入。后续闭合操作合同应真实验证并执行Planner返回的请求，保留模拟与真实模型能力的区别。

## 数值、来源与阅读验证

主代理独立从SEC原始字节重放两家24条对齐事实、70个inline实例和6项已有同比；每个报告另核对所用6事实、3已有计算及所有实读块的真实DOM/文本/文档hash和读取日志。r1/r2均通过。没有新增财务定义；净利润字段缺失不以归母利润替代。局部中文转述经代理来源审阅，不是人工金标或独立金融真值。

阅读层为独立 `evidence_reading_experimental.py`：核对输入binding、事实快照、审查父稿hash、已读引用、单位/期间与预算，再由程序替换数值占位符，封存reading hash。正文按数值事实/公司解释/综合/待核实区分，技术记录折叠。原文仅转义为文本，不执行申报HTML；官方链接限制为SEC HTTPS。

网页、Markdown与ZIP由同一reading对象生成；三幅图用同一数值对象绘制，精确美元值和真实起止期间仍保留。r2实际ZIP每包6成员逐字节重读一致、CRC正常。风险测试覆盖未读引用、错版本、父稿/读取对象篡改、原文/模型HTML注入和ZIP成员覆盖。文件浏览器初验1280/390宽、图表加载、全部主张、原文精确展示和无横向溢出通过；阻断所有外部请求，未连接生产。

阅读合同v1保留供r1重放，v2增加主题标签，防止多个待核实段落无法辨认所属指标。v1 schema通过r1导出时保存的SHA核对恢复到原字节；未将v1原工件覆盖成v2。v2导出器明确使用独立schema和版本。r1初期阅读器源码未预冻的缺口也不冒称已验证，最终候选将另留当前实现及合同hash。

## 尚未证明的能力

本地监督器可限制子进程，但新runner尚需独立超时/退出证明；旧监督器测试不冒充新链路证据。恢复目前为同进程checkpoint重建，共用内存会话，没有证明跨进程恢复缓存/检索配额或Go权威账本。真实token计数仍unknown，mock空白分词检查不是供应商容量证明。跨证据语义、表格/脚注全面正确、重要变化完整覆盖和真实模型成本均未建立。

正式Go/PostgreSQL/Docker任务集成、权限和发布幂等、实际取消清理、生产网页及部署未实施。324项旧发布实现继续保护，生产即时健康未探测。下一步不得把离线样稿或模拟Reviewer通过当作正式接入条件已经满足。

## 2026-11-01 完成独立核验与可展示交付

最终取证轮次为 `financial-evidence-task-report-20261029-r3`，实际runner为 `run_task_report_mock_v4.py`，使用新增闭合 `task-plan.experimental.1` 合同。Planner返回的search_requests现被解析、验证并实际执行；最多三个补充问题和六个初始搜索请求，为补查保留额度。另一个合法计划只执行一个不同初始查询，完整run共四次工具，证明不再固定执行六查询；foreign来源的非法计划被拒绝、没有报告bundle，原UNKNOWN_REPLY_NO_RETRY失败及直接合同INVALID_OPERATION核对均保留。回调异常被旧mock运行器保守归为未知回复，不冒称错误分类已完善。

两家公司最终各4次模拟发送、7条主张。Apple为7搜索/6读取/13工具、18个实读块，Microsoft为7/7/14工具、21块；最大序列化模拟请求分别123,107与67,918字节，token仍unknown。程序数值复用已有底座；主代理独立核对6事实/3计算/实际读取及真实DOM，重放冻结源码、四次请求/回复hash、Planner计划与执行日志、最终输入binding和阅读对象，通过。公司解释仍只限于上述三处局部转述，未把整体变化原因补写成已确认。

最终阅读交付为 [Apple](../../artifacts/validation/financial-evidence-task-verification-20261101-r1/AAPL/reading/report.html) 和 [Microsoft](../../artifacts/validation/financial-evidence-task-verification-20261101-r1/MSFT/reading/report.html)，同目录含同源Markdown、reading JSON、三幅SVG及ZIP。最终导出前保存阅读器/导出器/合同/检查脚本实际源码快照；每包6个成员从实际ZIP重读与独立文件逐字节一致，CRC通过。全部14条主张保留，unknown没有隐藏。

11月1日相关71项主机离线/模拟/子进程测试通过，0失败/错误/跳过，不与以前轮次累加。最终浏览器首轮发现Microsoft展开证据时，长DOM位置字符串造成390宽横向溢出；原失败和截图保留，修复仅增加元数据换行，未改文字/数值/证据。修复后阅读专项3项通过（是71项中阅读范围复验，不合计为74项），最终两公司1280/390默认及证据展开、全部主张/引用精确文本、图表、无溢出及无页面错误均通过；所有外部请求被禁止且实际为0。主代理目检手机展开截图，原文位置可换行。

新runner已实际执行强制超时负例，触发kill并communicate回收，exit_code=1、无自动重试、ledger_status=unknown_after_kill。设置超短0.001秒后的实际含启动/退出耗时为约3.057秒，不能称毫秒级硬期限证明，也没有证明中断后的发送/工具累计可恢复。正常任务和超时行为已分别记录；跨进程恢复、Go权威预算、真实tokenizer/模型与正式集成仍未完成。

验证入口：`scripts/audit_evidence_task_report.py`、`scripts/verify_evidence_task_delivery.py`；独立记录见 `financial-evidence-task-verification-20261101-r1/delivery-validation.json`、`tests.json`、`reading-tests-after-layout-fix.json`、两家 `browser-final/browser.json` 及 `forced-timeout/attempt-result.json`。离线构建阶段达到“可查看、可追溯的两家公司报告候选”，没有达到金融研究质量或正式发布验收。
