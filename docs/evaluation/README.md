# 可复现端到端冒烟评测

运行 `python scripts/evaluate_live_reports.py --output NEW_EMPTY_DIRECTORY`，从 [固定批次目录](live-batches-20261026.json) 的明确 manifest 与 CN/HK/US detail 重算。目录、文件和 SHA256 逐一验证；不扫描私有缓存、不联网、不提交模型请求。产物为 JSON、逐run CSV 和简洁 Markdown。

当前历史重算结果：[报告](../../artifacts/validation/reading3-integration-20261026/evaluation-history/report.md)、[JSON](../../artifacts/validation/reading3-integration-20261026/evaluation-history/metrics.json)、[CSV](../../artifacts/validation/reading3-integration-20261026/evaluation-history/runs.csv)。三批完整分母分别为 3/3、0/3、1/3，发送预留分别11、0、8；不能只挑正式成功报告统计。

发送预留、确认回复和未确认预留分开。tokens是供应商用量字段，不是金额；活动时间和“创建至记录更新时间”分开，updated_at并非专门的终止时间戳。校验拒绝按节点尝试计数，成功返修中的拒绝也保留。程序重建通过不是金融分析准确率。

每市场仅一家公司、各批次不同提示词/合同与故障背景，属于固定小样本冒烟，不能称严格AB或泛化成功率。mock合同/容器结果独立记录，不进入真实模型分母。本次reading3真实批次已完成，含本批的确切命令、四批结果与独立复算证据见下方；旧结果不改写。

## 本次 reading3 的完整复现

下面命令从本次确切真实 manifest 加入第四批，重新计算全部12个run、4个批次；输出目录必须尚不存在：

```powershell
python scripts/evaluate_live_reports.py --output artifacts/validation/reading3-evaluation-reproduction --new-manifest artifacts/validation/agent-a28-reading3-live-20261026T083756Z-132e59/manifest.json
```

[含本次完整报告](../../artifacts/validation/reading3-integration-20261026/evaluation-with-reading3/report.md)、[JSON](../../artifacts/validation/reading3-integration-20261026/evaluation-with-reading3/metrics.json)、[逐run CSV](../../artifacts/validation/reading3-integration-20261026/evaluation-with-reading3/runs.csv)。新reading3批次为3/3正式报告、10发送预留/10确认回复、99.1911活动秒、267000供应商tokens；HK有一次工具主题拒绝后恢复。不是三市场全部首稿成功。

已另用独立新目录实际复算；[复算核对](../../artifacts/validation/reading3-integration-20261026/evaluation-reproduced/reproduction-check.json)证明12行/4批，JSON、CSV、Markdown三个输出与前次逐字节及SHA256相同。所有旧输出保持不变。复现无需模型密钥，不联网，也不创建研究任务。

## 2026-10-29 原文研究自动化实施

用户已取消人工评测环节，原文研究继续构建，不再等待复核表或人工金标。新的[自动化对照协议](financial-evidence-20261028/comparison-protocol.automated.2.json)保留代理参考的真实来源，分别报告程序数值、原文定位、实际读取、预算与失败；不将自动检查或模型自评称为金融分析准确率。旧人工评分入口和历史pending记录保留，供重放历史使用，不作为本轮实施前置条件。

完整章节与按需取证的无模型对照仅比较机械覆盖、载荷和工具行为；真实模型输出、tokens与成本尚未产生时明确留空。取消人工评测不改变付费模型新scope及额度的授权要求，也不等于生产发布。执行安排见[实施记录](../implementation/financial-evidence-automated-continuation-20261029.md)。

## 2026-11-01 单任务离线候选

[Apple中文候选](../../artifacts/validation/financial-evidence-task-verification-20261101-r1/AAPL/reading/report.html)、[Microsoft中文候选](../../artifacts/validation/financial-evidence-task-verification-20261101-r1/MSFT/reading/report.html)使用各自一个任务的共享预算与真实SEC原文，正文和审核均为确定性模拟样稿。每份同目录提供Markdown、reading JSON和ZIP。固定测试题不再逐题驱动取证；Planner有界参数经验证后实际执行，并有补查路径。

