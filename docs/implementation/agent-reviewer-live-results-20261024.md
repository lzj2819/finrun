# 2.6 Reviewer 真实验收结果与 hash 绑定问题

本轮已按用户新批准完成真实验收：3 个 run、15 次发送预留，三市场均失败，无最终报告，未达到默认切换门槛。不是模型输出长度不足，也没有证据表明本次失败来自财务公式计算。直接阻断是 Reviewer 把 JSON Schema 的 hash 误填进审查合同 hash 字段，三次返修均未修正。

本文件是本轮结果与后续修改建议；不代表后续新协议、新提示词或额外真实额度已经实施或批准。此前默认切换授权继续保留，但不能把离线修改后的回复当成原真实流程成功。

## 1. 批准、固定输入和实际额度

- 批准：`docs/evidence/agent-a26-live-approved-20261024.json`；用户原答“批准本轮3个run／18次发送预留”。
- 目的地：`https://api.deepseek.com/chat/completions`，`deepseek-flash`。
- 最终 21 份样例：`docs/evidence/agent-a26-live-payload-review-20261024T114506Z-bcdb03.json`。
- 固定 Agent 镜像：`sha256:b96db8a7d71ad95fa46a488d5161a4359aeeafc6144d7fed30ea097911e2b714`。已审阅 Python 和提示词保持不变。
- 每 run 最多 6 发送、600 活动秒，输出上限 393216 tokens。旧 scope 未复用，零新增财务来源请求。
- 独立 scope `agent-a26-live-20261024` 实际 3 run、15 预留。失败计数，无退款，余 3 次不能用于第四 run。

原始运行证据目录：`artifacts/validation/agent-a26-live-20261024T121434Z-736c53/`。`manifest.json` 保持 `fail`、Go exit 1，不重写为通过。

## 2. 三市场结果

| 市场 | run | 发送组成 | 结果 | 计划不同指标 / 工具批 / 已编译原子结论 | 活动秒 |
| --- | --- | --- | --- | --- | --- |
| 沪深 | h_a35b0863aa711cd4bb4ee517d4e2cf5b | Planner 1、Analyst 1、Reviewer 3 | RESEARCH_NODE_ATTEMPT_LIMIT | 26 / 3 / 36 | 53.790524 |
| 港股 | h_d1d75b1bd8c1e0ad75855d4d9b330390 | Planner 1、Analyst 1、Reviewer 3 | RESEARCH_NODE_ATTEMPT_LIMIT | 27 / 4 / 36 | 55.631474 |
| 美股 | h_425d0a13b253f52ec3e59dbd289110da | Planner 1、Analyst 1、Reviewer 3 | RESEARCH_NODE_ATTEMPT_LIMIT | 48 / 5 / 55 | 70.843795 |

三个 Planner 与三个 Analyst 均首稿通过；24 个问题的所需事实均有合法分析选择，没有计划无解。各市场编译稿均 6 个 answered、2 个 partially_answered，局限仍明确记录。九份 Reviewer 均在准入检查被 `RESEARCH_REVIEW_CONTRACT_MISMATCH` 拒绝，没有进入已接受的 revise 或 pass，因此本轮不能证明真实返修停止策略或最终报告生成已经成功。

15 次供应商响应均 `finish_reason=stop`，最大完整请求 247054B，小于 512KiB，无截断。供应商返回 prompt 688035、completion 40027、total 728062 tokens；合计活动 180.265793 秒。token 数不是费用金额。

## 3. 明确根因与证据链

只读审计：`offline-audit-20261024T121827Z-528e32.json`。

1. 15 次请求均按固定源码和当时父节点状态重建，与 trace 的 input_hash 完全相同。发送端 `review_contract.catalog_hash` 与受信 provenance 中 `contract.schema_catalog_hash` 一致；校验端重建也得到相同值。没有发现两端合同 hash 生成不一致。
2. 模型返回的错误值全部能在实际发送数据定位：7 次等于 `/contract/schema_hash`，港股后两次等于 `/contract/effective_schema_hash`。不是随机错一个字符。输入同时包含多种 hash，而 Reviewer 提示词只说“填写 review_contract_hash”，没有给出明确复制路径；这是字段职责与提示设计缺陷。
3. 例如沪深正确值为 `d5a219637de336a92ed5febd53da594e072917bdd8bf340bed5dfef5765c4dbb`，模型三次返回 `1fe7c14890106019bea7c9c84a677db225325bd2e8851ca882912a82a755b472`，后者正是通用 Review JSON Schema hash。
4. 九次诊断只有错误码与 `/review_contract_hash` 路径，没有给出可信期望值、明确来源路径或候选约束。两个返修机会仍要求模型从多个 hash 猜选；港股只是改抄另一个 Schema hash。
5. 当前校验先检查绑定和两个 hash，发现不匹配就立即抛出异常，尚未生成 Reviewer 安全上稿。因此六次返修请求均没有 `previous_draft_view`。这是当前代码顺序的结果，不应误称 Go 丢失了已生成的上稿。
6. 主机和受控图的模型直接从程序合同填正确 hash，覆盖了错 hash 拒绝，却没有覆盖“把 schema_hash 当成 review_contract_hash，收到有限反馈后继续同错”的反馈驱动真实形态，因而离线通过未提前暴露这个可用性问题。

