# 2026-11-03 具体问题修复与独立审查记录

用户要求“修复一下具体的问题，然后再批准”。本轮只开发、离线验证与封包；0联网模型调用、0付费发送，没有读取现有模型密钥或操作生产。前一真实批次4run/0通过保持原结果，不把本轮mock补算为真实成功。

## 已落实的修复

| 问题 | 程序行为 | 验证 |
| --- | --- | --- |
| 模型直接写金额/百分比/年份 | 程序按已有三领域两期事实及既有同比生成完整numeric_claim_templates；模型必须保留文字、IDs、期间、scope。只允许这三条numeric_fact；重要说明中的裸数字也拒绝。解释/综合/unknown保持自由中文和引用 | 实际manifest的六个事实/三个计算经原validator与display_number渲染；改文字、换ID/期间、增加numeric_fact、限制说明夹数字均拒绝；保存的原失败回复仍拒绝，不事后替换改写 |
| B已读全文却重复取证 | 每个角色发送前要求完整allowed集合已经实际准备且catalog精确一致；所有角色收到complete状态。Planner非空操作、Analyst补查及底层重复execute均拒绝；C沿用受限取证 | 未准备、恢复路径和执行前拒绝；C操作仍进入原取证路径；四个完整独立子进程mock通过 |
| 字节正常但tokens超限 | 保留无损共享表格默认元数据，正文、表头、单位、脚注及原语义不裁剪。字节与离线tokens各自检查，另加128tokens保守本地余量，实际usage仍须低于24000 | 最终12角色重建最高23231 raw/+128=23359；实际新包4mock最高22924 raw/+128=23052。容量失败在Scope.reserve/transport前保存exact wire、完整测量、原请求/投影/alias并标transmitted=false |
| 毛利额误叫毛利率 | 仅对明确金额来源和中文率标签形成有限歧义标记，交Reviewer返修；未解决的flag不能pass。纠正词语或缩小到匹配引用后可清除 | 保存实际失败模式的定点测试；同时验证mixed来源不猜测，不宣称覆盖全部金融翻译错误 |
| 真实报告无法导出 | 新reading.acceptance.3独立合同/模块及导出器支持已绑定真实run；原V2 mock-only合同和代码不改。最终稿/审核必须来自实际Analyst/Reviewer回复，引用必须对应实际发送时的冻结原文 | 每nonce重建发送前检索快照；facts/calculations/documents/frozen/version、SDK wire/原投影/aliases、provider reply、Reviewer父稿及返修顺序逐项绑定；取消、替换稿、伪pass、假引用、改变模型所见数字/原文均拒绝 |
| 网页范围及标识缺失 | HTML和Markdown都显示中文scope；真实/模拟说明按实际来源区分；reading.json保留完整表格/单位/期间/脚注上下文，已知/unknown不混同 | HTML/MD/ZIP同一reading对象；上下文脚本注入仅作转义文本；旧保存V2 reading.json、HTML、MD、ZIP逐字节重建一致 |

程序生成的是原有营业收入、归母净利润、经营现金流及既有同比的表达模板，没有新财务定义、算子、来源、模型节点或额度。因无法确认资料而停止时保留明确错误，不补造数值。有限术语标记不等于语义判真；这些改动不能替代真实研究质量验收。

## 最终验证层级

- 23项主机定点单测通过，0失败/错误/跳过；覆盖模板、B/C边界、来源歧义、同源导出和篡改行为。
- 12份角色请求离线容量与完整无损解码通过；含真实旧Planner问题的重建只证明该载荷容量，不证明未来所有回复都能容纳。
- 最终冻结r3包四个真实独立子进程mock全部reviewed，各3次模拟发送，共12次；四套reading v3/HTML/Markdown/ZIP及Schema通过。主代理另对12份mock请求独立还原共享元数据，完整投影一致、wire/alias相符。
- 四组新r3 mock记录在临时根目录合成为live-mode journal/provider fixtures，真实模式导出分支及逐发送前快照绑定测试通过。它们明确是合成离线测试，不是真实DeepSeek成功报告，没有计入真实发送、tokens或费用。合成目录测试后清理，永久只保留明确标注的测试结果；持久HTML均是mock样稿。
- 无Go/PostgreSQL/Docker集成、生产即时健康或部署验证；旧reading3生产服务未操作，不能据历史发布记录断言其当前健康。

## 失败与复核保留

主代理新增v3后，由Terra/high只读审查发现最终稿/Reviewer回复链、aliases/SDK请求、模型所见原文/事实、HTML scope及模拟措辞等缺口；逐项修复并加入负例。最后一次来源复核确认每nonce对应唯一发送前快照，未发现该缺口的新阻断。

首次21项扩充测试中2项错误来自合成scope fixture缺少tools等完整ledger字段，保留unittest-final-result.json及完整输出；补齐fixture后23项通过，未放宽RunStore守卫。一次格式化工具命令语法错误未改动文件，随后更正。

第一次冻结r2（7ad5975b7f995dc81722dfb817786863a812e0d97f2c0e4770d8e21077b4dcb1）完整mock均在构造时FROZEN_INPUT_MISMATCH，模拟发送也为0：新增prompt版本误覆盖基础prompt版本。保留全部失败包、日志和终态；没有修改旧包、重置计数或删除失败。另建r3保留基础版本financial-evidence-prompts.4，并单独绑定candidate_prompt_version与候选版本；仍执行原基础冻结校验。r1及r2均不再作为当前批准请求。

## 当前可审阅对象与未完成项

最终r3 pack SHA256：55b92f38c2e346f4981607c0d0cfe337261312ca5af41a3f148b9431fbd6a168。

新scope evidence-current-mda-bc-corrected-20261103-r3，最多13新增发送、USD0.2521857。过去11发送、已确认usage峰价估算USD0.0356991及原未知预留USD0.0121152仍原样保留；累计上限不增加。程序还核对并冻结先前scope锚点及诊断费用记录，变化时拒绝准入。新live模板approved=false，live scope不存在。

修正版实际DeepSeek行为、中文解释支持程度、因果强度、遗漏与总成本尚未验证，仍须在批准后按新版本检验；四个三发送基础路径加一次额外补查/返修不保证全部成功。阶段5仍未通过，阶段6不启动，监测仍为独立后续。具体批准对象见 financial-evidence-bc-fixed-paid-approval-20261103-r3.md。

证据：artifacts/validation/financial-evidence-specific-fixes-20261103-r1、financial-evidence-specific-fixes-integration-20261103-r1；最终包artifacts/validation/financial-evidence-bc-corrected-approval-20261103-r3；完整mock journal位于artifacts/acceptance/evidence-current-mda-bc-corrected-20261103-r3-mock。

本轮独立证据索引：docs/evidence/financial-evidence-specific-fixes-20261103.json。