这两份是可核查的工程候选，不是金融分析准确率评测或正式模型结果。局部披露与整体变化解释区别保留，unknown不隐藏；71项程序测试和导出一致不代表语义正确。验证、失败及剩余限制见[交付记录](../implementation/financial-evidence-task-reports-20261029.md)。

## 阶段2—4的新离线版本

[Apple](../../artifacts/validation/financial-evidence-stages234-20261101-r4/AAPL-reading/report.html)、[Microsoft](../../artifacts/validation/financial-evidence-stages234-20261101-r4/MSFT-reading/report.html)现由真实跨进程恢复的独立工作流生成，仍为模拟模型样稿。每份同目录有Markdown、JSON、图和ZIP。90项相关测试、10份原件结构核对、事件/原文审计及取消超时等行为分开记录；不是90题金融准确率，也不代表全部表格含义已确认。原r1—r3及trace hash失败保留，详情见[实现清单](../implementation/financial-evidence-stages234-20261101.md)。

## 2026-11-02 对照验收准备

新增`prepare_evidence_stage5_comparison.py build|verify DIRECTORY`，不覆盖旧人工比较入口。已生成[离线准备清单](../../artifacts/validation/financial-evidence-stage5-preparation-20261102-r1/comparison-pack-r7/manifest.json)，全部50题ID和未尝试状态保留。A未执行，B/C只是同任务/表示下的输入候选，C实读来自历史模拟，不是新真实结果。B完整格网/定位元数据候选超字节上限；原文纯文本大小另列，不能据此认定整章方案不可行或C研究质量更好。tokens仍未知，包明确禁止live执行且不满足严格配对准备度。

独立原文/范围/块集合/数值底座/字节审计通过，9项本轮相关测试通过，不是研究准确率；没有模型评分或新的模型结果。人工评测按用户决定取消，语义、遗漏、正确拒答和中文可读性没有独立真值时继续未测量。下一步与全部失败见[结果](../implementation/financial-evidence-stage5-results-20261102.md)。


## 2026-11-02 容量检查进一步实施

新增可逆证据字典投影、真实SDK本地wire捕获与官方数据离线计数；C在本地计数下已低于24k，B仍超限。模型理解压缩格式、逻辑章节完整性及服务端tokenizer等价未证明，不能作为质量优势或付费执行许可。完整结果与失败见[容量记录](../implementation/financial-evidence-capacity-results-20261102.md)。


## 2026-11-02 章节连接与三角色请求冻结

新增语义表格投影及三角色独立SDK请求合同。四原件八个章节组物理连续；显式continuation闭包逐项核查，两处范围外目标实际已在保留父块及链接原文中。独立解码14,593个保留语义格子一致，不声称全部隐含关系已确认。最终角色r6八次真实SDK本地捕获均低于512KiB/24k输入，最接近上限为Microsoft补查Analyst23,858tokens。18项相关测试通过，首次系统临时目录17个权限错误与仓库临时目录复跑均保留。

已冻结4run/24发送、576,000输入/98,304输出tokens、拟申请USD0.30的独立scope方案，未批准/未执行，也没有硬消费封顶保证。固定B全文方案仍超限，live执行入口仍关闭，故不是批准即可执行的完整付费包；不要求空白额度授权。0真实模型/生产操作，未核查即时健康；监测与旧合同不改。详见 docs/implementation/financial-evidence-role-freeze-results-20261102.md（文档内相对路径以仓库为基准）。


## 2026-11-02 可直接审阅的隔离付费验收对象（待授权）

最终批准对象 docs/implementation/financial-evidence-paid-approval-20261102-r8.md，pack SHA256 ced9a9c3deb787b8fe9b34b534929f36cf223b8ab332072c9bd7c7b7ad418b37。原B两期Item7/8仍超限；本次另名B_current_MDA/C_current_MDA，在相同最新冻结MD&A语料比较全文与按需，两期现有数值及公式相同，不冒称原B成功。新执行入口具备精确wire/token准入、独立scope共享额度、效应前fsync、真实回复封存、短引用展开、未知不退款/不重发和监督取消回收；旧SDK/live流程及生产实现未改。

