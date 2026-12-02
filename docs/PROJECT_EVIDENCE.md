# 项目贡献、故障案例与表述边界

> 当前生产为 3.1 四角色（Planner / Analyst / Reviewer / Interpreter），history research 每 run 最多 7 次发送、15 分钟活动预算；见 [ADR-0033](adr/0033-interpretation-layer.md)。本文件中的 S7、2.8 和 reading3 案例按各自历史版本理解，原始工件已按 [归档说明](ARCHIVE.md) 保存。

## 可归属的实现

本项目实现 Go 任务/预算/operation 与容器协调、内容寻址工件、身份与报告访问隔离、冻结版本恢复和显式关联重试、模型结构化合同与程序校验、财务口径适配、审查上下文绑定及同源阅读导出。第三方能力包括 Moby Docker SDK、LangGraph 与 PostgreSQL checkpointer、AsyncOpenAI 客户端及 AKShare / EdgarTools 数据接口；不将这些上游能力声称为自主研发。

实际归属及许可见 [第三方声明](../THIRD_PARTY_NOTICES.md) 和 [逐功能复用](OPEN_SOURCE_REUSE.md)。没有 Git 元数据，不能证明历史提交作者或虚构提交记录。

## 可讲清楚的故障

| 事件 | 观察与处理 | 证据 |
| --- | --- | --- |
| 模型抄写审查 hash 出错 | 改为 Reviewer 只选择 decisions；Go 持久保存派发上下文，程序生成并验证父稿/身份/hash | [ADR0016](adr/0016-program-owned-review-envelope.md) |
| 数据库升级缺表 | version9 跳过旧基础 DDL 后缺派发表；先回滚，再以独立 version10 迁移和旧行不变/幂等检查修复 | [真实2.7结果](implementation/agent-envelope-live-results-20261025.md) |
| 2.8 真实门控遗漏 | 三 run 在 model_begin 被硬拒绝，0 发送；补 live-mode SDK 本地替身全链路，原失败不追认成功 | [2.8真实结果](implementation/report-reader-live-release-summary-20261026.md) |
| Planner 返修仍失败 | 恢复轮 CN 4发送成功，HK/US 各2发送失败；工具不兼容后返修超4组，未放宽限制或自动替模型选工具 | [原失败与边界](implementation/report-reader-live-release-summary-20261026.md) |
| 验收清理超时 | 新reading3首轮实际Linux/五mock流程已过，但清理异常使整体失败；保留原日志、核查自有资源并修runner落盘 | [reading3实施记录](implementation/reading3-integration-execution-20261026.md) |

## 可以使用的简历句子

“实现 Go + Python/LangGraph 财报研究运行系统，以持久化任务、累计模型预算、冻结输入与 Docker 生命周期管理支持暂停恢复；采用结构化模型选择、程序财务编译和审查上下文绑定，生成可追踪报告及同源网页/Markdown/ZIP。”

“基于固定三市场冻结样本构建可复现端到端冒烟评测，分别记录成功/失败、发送预留、确认回复、活动时间、tokens 和校验拒绝类型；保留失败、返修和回滚证据。”

reading3 在当时已完成三市场真实固定样本验收并上线，[切换与后验](implementation/reading3-release-results-20261026.md)均通过；当前生产已继续演进到 3.1，不能将旧批次称为当前版本验证。可以按此限定范围描述。不能写“金融分析准确率100%”“降低成本X%”“高并发生产级”“严格AB证明提升”，也不能把测试项数相加成独立样本数。单机项目、固定小样本和未计时阅读目标应能主动说明。


## 2026-11-03 真实B/C失败与离线修正

真实批次完整分母4、0通过、9发送；保持失败/未知预留，未接入生产。记录见 [B/C真实验收](implementation/financial-evidence-bc-live-results-20261103.md)。[下一修正版批准对象](implementation/financial-evidence-bc-corrected-paid-approval-20261103-r1.md)仅离线/模拟验证，未获真实模型授权。不可当作研究准确率或生产运行证明。


## 2026-11-03 具体修复与最终r3待批准对象

[修复、独立审查及失败留证](implementation/financial-evidence-specific-fixes-20261103.md)；[最终r3批准对象](implementation/financial-evidence-bc-fixed-paid-approval-20261103-r3.md)。本轮无真实模型/生产调用，mock和合成来源测试不能当作金融准确率。此前r1/r2对象保留并被取代，旧未知预留仍在原scope。

本轮独立证据索引：docs/evidence/financial-evidence-specific-fixes-20261103.json。


2026-11-03 r3批准后真实八发送结果及来源元数据离线修复见 [r3真实执行结果](implementation/financial-evidence-r3-paid-results-20261103.md)。真实0/4通过，未开展正式接入；新证据索引将另立，旧索引不覆盖。

本批独立证据索引：[r3真实结果与离线来源修复](evidence/financial-evidence-r3-paid-results-20261103.json)，202个文件hash，链接上一份索引保留历史。后续复核候选另行冻结。


2026-11-03 新的待授权Reviewer-only对象：[批准范围](implementation/financial-evidence-recompiled-review-paid-approval-20261103-r1.md)；[独立证据索引](evidence/financial-evidence-recompiled-review-ready-20261103.json)。仅旧真实草稿+程序重编译+模拟复核，新增真实Reviewer为零，不覆盖r3的0/4结果。


2026-11-03 Reviewer-only预算批准后的外发阻断：[目的地与内容说明](implementation/financial-evidence-recompiled-review-disclosure-20261103.md)；[独立索引](evidence/financial-evidence-recompiled-review-dispatch-blocked-20261103.json)。执行器尚未启动，新模型调用为零，原预算批准回执保留。


2026-11-03 具体外发授权后网络认证/TLS失败：[执行结果](implementation/financial-evidence-recompiled-review-tls-results-20261103.md)；[独立证据索引](evidence/financial-evidence-recompiled-review-tls-results-20261103.json)。0/4复核完成，1新增准入保留pending，旧账本和报告不改。
