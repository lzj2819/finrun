# 2.5 真实验收结果与剩余问题

用户已批准本轮最多三个 run／十八次发送预留。已按最终审阅样例、固定镜像、指定 DeepSeek 目的地完成三市场验收：美股生成报告，沪深和港股未通过完整质量门槛，默认流程没有切换。默认切换授权继续有效，阻断原因是质量验证结果。

## 实际结果

| 市场 | 发送预留 | Planner | Analyst | Reviewer | 最终报告 |
| --- | ---: | --- | --- | --- | --- |
| 沪深 | 6 | 首稿通过 | 首稿及审查后返修均通过程序校验 | 首次要求返修，后两次违反审查合同 | 无 |
| 港股 | 6 | 首稿通过 | 首稿拒绝，第二稿及审查后第三稿通过程序校验 | 两次均要求返修，达到修正上限 | 无 |
| 美股 | 4 | 首稿通过 | 首稿拒绝，第二稿通过程序校验 | 首次通过 | 已发布于隔离验收环境 |

独立账本 `agent-a25-live-20261024` 为三个 run、十六次预留；失败计数、不退款。余两次发送上限不能用于第四个 run。每 run 最多六发送、600活动秒；未增加限额、重置旧账本或请求新财务来源。

三个 run 分别为：CN `h_43dae964986ccc3fdf4f8496d8e91d22`、HK `h_6d18ab06d538e1a57bd2b6a9db716df0`、US `h_cd0f91a2fd2090b432d572aad6eea82b`。活动时间分别61.993335、67.224844、67.186075秒，合计196.404254秒。合计十三批工具，三份计划的24个问题均存在合法覆盖选择。

十六份请求按冻结源码逐一重建，均匹配 trace 输入哈希；七份 Analyst、六份 Reviewer 原回复重放，接受状态、拒绝码及完整诊断完全复现。没有改写原回复制造通过。所有供应商回复为 `finish_reason=stop`，无截断；最大完整请求218732字节，低于524288字节。供应商报告 prompt 505165、completion 34504、total 539669 tokens；这些是返回用量，不是实际费用金额。

美股报告包含12期、240个指标单元、3主题、58条原子结论、51个事实（7个unknown）。逐题状态为6项answered、2项partially_answered；Reviewer为pass。最终JSON除发布元数据外与程序重建稿完全一致，Markdown逐字一致。该结果证明这一冻结样本完整运行成功，不能据此推广为三市场或全部证券均通过。报告保存在隔离验收目录，没有替换正式网页报告。

## 具体剩余问题

### 1. Reviewer可比性适用规则没有变成明确逐目标选项

CN首次Reviewer对 `debt_data_availability` 给出coverage_missing并要求返修。Analyst第二稿与第一稿的整个CompiledFindings哈希均为 `8f825a18380dd2b5c1aefefc953e0d0ef5a63568230f779b3def1e817f6c31d0`，实际上未改变内容。

同稿第二次审查不再要求修正该债务问题，转而把 `cashflow_gap_sign` 的comparability标为fail；第三次仍为fail。此问题的goal为sign_summary，合同要求该问题目标的comparability为not_applicable，因此两次均在 `/decisions/41/comparability` 被拒绝，最终 `RESEARCH_NODE_ATTEMPT_LIMIT`。

该问题同时引用三条单期符号结论和三条comparison_unavailable局限结论。合同分别根据“结论predicate”和“问题goal”判断可比性是否适用，提示词只给通用原则；Reviewer需要自行区分问题与其引用的跨期局限。诊断只给位置、目标及repair_selection，没有明确allowed=[not_applicable]，也没有Reviewer安全上稿。不能通过删除校验或把fail自动改为pass解决。

### 2. 审查返修缺少可执行证据，原稿不变仍进入下一次审查

HK首轮Analyst有两项实际错误：遗漏债务可用性问题的一项事实，以及待核实问题的missing_evidence枚举不符合该范围理由。程序给出精确合法候选及覆盖账本，第二稿通过。这证明新增反馈实际用于恢复，不是首稿全部通过。

HK首次Reviewer对 `cashflow_coverage_cross_period_order` 给coverage_missing，要求返修。Analyst第三稿与第二稿的CompiledFindings哈希均为 `6fbae0d208bb2618e4a09a5ba4824228ecd5371398592709d8fded6f9d26a83e`，内容未变；Reviewer第二次又要求修正债务可用性、现金流跨期和利润可用性三题，最终 `RESEARCH_CORRECTION_EXHAUSTED`。CN、HK都有“返修后同稿再次付费审查”，当前图没有提前识别无变化返修。