为排除单纯准入错误掩盖下一层合同错误，审计另构造九份**只读诊断衍生对象**：只替换 `/review_contract_hash` 为当前可信期望值，其余字段原样保留。九份其余合同检查均无剩余错误。所有衍生结果明确 `diagnostic_only=true`、`qualifies_for_release=false`，原回复、原 artifacts、预算及运行状态均未改变，没有发布报告。这能证明当前直接阻断点集中在 hash 字段，不能替代新的真实端到端验收，也不能证明财务判断一定全面正确。

## 4. 建议的具体修复

推荐把受信绑定与模型审查判断分开，避免继续让模型生成完整性元数据。

### 4.1 程序生成审查信封，模型只生成审查内容

定义新版严格 `ReviewSelection`，模型只返回逐目标 `decisions` 和异议；总体 status 可从 accept/repair/stop 确定性推导。`schema_version`、`binding`、`findings_hash`、`review_contract_hash` 由程序在接收端从该次已持久化模型 operation 对应的冻结父稿与目录生成，不从模型自由文本读取或猜修。

原模型响应必须独立保留，完整 Review、源 model_ref、源 operation/input_hash、父稿 hash 和目录 hash 分别记录，允许审计重建。新合同明确拒绝模型额外提交的绑定字段，避免“有错就静默覆盖”混淆责任。旧 2.6 原回复仍按旧合同拒绝，原失败绝不追认成功。

这不意味着取消绑定校验：Go 仍绑定 operation、attempt、snapshot、父工件和结果来源；固定 effect 重新构造并核验父稿/目录；恢复时必须使用原 operation 对应的父稿，不能把旧 Reviewer 内容包到新稿。禁止用“当前最新稿”代替派发时已冻结的稿。

### 4.2 将基础设施完整性错误与模型内容返修分开

父稿 hash、operation 身份或工具回执不一致，应明确停止并保留基础设施原因，不花下一次模型发送让模型修元数据。模型审查内容的目标、枚举、证据引用、异议和覆盖错误，才进入有限语义返修。沿用已批准次数、预算、unknown 与无变化停止政策，不新增仲裁 Agent。

如果只做过渡修复，至少新增唯一 `expected_review_contract_hash`、明确 `/review_contract/catalog_hash` 复制路径、动态 schema const、可信期望值反馈，以及“绑定/父稿已核实后，仅合同 hash 错误也能生成的安全内容上稿”。但这仍依赖模型抄长 hash，只适合作为备选，不建议再以此作为长期职责划分。

### 4.3 增加真正会因反馈而改变行为的验收

- 固化本轮 15 请求、九份原 Reviewer 回复、诊断和 hash 混淆路径，作为不可改写的失败基线。
- 新模型内容合同禁止携带绑定字段；过期 operation、错误父稿、跨 snapshot 回复、父稿更换后的恢复、未知结果不重发必须回归。
- 对缺目标、错误 comparability、无定位异议、无效 add_option、覆盖局限、重复目标分别做“正确反馈恢复 / 丢弃反馈失败”的成对图测试。
- 检查无变化返修在下一次付费 Reviewer 前停止；有效补选必须全部执行，不能因新信封而绕开旧政策。
- 继续验证长 ID、192 结论、200 审查目标、24KiB 安全上稿及 512KiB 请求，保留旧版本兼容和完整工件；限额不变。
- 固定新镜像后做 Go/PG、容器受控、报告确定性重建、网页检查，再审阅新载荷。额外真实 run 需要独立新批准，不能复用本轮余量。完整三市场真实通过后再执行已授权默认切换。

## 5. 本轮保护验证与开发失败

批准接线 Go build/vet/test 最终通过：`artifacts/validation/agent-a26-go-20261024T121025Z-529fda/result.json`。独立真实 PG：`i1-history-pg-20261024T121025Z-960a1e/manifest.json`，159 pass、14 明确 opt-in skip，临时 PG 删除。

首轮新验收代码版本替换将 `SHA256` 误写为 `SHA266`，导致 runtimeapp 测试编译失败；`agent-a26-go-20261024T120843Z-c0a050` 与 `i1-history-pg-20261024T120843Z-2923ac` 原失败保留。已定点纠正并重跑通过，发生在真实模型调用前，无额度消耗。固定 Python/提示词及 Agent 镜像未改。

## 6. 原服务、清理和默认流程

原服务保留检查：`docs/evidence/agent-a26-release-gate-20261024T121840Z-c4e41d.json`。同三容器、镜像、数据库/报告卷及 mock 配置；网页健康、lzj 沿用身份 A 登录正常；三份旧真实报告与 2026-10-21 原 report 对象全量相同；零启用订阅、未完成检查和排队任务。没有迁移或改写订阅基准。

本轮独立验收 PG 已停止，账本卷及忽略的私有配置保留；setup、Worker/工具容器和网络清理完成。默认未切换，原因是质量门槛失败。默认切换授权仍有效，无需再次申请该权限；下一版真实验收额度则需要独立批准。
