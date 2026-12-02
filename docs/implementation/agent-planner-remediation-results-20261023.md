# Planner 修正版 2.4 实施与验证结果

日期：2026-10-23。范围：用户批准详细方案的代码、离线及隔离集成验收；真实模型与正式默认切换未执行。本文件记录修正版，原 2.3 真实失败结果保留。

## 最终行为

Planner 从当前冻结目录选择完整期间指标引用。新的 FinancialMetricRef 不影响通用证据引用；请求 schema 包含当前快照 312 项合法引用 enum，程序继续检查实际成员关系。日期只能复制实际报告期间，裸指标名不补最新期、不自动扩全期。unknown 是可选择的数据状态，仍只能产生有依据的局限。

工具输入明确 supported_topics 和 supported_metric_ids；研究目标、主题与工具能力分开。原生计划预检在结构可读时同轮收集多个独立问题，引用不合法时将依赖检查标记为 blocked；全部通过后才能生成严格计划和保持完整并集的工具批次。停止条件、重复引用/ID、工具范围及目标可回答性继续核验。

纠错反馈返回精确 JSON Pointer、有限错误码、可信候选、选项总量与截断状态。工具范围/主题问题的候选是工具名，因此 path 指向 tool 字段，并用 related_path 标明关联问题字段。不能提示模型把工具名填入指标字段。

模型只接收最多 32 项、16 KiB 内的反馈，完整报告仍保留。issue_counts 显示所有错误类别，即使某类位于当前页之外。六份原回复还都缺少原本必需的 remaining_budget_insufficient，现明确在提示和反馈中说明；这是既有条件的补齐，没有新增预算政策。

返修请求带上一稿的安全结构视图、draft_hash、快照绑定和实际 source_model_ref。仅保留合法枚举、目录引用、程序位置及识别出的合法指标种类，非法值和任意模型 ID 不回显。重复或未知的问题链接标记 unresolved，不自动归给某个问题。上稿投影经独立封闭合同和当前目录再次检查；无法解析的原回复仍只给安全结构诊断，不猜测恢复。

正常完整流程仍为 Planner→固定工具→Analyst→Reviewer→程序报告，受控正常三发送、带 Planner 引用修正四发送、含计划修正和 Reviewer 返修六发送。保留全部逐期 M2/TTM 附表、原子事实、主题、覆盖、逐项审查及四条确定性规则。

## 版本与主要文件

- python/finrun_agent/research_v24/：原生 validation、严格/诊断合同、动态 schema、反馈和上稿、图与报告；独立提示词 research-v2.4。
- contracts/fixtures/research-2.4-planner-regressions.json：三市场冻结数据、六份原始响应、首次/返修请求、源工件哈希；每份请求与旧 trace.input_hash 一致。原文未改成成功样例。
- contracts/schemas/research-node-2.4、research-effect-request-2.4、research-plan-repair-context-2.4、research-validation-2.4；contracts/research-errors-2.4.json。
- Go runtime/Worker/sandbox/checkpoint/trace 和报告读取新增 2.4，protocol 10；前端复用结构化报告渲染并显示新错误码。
- tests/python/test_research_planner*.py；Go 新版准入、账本大回调、错误传播、检查点和报告绑定测试。
- ADR0013 记录本次合同与返修决定。

FINRUN_RESEARCH_V24_ENABLED 默认关闭，真实 2.4 派发仍明确拒绝，不能借已有 2.3 批准使用旧账本。已受验 2.3 的 Python/提示词、镜像与原失败工件不变。原数据/公式/财年、币种、unknown、金融企业仅展示、禁止假设，以及 Go 六发送/600 秒和节点次数不变；未引入多 Agent 框架或新依赖。

## 验证及证据

最终源码、镜像及证据路径在交付前由 scripts/audit_research24_delivery.py 核对；下列结果须与最终交付索引一起阅读。