程序已经证明各题必需事实均被合法选择覆盖或明确受数据阻断；现金流跨期稿包含可比年度关系以及半年与年度不能比较的原因，可用性稿逐项列出已知值和unknown。Reviewer的question级repair只有宽泛原因和七项pass/fail，没有指出具体缺失fact、错误statement、期间或需要采取的合法操作。现有证据不能把这些审查意见一概当作正确，也不能把它们直接忽略为误报；需要可验证的异议证据接口。

### 3. 待核实问题的合法原因仍需要模型推断

US首稿两项missing_evidence选错，在精确反馈与安全上稿后修正并完成报告。HK首稿同类一项。合法原因由scope.reason确定，但首次目录没有直接列出每个范围可用的missing_evidence。此处仍是“输入通用enum、校验实际子集”的接口缺口，不是token不足。

## 后续修正方向（本次冻结受验合同未改变）

1. 提供逐目标审查合同，明确目标类型、问题goal、关联statement/fact、各检查是否适用及合法枚举；可比性等适用规则由程序提供。修正反馈明确expected/allowed，增加有绑定的Reviewer安全上稿。独立审查保留，禁止自动将拒绝改成通过。
2. 给每项repair/stop增加可核验的异议定位，例如缺失事实、错误原子结论、期间/口径引用及有限修改动作；区分“覆盖完整但数据受限”与“确实遗漏”。程序验证异议依据后再交Analyst，不能靠一个coverage_missing反复重生成完整稿，也不能把数据受限伪装成完整数据。
3. 对审查后返修比较语义稿哈希：完全无变化时明确记录未解决修正并停止或进入已定义的争议路径，不再次调用相同稿Reviewer，不自动放行。任何新争议路径、报告合同或预算变更另作明确设计。
4. 在首次选项目录中提供逐范围合法missing_evidence，保持目前严格证据映射；无证据的待核实理由继续拒绝。
5. 固化本次七Analyst／六Reviewer原回复、两组同稿哈希和全部请求哈希，增加反馈依赖、审查异议可执行性、同稿不循环、unknown局限接受边界及Reviewer返修的完整图回归，再冻结独立版本、审阅新载荷。未来真实验证需要新批准，不能复用本轮余两次发送创建第四run。

上述为本轮失败后的建议，未自行修改冻结2.5源码或提示词，未启动另一版真实调用；未把模型审查宽松化来追求通过。

## 验证与保留证据

- 最终镜像：`sha256:b1563d5c059194a31a24c47eebcbc4abf08863f1cb137e609bbf1f8892245e84`；镜像Python/提示词哈希与批准载荷未变。
- 批准：`docs/evidence/agent-a25-live-approved-20261024.json`，审阅：`docs/evidence/agent-a25-live-payload-review-20261024T075225Z-91c35b.json`。
- 新批准保护Go全包build/vet/test通过：`artifacts/validation/agent-a25-go-20261024T080850Z-567de8/result.json`。
- 独立PG：`artifacts/validation/i1-history-pg-20261024T080850Z-8c6ed3/manifest.json`，152pass、零fail、12明确opt-in skip；临时PG删除。
- 原始真实运行：`artifacts/validation/agent-a25-live-20261024T081128Z-7b6345/manifest.json`，保留fail／Go exit1。
- 最终只读审计：同目录`offline-audit-20261024T081756Z-a77230.json`；先版081700Z-e602ae保留。
- 美股实际输出：同目录`US-report.json`、`US-report.markdown`。
- 原服务保留检查：`docs/evidence/agent-a25-release-gate-20261024T082035Z-852cea.json`，preservation_checks=pass，cutover_performed=false。

原服务三容器、镜像、数据库/报告/缓存卷及mock配置保持原样；网页健康、lzj沿用身份A可登录，三个旧真实报告与2026-10-21原始验收报告结构全量相等，零启用订阅/未完成监测/排队任务。独立验收PG已停止、卷和私有配置保留，setup/Worker/工具及网络清理，没有第四run或额外模型调用。

只读审计开发时补齐了Reviewer输入稿及审查后返修状态重建，修正拒绝document为null的读取；这些只影响本机诊断，不修改原trace/回复/manifest。原服务检查最初两次直接比较旧哈希口径未对齐，最终改为与原始验收report对象全量相等并另存规范化哈希；临时登录均在finally登出，不影响用户会话。早期失败与中间诊断保留，不重新标记为通过。
