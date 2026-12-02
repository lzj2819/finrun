# A1 真实模型验收结果：未通过

日期：2026-10-23（Asia/Shanghai）。用户已明确批准审阅清单所述3个run／18次发送预留。批准记录 `docs/evidence/agent-a1-live-approved-20261023.json`，独立scope `agent-a1-live-20261023`，目的地 `https://api.deepseek.com/chat/completions`、模型 `deepseek-flash`。既有history-live-20261020账本未复用。

## 结果与额度

| 市场 | 程序终态 | 发送预留 | 累计活动秒 | 结论 |
| --- | --- | ---: | ---: | --- |
| 沪深／贵州茅台 | succeeded，隔离验收库发布v2报告 | 4 | 48.35 | 程序/引用检查通过，但离线发现口径解释错误，语义不通过 |
| 港股／腾讯 | failed，无报告发布 | 4 | 51.12 | Planner修正耗用一次，Reviewer要求重做时已不足以完成Analyst→Reviewer→Writer，按6次上限停止 |
| 美股／Apple | failed，无报告发布 | 3 | 32.69 | 三次Planner均未通过关系约束，修正额度用尽停止 |

本轮3个run名额已全部使用，共11次预留；未用的7次发送上限不授权第4个run。没有另建run、退款、重置或绕过失败终态重跑。供应商返回用量合计260,860 tokens（prompt 241,712，completion 19,148），这是返回的用量值，不是金额或账单确认。

原始执行记录：`artifacts/validation/agent-a1-live-20261023T042649Z-3455ef/manifest.json`，Go验收exit1保留，不能改成通过。分市场detail和沪深JSON/Markdown保留在同目录；运行所用固定镜像仍为先前通过mock的 `sha256:b32f00d26ed0e02663f30275fe51e223fbdf94ac8c4707f0e3d50c5f5b8eb83c`。汇总 `docs/evidence/agent-a1-live-outcomes-20261023.json`。

## 发现的具体问题

1. 美股Planner首轮出现 `RESEARCH_TOOL_PERIOD_MISMATCH`；后两轮出现 `RESEARCH_TOOL_UNPLANNED_METRIC`，即工具指标不属于该意图所绑定问题的指标集合。港股Planner首轮也有unplanned metric，第二轮通过。固定程序正确拒绝，但原流程把所有错误合并为 `RESEARCH_NODE_REJECTED`，模型缺少具体修正原因。
2. 港股Reviewer实际提出5项修正，涉及解释范围、局限、期间/缺失原因和问题措辞。此时已有Planner修正消耗一次，按已批准预算无法再完成重分析、重审查和Writer；没有增加发送以换取报告。Reviewer的每项意见仍需证据核对，不能因为它提出意见就认定全都正确。
3. 沪深解释 `i_cash_relation` 把现金流利润覆盖和差额称为由TTM经营现金流/合并净利润派生。原程序实际使用所选期间的原始累计字段；例中现金流覆盖的interval明确是当年H1 YTD，TTM则另需上年FY、当年YTD与上年同阶段YTD。引用和数值正确，不能证明这条自由文本公式解释正确。Reviewer却返回pass，说明语义审查存在漏检。

离线诊断 `artifacts/validation/agent-a1-live-20261023T042649Z-3455ef/offline-node-diagnostics.json`；已确认语义缺陷与公式/依赖证据写入 `docs/evidence/agent-a1-live-semantic-review-20261023.json`。这不是全部解释逐句审计；已确认一项缺陷足以判定语义验收未通过。沪深原报告及其发布证据未改写，但它仅属于隔离验收，不应作为已获语义认可的产品报告使用。

## 本轮已修复与尚未解决

已离线修复错误码反馈丢失：固定校验器只允许有限的程序自有安全错误码，图把它传到下一次修正请求；其他异常继续使用通用拒绝码。不返回Pydantic原始错误、模型正文或敏感字段，不放宽数值、引用、期间或预算约束。新增Planner指标/期间错误码回归，并验证图请求实际带有具体schema错误码。

该修复不意味着已解决全部Planner失败，更不等于已解决TTM口径解释或Reviewer漏检。改进版代码只做离线/合成mock验证，没有在失败的真实run上重新发送，也不以旧模型结果证明新版本通过。

修复后主机 `artifacts/validation/agent-a1-20261023T043439Z-96998f/manifest.json` 154项通过；新固定镜像 `sha256:3f2854aa252284397e8556f0e7abfffa703c5a4ef5a3ab3cf6eac52d76c9dc20` 的 `artifacts/validation/agent-a1-acceptance-20261023T043950Z-2faaf8/manifest.json` 101项Linux运行测试、5个真实容器mock场景通过，临时资源已清理。新镜像不是本轮真实模型使用的旧镜像，不混用证据。最终普通Go build/vet/test均exit0，日志 `artifacts/validation/agent-a1-live-go-20261023T043833Z-d4f6f4`。汇总与hash校验 `docs/evidence/agent-engineering-a1-live-delivery-20261023T044230Z-450170.json`。

下一步应优先加强解释与公式/期间依赖的结构化绑定、Planner约束提示及修正定位，再做新的独立真实验收。它们仍需明确版本化并保留既有证据。第7步双专业Agent收益实验及第8步默认入口切换尚未执行，不能用本轮结果声称已具备默认上线条件。

## 预算与数据保全

新增Go独立批准绑定及稳定请求键、专用PG保留卷；同scope每市场只能绑定一个run，重启不重置累计发送。普通测试未携带模型密钥，live测试只有显式标记才运行。新scope/批准绑定的临时真实PG回归在 `i1-history-pg-20261023T042455Z-7a2cec` 通过119项，另2项需独立启用的容器/live测试跳过明确列出。初次测试脚本因把这两项预期skip当失败而标红，原记录保留，测试本身无fail。

live运行结束后，独立Worker/工具和临时读取容器已清理，PG已停止并保留账本卷、忽略目录中的私有配置及工件；临时网络删除。未启动或修改8080正式服务、正式数据库、旧报告和监测基准，没有重新请求财务来源。API密钥只通过私有环境与临时Worker bootstrap交给既有SDK，未写入审阅JSON、提示词或公开证据。

回归阶段定位并修复隔离PG就绪检测竞态：Unix socket可能命中初始化临时服务器，随后它关闭导致psql报“database system is shutting down”；检查改为TCP127.0.0.1，避免误判初始化服务。该修复只影响验证脚本，旧失败证据保留。
