# 2026-11-03 完整四案例B/C真实验收：未通过

用户明确授权“可以继续完成完整 B/C 研究验收”。本次“完整”指先前冻结的Apple/Microsoft各B_current_MDA与C_current_MDA共4run，不是原B两期所有Item7/8，也不是保留集50题研究质量验收。四run全部得到终态，但没有reviewed或可发布报告，不能把“批次跑完”称为“研究验收通过”。

## 冻结与费用边界

续行pack SHA256 13a7110dc170b376282b30b0d0ed59ebb1664a594c016ddbf4c12b8e6d194ea9，scope evidence-current-mda-bc-continuation-20261103-r1。与原r8的四份case输入、提示词、数据、模型、三角色合同和容量门完全一致。新独立执行器仅加强剩余总次数/金额、继承核对及HTTP状态留证，原冻结文件未修改。

原总24发送/USD0.30中，前两轮2发送、未知预留USD0.0121152及已确认usage峰价估算USD0.0017694保留。因此本轮最多新增22发送、USD0.2861154，不重新申请或默默扩出整批额度。每run仍6发送、600活动秒、32工具、8物理搜索、12物理读取，补查共享上限；无自动重试、新来源或新节点。

## 完整结果

| 案例 | 真实发送 | 输入tokens合计 | 输出tokens合计 | 工具/搜索/读取 | 活动秒 | 停止原因 |
| --- | ---: | ---: | ---: | --- | ---: | --- |
| Apple B | 2 | 23463 | 4463 | 13/4/7 | 31.134 | UNBOUND_NUMBER |
| Apple C | 4 | 33535 | 2681 | 20/4/8 | 31.628 | UNBOUND_NUMBER |
| Microsoft B | 1 | 4574 | 521 | 10/3/6 | 11.277 | EXACT_WIRE_OR_TOKEN_CAPACITY_EXCEEDED |
| Microsoft C | 2 | 11595 | 2318 | 9/3/5 | 25.367 | UNBOUND_NUMBER |

分母4，0通过，真实调用9（4 Planner、5 Analyst、0 Reviewer）。9个真实HTTP响应均正常收到，当前失败来自请求容量或本地输出合同验证，而非把前次供应商繁忙继续算作同一错误。输入共73167、输出9983tokens，按峰时未命中价保守估算USD0.0339297，实际发票未查询。累计三轮11真实发送；含旧未知预留的估算/预留合计USD0.0478143，原授权内剩余13发送/USD0.2521857。新scope pending为空；旧scope仍pending，不清账、不退款、不覆盖。

B与C都未成功，早停位置不同，累计tokens/费用不可直接用于宣称哪组研究更好或更便宜。没有真实Reviewer审阅结果，更没有金融准确率。程序数值守卫拒绝也不等于底层财务数值全部错误。

## 真实问题与原件核对

三份Analyst输出的JSON能解析，但在text_zh直接书写金额、百分比、年份，未使用精确的{{fact:ID}}或{{calculation:ID}}格式。原提示只提“程序占位符”而没有充分明确语法及原始数字约束，mock固定答案掩盖了真实模型理解问题。程序保持拒绝，未用宽松解析或事后替换绕过。

Microsoft B已先完整读取当前MD&A，但Planner并未明确获得“B完整语料已准备、无需重复搜索”的约束，又产生重复检索。离线重建实际被阻的Analyst wire为98234字节/24986离线tokens：字节没超，tokens超986。完整evidence字段73773字节；重复tool_results4458字节。按字段单独计数含模板开销不能相加。原始未发送请求已单独封存，不将其计入真实发送或实际usage。

独立投影审计核对所有9请求的精确wire、短引用展开、原始/投影对象和完整表格语义；另从4份冻结SEC HTML核对128个独立证据块与DOM/文本hash一致。原件核对还发现Apple B候选c9/c10把美元gross margin（毛利额）译为毛利率，而原文另有gross margin percentage（毛利率），会造成语义混淆。它们均已因合同拒绝，未发布。c4对美洲增长及不利汇率影响转述与引用原文对应；这些只是主代理对拒绝稿的具体缺陷诊断，不是人工金标或金融准确率评测。

## 后续离线修复

在不改旧冻结源/合同的独立草稿中明确占位符语法、基础三指标范围、无数字业务称呼、毛利额与毛利率的区别；B明确完整读取状态并拒绝重复初始取证。正文、表头、单位、脚注和所有原文块不截断。候选Reviewer初次重建仍超24000门，失败记录保留，不能只看Analyst请求通过就封为ready。下一版须补齐实际问题覆盖、全部动态角色容量、错误回复回归和无损解码；本轮不再追加付费请求，修正版本需另行冻结审阅，不能在同一冻结评测中改提示词再重跑。

本轮无Go/PostgreSQL/Docker/生产任务/正式阅读页接入、无生产即时健康检查。阶段5未通过，阶段6不启动；历史数据、审批、错误和证据索引保留。未reviewed的run不导出为正式报告。

## 证据位置

- pack/批准模板：artifacts/validation/financial-evidence-bc-continuation-20261103-r1
- 明确授权与独立前置核对：artifacts/validation/financial-evidence-bc-continuation-review-20261103-r1
- 原始真实请求/响应/账本/进程回收：artifacts/acceptance/evidence-current-mda-bc-continuation-20261103-r1
- 独立投影/原件审计：artifacts/validation/financial-evidence-bc-live-20261103-r1
- 未发送容量重建及失败：artifacts/validation/continuation-capacity-diagnostic-20261103-r1
- 独立配额测试：scripts/test_evidence_continuation_quota_offline.py，22准入/23拒绝/费用拒绝；四真实子进程mock均reviewed只证明mock协议，不并入真实通过数量。


## 本轮离线修复完成及下一批准对象

独立候选补齐占位符/原文译名/B完整读取状态约束和无损table_defaults。真实错误回复、B非空计划正常/恢复路径和单表/空结构/无表回归通过；最初24083tokens和UNSUPPORTED_PERIOD失败保留。12份角色重建最大23005tokens，主代理独立解码两家公司完整投影一致。进一步冻结修正包358166fce7b047660688819303ef04a64945aa9a04cfed454fad627d03c9e902，四个独立子进程mock均reviewed且阅读Schema/HTML/Markdown/ZIP导出通过；这些均不是修正版真实模型研究质量。旧所有合同和代码hash不变。

修正版本准备成可直接执行对象，剩余累计边界内新13发送/USD0.2521857，未获新live批准、0真实发送、live scope不存在。具体对象见 financial-evidence-bc-corrected-paid-approval-20261103-r1.md；需按用户原要求确认新冻结版本后执行。本轮真实4run的0通过结果保持不变。
