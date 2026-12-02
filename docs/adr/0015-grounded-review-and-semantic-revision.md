# ADR 0015：逐目标审查、可定位异议与语义返修终止

日期：2026-10-24。状态：用户已批准实施；无变化返修直接停止已经单独确认；新真实模型额度待最终载荷批准。独立版本2.6，旧版本固定任务不迁移。

## 问题与证据

2.5真实三市场中，CN/HK的Analyst通过后收到缺少事实定位的coverage_missing意见，返修却返回与上一稿完全相同的CompiledFindings，再次消耗审查。CN还把符号问题及其附带的跨期局限混淆，连续两次comparability枚举不合合同。HK/US首稿待核实理由依赖通用enum与隐含scope子集求交，返修才获精确允许值。原16请求、7Analyst/6Reviewer回复及失败均保留。

## 决策

程序从重新编译的当前稿构造有hash绑定的review_contract，逐目标声明类型、goal/predicate、comparability允许值、关联事实/结论、完整覆盖证明、数据局限以及尚未选择的合法补充选项；其余六检查共享相同的pass/fail规则。Reviewer继续独立审查，不因程序编译通过就自动接受。

拒绝或停止必须附有限枚举、相容检查、当前目标内事实/结论定位和明确动作。coverage_missing必须对应实际未覆盖事实；已明确标注的unknown或不可比不等于遗漏。selection_bias可以要求补选本题尚未选取的合法结论，具体由Analyst选择执行；不将全部可选结论都变为必需。原子证据/期间/口径/呈现或禁止假设方面无法通过补选修复的定位疑问停止run，保留给检查，不改原值或自动认定为财务事实。

错误的Reviewer输出返修Reviewer，不驱动Analyst。反馈提供精确allowed与合同路径；Reviewer安全上稿用程序索引/有限检查编码与绑定复现原位置，不回显任意ID、未知链接内容或额外指令。完整原回复/诊断保留；超过24KiB的复杂安全上稿明确阻断，不截断原证据或冒称完整。

对审查后的Analyst返修，在下一次模型调用前比较语义hash，忽略编号、顺序和主题搬移；无变化直接RESEARCH_REVISION_UNCHANGED，变化却未完成补选动作则RESEARCH_REVISION_UNRESOLVED。不自动通过、不重复付费审查同稿、不新增仲裁Agent或预算。用户已确认这条终止政策。

scope首次目录与编译校验共用allowed_missing_evidence。新图继续使用现有LangGraph/Go效应门控；不增加框架、财务指标、外部来源或自主网络工具。每run六发送/600秒、Planner两次/Analyst和Reviewer各三次、共享修正三次及未知不重发不变。

## 容量与多版本边界

保持96事实/192结论/200审查目标/八主题、请求512KiB、响应2MiB、固定效应16/32MiB和输出393216tokens。80字符编号+192结论+64待核实请求的组合需实际检验。通过共享六检查规则、statement目标隐含自身ID、data_limitations引用完整facts、Reviewer省略重复原selection解决容量；完整编译正文、证据、局限、工具回执和完整稿hash均保留。

新增protocol12、research26_固定工具、2.6合同/错误注册/追踪/报告/Web读取；新开关默认关闭，无新独立live批准时零派发。旧2.5 Python、提示词、失败、报告和账本保留。默认切换授权已取得，仍待完整真实质量；本ADR不增加真实模型费用授权。

## 验证要求与限制

原始回复精确重放；有效/无依据异议、未知或错题引用、同稿编号作弊、真实补选、反馈依赖、停止无报告、暂停恢复/未知结果/回调复用，以及最大容量均需回归。主机、实际PG、固定Linux和真实Go/Worker/工具/PG受控模型分别记录，最后再做新批准的真实验收。程序验证引用与适用性不等于外部审计，也不保证每个真实模型输出都会成功。

实施与进度：`docs/implementation/agent-reviewer-remediation-plan-20261024.md`，结果：`docs/implementation/agent-reviewer-remediation-results-20261024.md`；STATUS/VALIDATION和根计划文件采用追加记录。