四个mock run各3发送、全部reviewed；独立解码724块出现/1428语义格子出现、原件数值审计及阅读导出通过。28项主机测试零失败/错误/跳过，真实子进程取消/超时/并发/启动前取消/未批准拒绝通过。r7取消撞中日志未提交尾部的失败完整保留；r8新增独立未知终态证明，保持尾部/锚点/预留，故不承诺所有中断可恢复执行。详情见 docs/implementation/financial-evidence-executable-results-20261102.md。

拟独立4run/24发送、本地额度USD0.30；每run6发送600秒32工具8搜索12读取不变。没有真实模型调用，没有live批准回执或真实scope，未操作生产或核查健康。下一步仅等待用户对冻结对象的明确付费授权；不得复用旧scope或余额，供应商账户无硬封顶的限制已披露。


## 2026-11-03 r8获批后真实API验收受供应商繁忙阻断

用户批准冻结r8（pack ced9a9c3deb787b8fe9b34b534929f36cf223b8ab332072c9bd7c7b7ad418b37），新live scope执行。4run完整分母：Apple B Planner真实发送1次，供应商service_unavailable_error、无usage/模型结果；另3run均被共享scope未知门禁阻止、0发送。0reviewed，四worker回收，无重试。首请求wire12,406字节/离线3,594tokens；USD0.0121152预留保持pending，实际收费未知，不能将confirmed_usage=0当免费。

原始请求/错误、终态和独立审计留存，冻结版本/模板/历史不改。阶段5质量/成本未得结论，未进入Go/数据库/生产接入，生产健康未检查。再次付费必须另备新scope/额度批准对象，不能清除pending或复用旧余额。详见 implementation/financial-evidence-live-results-20261103.md（从docs/evaluation读取时为../implementation/financial-evidence-live-results-20261103.md）。


## 2026-11-03 获授权单次诊断重试成功

用户要求“再试一次，检查一下是哪出了问题”，限定为原Apple B Planner完全相同wire的一次POST，新独立scope；未续跑整批。HTTP200/4.161秒，输入3618/输出570tokens，峰价估算USD0.0017694；离线计数3594少24，服务端模板等价仍未证明。Planner合同/事实/期间/操作边界通过，未执行搜索和后续模型，0完整研究run。DeepSeek官方当日部分中断事件影响V4.1 Flash，与首次繁忙及本次同请求成功相符，支持临时供应商故障判断，不冒称内部根因。

补齐独立诊断HTTP状态码归档，3项离线MockTransport门禁/超限/请求一致检查通过；冻结执行器/旧pending和56个原执行证据文件未改，旧USD0.0121152未知预留保留。累计2真实POST/1成功Planner；研究质量和B/C完整成本仍无结论，未进入生产接入。详见docs/implementation/financial-evidence-provider-retry-results-20261103.md（路径从仓库根计）。


## 2026-11-03 四案例真实B/C验收0/4通过，修正版等待独立批准

冻结续行包13a7110dc170b376282b30b0d0ed59ebb1664a594c016ddbf4c12b8e6d194ea9，4run完整分母均终止：Apple B/C及Microsoft C为UNBOUND_NUMBER；Microsoft B下一次请求24986离线tokens在发送前被拒绝。本轮9真实发送、全部HTTP200，0Reviewer、0reviewed、0可发布报告；峰价估算USD0.0339297。累计11发送，含旧未知预留与确认usage峰价估算共USD0.0478143。旧pending及失败不改，不据此进入正式接入。

独立wire/引用展开/186块出现与372语义格子出现通过，4真实SEC HTML的128独立块DOM/hash匹配；拒绝稿还发现毛利额误译为毛利率，模型JSON合规不能代替金融语义。详见docs/implementation/financial-evidence-bc-live-results-20261103.md（路径从仓库根计）。

