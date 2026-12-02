# Analyst修正版2.5实施与离线验收结果

已按用户批准的五项修正建议完成独立2.5版。模型改为选择“针对具体研究问题已核验的结论编号”；程序从实际选择推导问题关联、覆盖状态、未解决事实与正文。遗漏继续拒绝，不把未分析冒充数据不足。增加逐问题覆盖账本、精确选项反馈、安全上稿及实际依赖反馈的完整图测试。

本轮不调用真实模型、不请求新财务来源，原默认流程和订阅基准不变。既有默认切换授权保留；真实完整质量通过后执行。2.4的三个run已耗尽，剩六次发送上限不能用于第四个run；新版真实验收仍需具体载荷、新的独立额度批准。

## 具体修改

1. `research_v25/catalog.py` 按原 `eligible(scope, goal)` 生成有绑定的 `option_id`，包含question/scope/predicate/facts及覆盖作用；过滤不能回答本题的范围。Analyst只填写statement_id/option_id及最多八个主题；首次和返修schema均包含当前目录选项enum，不改变原公式、范围或unknown规则。
2. `compiler.py` 只编译模型明确选择的合法项。主题问题关系、逐题statement_ids、状态/未解决事实/原因由程序导出，避免重复手写关系。各题单独证明必需事实的完整覆盖；其它题的结论不能掩盖本题遗漏。没有覆盖完整证明就不产生CompiledFindings，也不进入Reviewer或最终报告。
3. 新增精确选项错误及完整逐题required/analysed/blocked/missing账本。错误指向实际option_id字段，并给有限合法候选、关联目录和截断计数；模型反馈整体最多16KiB/32条，完整诊断保留。范围合法但不回答目标的组合直接不在可选目录中，不能靠盲改谓词绕过。
4. Analyst安全上稿仅含当前目录合法编号或null、白名单枚举和程序位置，绑定快照/计划/目录/原稿及源模型工件。待核实问题投影为question_index，避免重复长模型编号；192项合法选择加64条待核实项目仍完整保留在24KiB内。任意ID、未知选项和额外文本不回显；超出全局结论上限保留原回复及完整诊断，明确上稿容量阻断，不静默截掉结论。
5. Planner/Analyst/Reviewer分别说明返修输出对象；修正上下文经过检查点保存、恢复、接受后清除。保留Reviewer逐项同稿独立审查、JSON/Markdown确定性编译、完整逐期M2/TTM附表及四条确定性规则。

独立版本为research_v25/research-nodes.2.5/research-effect.2.5/history-report.2.5，Worker protocol11。Go准入、版本固定、工具注册、模型账本容量、检查点读取、报告绑定、追踪和网页兼容均已接通。`FINRUN_RESEARCH_V25_ENABLED`默认关闭，未获新版独立批准时live明确拒绝。旧版本包/提示词、报告及失败不改。

维持96事实、192结论、200审查目标、八主题、请求512KiB、响应2MiB、效应16/32MiB和输出393216tokens。Go六次发送/600活动秒，Planner最多两次、Analyst/Reviewer各三次，共享修正上限、未知结果不重发均不变；无新框架/依赖/指标/数据源。

## 回归证据与边界

| 检查 | 结果 |
| --- | --- |
| 主机完整回归 | 282 tests、零fail/error/skip；旧256＋新增26 |
| 共享合同补充回归 | 54项通过，覆盖最后两个schema阻断枚举及新增断言；这些是重复检查，不与282累加 |
| 原始真实失败保留 | 三计划/冻结输入、九份原回复、十二请求哈希已固化；九原回复在原2.4继续拒绝，154处错误目标组合均不在2.5合法选项中 |
| 反馈驱动完整图 | 正确反馈＋安全上稿四发送完成；模拟丢失反馈四发送失败，无报告，不把固定Mock恢复当作证明 |
| 恢复/安全 | Analyst返修暂停恢复保留原稿及原快照；未知结果不重发、已完成回调复用、取消、六发送及节点次数、跨绑定/未知选项/恶意额外字段/编译稿篡改均覆盖 |
| Go全包 | build/vet/test通过；普通测试中的PG/Docker显式opt-in与实际执行分开记录 |
| 独立真实PG | 151 pass、零fail、11明确opt-in skip；临时PG清理 |
| 锁定Linux镜像 | 224 tests、零fail/error/skip；开发用jsonschema检查在主机执行并明确记录排除项 |
| 真实Go/Worker/工具/PG，受控模型 | CN暂停恢复、HK、US、CN未知结果、CN取消五场景通过；容器/网络清理 |
| 容量 | 17场景通过，包含原广范围、三份2.4真实计划、192结论/200审查、长ID/64待核实问题和实际Analyst语义返修 |
| 网页 | 六个离线场景通过，八主题/中性待核实、手机无横向溢出、未审查文本过滤、HTML惰性、旧2.2兼容；截图已目检，零请求/异常 |

