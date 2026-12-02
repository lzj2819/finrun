# Reviewer 修正版 2.6：问题定位与执行方案

用户授权按2.5真实结果建议实施，并明确确认：审查返修后分析语义不变时直接停止run，记录未解决，不新增仲裁Agent或预算。沿用既有原币、unknown、M2/TTM/同比/期间、金融股展示、无假设和四条程序监测规则；默认切换授权保留，实际切换以三市场完整真实质量通过为门槛。

## 已复现的问题

证据为2.5原始fail manifest `artifacts/validation/agent-a25-live-20261024T081128Z-7b6345/manifest.json`，只读审计081756Z-a77230。三run/16预留、16请求哈希，七Analyst/六Reviewer原回复已固化为 `contracts/fixtures/research-2.6-reviewer-regressions.json`；原始工件字节另存便携伴随fixture，容器可按原hash核验，不依赖私有目录。

1. `research_v25/compiler.py::validate_review` 根据statement.predicate或question.goal判断comparability适用性；提示只有通用规则。CN的符号问题附带不可比局限结论，Reviewer混淆问题与结论，两次错误fail。诊断未给expected/allowed，也无Reviewer上稿。
2. 相同函数只检查七项枚举、decision和reason一致，没有验证coverage_missing实际缺失事实或修改可执行性。CN/HK对已明确列示的unknown/不可比要求“补覆盖”，却没有具体位置或合法动作。
3. `workflow.effect` 在审查revise后接受第二份编译稿即再次调用Reviewer，未比较实际分析语义、也未检查修正要求是否已处理。CN/HK整个编译稿hash都未变化，仍支出复审调用。
4. `compiler.compile_findings` 按scope.reason筛选missing_evidence，但 `catalog_for` 首次没有提供该子集。HK一项、US两项因此首稿被拒，后靠精确反馈恢复。与token不足或输出截断无关。

## 设计与边界

独立research_v26／research-nodes.2.6／research-effect.2.6／history-report.2.6，Worker protocol12。旧2.5源码、提示词、失败、预算和报告不改；新开关默认关闭，live缺新独立批准明确拒绝。Go继续控制每个效应、发送预留、工具和生命周期，LangGraph保留同一检查点模式；无新框架或外部数据。

### 程序提供逐目标审查合同

`review_contract_for` 从重新编译的当前稿及当前选项目录导出合同：目标类型、goal/predicate、关联statement/fact、七检查的合法枚举、required/analysed/blocked/missing覆盖证明、数据局限、尚未选取的合法补充选项。合同绑定快照、完整findings_hash和自身hash；Reviewer必须返回匹配hash，首次与返修schema的目标enum来自实际目录。

保持原适用规则：符号问题的comparability只允许not_applicable，即使该问题同时列不可比局限；跨期结论或cross_period_order问题允许pass/fail。程序提供适用规则，Reviewer独立判断证据支持、局限和重点选取。

### 审查异议必须有定位与动作

每个fail必须有结构化objection，枚举kind/check、当前目标内fact_ids/statement_ids，以及动作；accept不能夹带fail或异议。

- coverage_missing：必须指向覆盖证明中实际missing事实，并给当前题尚未选择且覆盖该事实的合法option。已明确记录的unknown或不可比不等于遗漏。缺少依据的异议拒绝并返修Reviewer，不驱动Analyst，不自动改为pass。
- selection_bias：允许Reviewer指出当前题尚未选择的合法分析关系，给精确option及一致fact集合；由Analyst明确选择补入。未选取的可选关系不等于必需事实缺漏，不要求穷举目录。
- 原子证据、期间/口径、呈现或禁止假设疑问：必须定位该目标内事实及至少一条结论，使用相容kind/check并stop。合法选项无法修复的潜在编译器/来源缺陷不靠模型改数值解决；留证停止供检查。程序验证绑定、适用性和定位，不把停机疑问自动当成已证实财务事实。

每项最多八条异议；所有失败检查均需相容依据；错题选项、已选选项、未知/重复引用和未覆盖目标均拒绝。无法在既有限额中给出合法完整稿时明确失败，不删除困难问题或放宽覆盖。

### 修正可执行且有变化

审查后Analyst仍返回完整选择。语义hash由绑定、计划、所选question-bound option集合和中性待核实请求集合组成，忽略模型编号、列表顺序和主题搬移；语义不变抛出RESEARCH_REVISION_UNCHANGED。变化但未执行全部已核验补选动作抛出RESEARCH_REVISION_UNRESOLVED。两者均在再次调用Reviewer前停止，保持已接受效应、原回复和失败原因。没有自动通过、强制插入结论或额外仲裁。

### 精确反馈、安全上稿与容量

comparability等不符给实际allowed及review_contract路径；异议不合法给目标、具体异议位置和合法补选候选。完整诊断保留，模型反馈仍32项/16KiB，截断计数明确。

Reviewer安全上稿绑定当前findings/contract/source_model_ref，按原decision顺序用程序目标索引、有限check编码和已知事实/结论索引重现；任意ID/额外指令不回显。200目标的完整正常稿须测量不超24KiB。复杂异议若超容量，不截原回复或伪称完整；保留原工件及完整诊断，显式draft_view_capacity阻断，仍可从当前合同重建。跨快照/计划/目录、越界索引及未知选项均拒绝。

scope首次目录与校验共用 `allowed_missing_evidence`，避免规则漂移。报告与网页继续只展示经审查的程序正文和中性待核实问题；内部异议和诊断不冒充报告事实。

## 风险与验证安排

1. 异议“有引用”不代表财务判断自动正确：不可自动修复的问题保守停止；不解除unknown或风险，不把程序证明当外部审计。
2. 拒绝无依据异议可能增加Reviewer自身返修：保持三次节点/六次总发送/共享三修正上限，正确反馈依赖测试必须成功、丢失反馈必须失败；不扩大预算换取成功。
3. 去重hash不能误伤真实改动或允许编号作弊：测试重命名、换序、主题搬移、实际补入新选项和仅增加无关待核实请求。
4. 检查点可能停在返修前后或回调丢失：验证合同/安全上稿/原快照恢复、已完成发送复用、未知结果不重发，以及终止后无报告。
5. 新合同和上下文增加容量：覆盖96事实/192结论/200目标、长ID、真实三市场宽计划、初次/返修/审查后修正的完整请求和候选输出；超限明确拒绝，不截掉覆盖。
6. 多版本接通可能误选旧任务版本或放行未批准live：新增Go准入、Worker/工具/checkpoint/报告/trace/schema/UI回归；旧任务固定旧版本，新开关不影响旧报告。

阶段依次为P0原始证据、P1合同与异议、P2反馈与无变化停止、P3完整图/边界、P4Go/PG/固定镜像/Linux/受控容器/网页和载荷审阅。每阶段追加证据到STATUS/VALIDATION及根计划文件，不覆盖历史。主机、真实PG/Docker、受控模型、真实模型明确分开。

本轮没有新真实模型额度。完成P4后提出具体最终镜像和载荷的新批准请求；不得复用2.5剩余两次发送创建第四run，也不以既有默认切换授权增加真实费用。三市场完整真实质量通过后才执行已授权默认切换；双Agent仍后置。