| 检查 | 结果及边界 |
| --- | --- |
| 主机离线回归 | 256 tests，零 fail/error/skip；旧回归 220＋修正版 36，含 17 合同、8 图、11 Planner 纠错/安全用例 |
| 原始六回复重放 | 143 引用格式、7 工具主题、2 工具指标范围、6 停止条件错误均定位；原 2.3 仍以原码拒绝 |
| 反馈驱动全图 | 有正确路径、合法候选、上稿及源工件时四发送完成报告；故障适配丢失反馈时两发送失败，不假通过 |
| 安全与恢复 | 未知值/ID不回显，上稿额外字段/错快照/伪指标拒绝；返修上下文暂停恢复保留；未知结果不重发、取消和节点上限覆盖 |
| Go 全包 build/vet/test | 通过；实际 PostgreSQL 和容器另外验证，未配置的 opt-in skip 不算真实执行 |
| 独立真实 PostgreSQL | 144 pass、零 fail、9 明确 opt-in skip；临时数据库清理成功 |
| 锁定 Linux | 200 tests，零 fail/error/skip；开发用 jsonschema 检查按既有方式在主机执行并明确登记排除项 |
| 真实 Go/Worker/工具/PG，受控模型 | CN 暂停恢复、HK、US、CN 未知结果、CN 取消五场景通过；容器/网络清理 |
| 容量 | 13 场景，覆盖三市场原范围及 96 事实/192 结论/200 目标；首次与返修 Planner、Analyst/Reviewer/返修、效应及完整报告均测量，不提高既有容量 |
| 网页 | 六个离线场景通过；八主题、中性待核实、手机无横向溢出、未审查文本过滤、HTML惰性、旧 2.2 兼容；截图已目检 |

主机使用项目 CPython/Pydantic 环境；Linux 使用锁定依赖，非旧 Anaconda 环境。上稿/反馈 JSON Schema 还在最终交付审计中独立核验原始六回复生成的全部诊断对象。schema 通过不是实际研究质量证明。

最终固定镜像为 `sha256:ceb63eef5c80b5a97718c3f9f40cdc69002cd7908a43c4ee5bc2778bb119ce02`。工件定位：

- 主机：artifacts/validation/agent-a24-20261023T090553Z-57fcff/manifest.json。
- 镜像构建：artifacts/validation/history-agent-image-20261023T090603Z.json。
- Linux 及真实容器：artifacts/validation/agent-a1-acceptance-20261023T090856Z-b97078/manifest.json。
- Go：artifacts/validation/agent-a24-go-20261023T085624Z-d5d965/result.json。
- PG：artifacts/validation/i1-history-pg-20261023T085624Z-63236c/manifest.json。
- 容量：docs/evidence/agent-a24-capacity-20261023T090610Z-d02f89.json。
- 浏览器：artifacts/validation/agent-a24-browser-20261023T0900/manifest.json；最终编译报告 fixture 与受浏览器验证的 fixture 字节哈希完全一致，JS/CSS 源码未变。
- 最终 21 份具体载荷：docs/evidence/agent-a24-live-payload-review-20261023T090856Z-307f2c.json。

13 场景中首次 Planner 请求最大 50214 bytes，Planner 返修最大 70731，Reviewer 最大 356354，完整候选输出最大 818499。原 2.3 镜像记录的 86 项 Python/提示词源码哈希全部不变。

容量为项目 canonical JSON UTF-8 字节，不是 HTTP 传输大小或实际 token/费用。保持请求 512 KiB、响应 2 MiB、效应 16/32 MiB、输出 393216 tokens；内部上限 96/192/200/8 不增。较高输出上限不保证真实模型成功或时限内完成。

## 保留的中间问题

初期共享 schema 尚未生成时有三个开发检查缺文件，生成后通过。Go 接入中发现新工具注册语法、检查点参数和报告读版本漏接，修正后 Go 全包和数据库验证通过；没有修改旧 Python 或财务函数绕过检查。

首轮主机 manifest agent-a24-20261023T085117Z-b4fed7 保留新增测试独立导入 finrun_agent 失败。补齐与仓库其它测试一致的 sys.path 后重跑；当时另一轮尚未完成的冗余主机检查已停止，保留 agent-a24-20261023T085644Z-97990f 中间证据。未增大测试看门狗或生产活动时限。

中间的通过记录和镜像也保留。最后审阅把工具候选定位到正确 tool 字段、加入关联字段并避免重复 ID 的投影猜测后，重新冻结源码并验证，最终交付只绑定最后的受验镜像。不得将中间镜像/旧载荷审阅混作最终批准对象。

## 真实验收与发布边界

最终 21 份具体发送样例包括当前快照 enum/能力、结构化选择、编译稿、逐项审查、安全上稿和具体反馈；均为冻结真实数据上的合成选择/审查，不是新供应商输出。没有凭据、数据库 DSN、新财务来源或原始网页/PDF。

本轮零真实模型、零新财务来源请求；正式入口、报告及监测基准未切换。此前 2.3 的三个 run 已耗尽，剩余十二次发送上限不授权第四个 run。新真实验收需另行批准并绑定新的独立 scope；拟仍最多三 run/十八次发送预留，每 run 六次/600 秒、失败计数、不退款。不能因代码实施获批而自动派发。

后续必须核对三市场完整最终报告的真实目标覆盖、期间、原值、unknown、比较和独立审查，而不只检查 JSON。通过后再评估正式研究及监测切换，双 Agent 实验继续后置。