离线候选修复精确占位符、B重复检索和无损表格元数据共享；旧数值/期间守卫未放宽。12份角色重建最大23005tokens、独立完整投影解码一致；新4个独立子进程mock及同源阅读导出通过，真实修正版发送0。已冻结待批准对象docs/implementation/financial-evidence-bc-corrected-paid-approval-20261103-r1.md，pack358166fce7b047660688819303ef04a64945aa9a04cfed454fad627d03c9e902，新独立scope最多13发送/USD0.2521857，累计边界不增加。未签live模板拒绝和第14次新增发送拒绝均验证。阶段5质量/成本仍未通过，阶段6未启动，无生产操作或即时健康核查。


## 2026-11-03 具体问题修复完毕，最终r3对象等待批准

按用户“先修复再批准”，本轮0真实模型调用/0付费发送。程序生成并严格校验三基础数值模板，拒绝额外numeric_fact和限制/冲突中的裸数字；B所有角色校验实际完整语料并拒绝重复取证；容量按raw offline+128≤24000独立于wire门检查，失败先归档exact wire且不预留/发送；有限毛利额标签歧义触发返修门禁。

补齐此前遗漏的真实报告导出阻断：新reading.acceptance.3按每次发送前快照核对模型所见原文/数值，绑定SDK wire/aliases、最终Analyst稿和Reviewer父稿/返修链，显示中文scope和单位/期间/脚注上下文；mock改标签不能冒充live。旧V2保存reading/HTML/MD/ZIP字节重建一致；旧reading3生产未动、未重测健康。

23项host测试通过；12角色重建最高raw23231/+128=23359；最终4独立子进程mock与四格式导出通过，另4组合成live-mode journal仅验证导出绑定（非真实模型）。此前21项测试中2个fixture ledger字段缺失错误、r2完整mock构造FROZEN_INPUT_MISMATCH均保留，r3正确分开基础和候选prompt版本且不放宽冻结校验。

最终待批准hash55b92f38c2e346f4981607c0d0cfe337261312ca5af41a3f148b9431fbd6a168，scope evidence-current-mda-bc-corrected-20261103-r3，新13发送/USD0.2521857，累计24/USD0.30不增加，旧未知预留不清账。r1/r2不再是当前批准请求。详见docs/implementation/financial-evidence-specific-fixes-20261103.md及financial-evidence-bc-fixed-paid-approval-20261103-r3.md（路径从仓库根计）。真实质量仍待付费验证；阶段5未通过、阶段6/7未启动，无生产操作。


## 2026-11-03 r3已执行，四案来源scope合同失败；离线修复不改旧结果

用户批准hash55b92f38c2e346f4981607c0d0cfe337261312ca5af41a3f148b9431fbd6a168后，r3四案各Planner/Analyst两发送、全部HTTP200，但均INVALID_UNKNOWN_SCOPE，0/4reviewed、0Reviewer、0报告。本批8真实发送，usage峰价估算USD0.0320223；累计19发送，确认估算USD0.0677214，加原未知预留USD0.0121152为USD0.0798366。原累计24/USD0.30不增加，剩余5次/USD0.2201634；旧pending和失败留存，不自动重跑。

核对发现待核实程度与来源scope混用，以及问题比较窗口与原文适用期间混用。独立新编译器由程序绑定来源、数值和期间，原文和解释正文保留；一般风险和纯前瞻说明分别保存并必须进入后续复核。4原HTML/334独立DOM见证校验通过，8项主机离线回归通过，四份真实草稿生成未复核候选；这不是金融准确率或旧run通过。

初版Reviewer包的Microsoft B为31026离线tokens，超过24000，完整四案可执行对象尚未成立，容量失败保留。继续处理重复元数据并准备仅复核旧稿的独立操作；任何新版本付费执行须另有明确批准，不能冒称完整同版本B/C通过。阶段5未通过，阶段6/7未启动；无生产/Go/DB/Docker操作和即时健康检查。详见docs/implementation/financial-evidence-r3-paid-results-20261103.md（仓库根相对路径）。


## 2026-11-03 真实旧稿重编译后的四次独立复核包已冻结，未执行付费

为避免重复Planner/Analyst费用，仅复核四份已取得的真实草稿。来源/期间程序编译，原数值与保留正文不改；一般风险和未来预期完整交Reviewer。期间元数据共享后，四Reviewer精确输入17837/7404/23576/6622tokens，各另留128，最大23704<24000；独立解码368块出现/741语义格子逐字段一致。