固定最终镜像：`sha256:b1563d5c059194a31a24c47eebcbc4abf08863f1cb137e609bbf1f8892245e84`。

- 主机：`artifacts/validation/agent-a25-20261024T075156Z-4864b2/manifest.json`。
- 合同补充：`artifacts/validation/agent-a25-contract-followup-20261024T080158Z-5bb131/manifest.json`。
- 镜像：`artifacts/validation/history-agent-image-20261024T075019Z.json`。
- Linux及实际容器：`artifacts/validation/agent-a1-acceptance-20261024T075137Z-cdbffb/manifest.json`。
- Go：`artifacts/validation/agent-a25-go-20261024T074251Z-b49d68/result.json`。
- PG：`artifacts/validation/i1-history-pg-20261024T074455Z-2ff2a4/manifest.json`。
- 容量：`docs/evidence/agent-a25-capacity-20261024T075224Z-a47ffa.json`。
- 网页：`artifacts/validation/agent-a25-browser-20261024T075238Z/manifest.json`；受验fixture与最终`agent-a25-ui-fixture-a0927503/fixture.json`字节相同。
- 回归数据：`contracts/fixtures/research-2.5-analyst-regressions.json`。
- 决策：ADR0014，`docs/adr/0014-question-bound-analyst-options.md`。

最大的首次Planner请求50243B、Planner返修71339B、Analyst首次163918B、Analyst返修188840B、Reviewer358007B、Reviewer后分析返修208306B；候选完整输出828439B。Analyst安全上稿最大22157B、反馈最大16161B。均为canonical JSON字节，不是实际供应商token/费用；输出上限不代表实际用量或成功保证。

## 保留的中间问题

初步合同检查发现返修上下文解析局部变量覆盖模型名称、诊断schema缺analysis stage/新错误计数枚举，另有测试Port前缀漏换，均定点修复。首轮完整主机`agent-a25-20261024T074251Z-f355ce`保留新repair-context schema缺$id引起的旧全局schema加载失败；补齐后新轮282项通过，不覆盖旧记录。

最初上稿在长编号＋192项合法选项＋64待核实边界超24KiB，后改为程序question_index并新增边界检查。早期镜像`history-agent-image-20261024T074707Z`的四项源码随后变化，保留为中间产物，不作为最终镜像。

282项通过后，最后合同对照发现`analysis_compilation/draft_view_capacity`两种阻断枚举未加入共享schema；只补schema及该合同检查断言，运行镜像代码不变。对受影响的tools/effects/Analyst共54项进行补充回归通过，最终审计明确这两个源码差异及补充证据。未把较早测试的源码哈希悄悄改成当前值，未扩大测试或生产时限。

## 真实验收审阅与后续发布

最终21份样例：`docs/evidence/agent-a25-live-payload-review-20261024T075225Z-91c35b.json`，绑定上述最终镜像及此前沪深/港股/美股冻结财务输入。包含逐题合法选项和动态enum、原子证据、结构化选择、确定性编译稿、逐项审查、精确反馈和Planner/Analyst安全上稿。均为实际冻结数据上的合成选择/审查，不是本轮供应商输出；不包含密钥、登录口令、数据库DSN、原始网页/PDF或新来源。

真实验收拟最多新三个run／十八次发送预留，每run六次／600秒、输出393216tokens，失败计数、不退款；目的地仍为`https://api.deepseek.com/chat/completions`、模型`deepseek-flash`。此前2.4三个run已耗尽，不能复用旧scope或以默认切换授权扩大真实调用费用。

新版真实完整质量仍需实际核对计划、工具、选项覆盖、期间/原值/unknown、独立Reviewer及最终JSON/Markdown报告。离线或受控容器成功不能代替这一步。既有默认切换授权继续有效，无需重复询问；达到完整质量门槛后再切换，双Agent继续后置。


## 2026-10-24 真实验收补记

本轮新批准3run/18预留已执行，实际3run/16预留；US最终报告通过逐字重建，CN/HK停于Reviewer／返修，完整质量门槛未通过，默认未切换。2.5冻结源码与原证据不改，旧离线记录保持原意。详细结果、具体原因和后续建议见 docs/implementation/agent-analyst-live-results-20261024.md；余2发送不能用于第四run，下一版真实验收需新批准。