可审阅对象docs/implementation/financial-evidence-recompiled-review-paid-approval-20261103-r1.md，pack cbcb527088c87bd7fc5ac6de081094a38a3c295ee7d277212b22130e84d8db35，独立scope evidence-recompiled-draft-review-20261103-r1，最多4新发送/USD0.12；累计最多23发送/USD0.1998366（含旧未知预留），原24/USD0.30不增加。238个文件绑定，新模板未签、无live回执/目录/真实Reviewer，执行等待新批准。

最终4独立子进程模拟Reviewer及父稿/账本/回收检查通过，重复批次5锚点未变化；未批准live拒绝。5项生命周期测试通过：返修终态、错模型不按旧价结算并保留pending、启动前取消零发送、真实睡眠子进程超时回收、scope日志损坏独立未知终态。审查前revise误记reviewed、模型身份遗漏及scope损坏无终态均修正。初次TEMP权限失败、fixture计数缺失及异常名断言失败保留为失败说明，未扩权限或弱化预算。旧r3 0/4不改；新模拟不代表真实复核、端到端B/C或金融准确率。

新增真实发送仍仅本轮r3八次、累计十九次；新包真实发送零。不套用旧完整执行链阅读合同、不发布报告，阶段5未通过、阶段6/7未启动，无生产操作。当前独立证据索引docs/evidence/financial-evidence-recompiled-review-ready-20261103.json链接前序r3结果202文件索引，历史保留。


## 2026-11-03 Reviewer-only预算已批准，但外发披露授权被自动审批阻断

用户批准 cbcb527088c87bd7fc5ac6de081094a38a3c295ee7d277212b22130e84d8db35 的4次/USD0.12，已创建原包匹配的live预算批准回执；执行前核对官方价格/模型标识前提未变。升级执行命令在CreateProcess前被自动审批拒绝，理由为可信用户内容未明确授权向具体外部目的地 https://api.deepseek.com/chat/completions 披露草稿和证据。未绕过、未重试；密钥加载器/执行器未运行，新调用0、新费用预留0，累计仍19次/USD0.0798366含旧未知预留。

独立no-dispatch-audit确认live scope不存在、238冻结文件hash匹配、四父案日志头及INVALID_UNKNOWN_SCOPE终态未改。未独立抓包，不把scope不存在单独当成网络流量证明。已备具体外发内容和目的地说明docs/implementation/financial-evidence-recompiled-review-disclosure-20261103.md，待用户补充明确披露授权；包/版本/载荷/预算不改，无生产操作。


## 2026-11-03 具体外发授权后已启动复核；TLS及网络认证拦截导致0/4完成

用户已明确授权四冻结请求发往api.deepseek.com/chat/completions，4次/USD0.12，补存披露回执后成功启动相同cbcb5270包。Apple B持久准入1次后TLS hostname mismatch，0HTTP/0模型回复；其余3案因scope pending未获准入。四worker回收，无重试。新增预留USD0.0240258保持pending，不当作退款或已确认收费；新增确认usage/费用0。累计保守准入20次，历史确认峰价估算USD0.0677214加两笔未知预留累计USD0.1038624，原24次/USD0.30不增加，保守剩余USD0.1961376。

无密钥/载荷诊断：3系统解析地址及公开DNS所得另一地址均严格TLS主机名失败；实际公开证书subject/SAN为net.szu.edu.cn。微软连通性测试被302到私有认证网关，支持当前网络认证/拦截判断，未确认具体设备配置。未关闭校验、未登录或改DNS/代理；诊断不计作模型调用。需要先在本机完成网络认证或切换可用网络，再做无密钥TLS检查；终态scope不重启、不自动备付费重试。

独立审计238冻结文件及4旧父案日志头不变。旧“零派发”审计是更早时点，保留但不冒称当前状态。具体结果docs/implementation/financial-evidence-recompiled-review-tls-results-20261103.md，证据索引docs/evidence/financial-evidence-recompiled-review-tls-results-20261103.json。研究质量仍未通过；无正式报告，无生产/Go/DB/Docker操作及即时健康检查。
