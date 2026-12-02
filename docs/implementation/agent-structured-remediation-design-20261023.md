# 2.3 结构化研究输出整改方案

日期：2026-10-23。状态：详细设计，尚未实施；本轮不调用真实模型、不部署。

用户已明确选择：**结构化结论＋程序生成正文；最多八个展示主题＋内部原子结论**。这两项不再提问。具体内部容量由冻结数据压力测量确定，不能凭空指定新上限，也不能截掉超限输出后当成功。

## 1. 目标、证据和不变项

目标是在现有单Agent工作流内，稳定完成规划、工具、分析、独立审查、最终报告全过程，避免重复抄写机器字段造成失败。继续用Go运行时和已有LangGraph；本轮不增加多Agent框架或外部数据工具。

2.2真实验收三个run均失败，共十二次发送；三个Planner首次通过，22批工具执行完成，12个响应均stop，未进入Reviewer。容量已在真实Analyst路径验证，本次着重修复合同、分析粒度和修正反馈。

只读重建本轮已接受计划的实际规模：

| 市场 | 问题 | 唯一指标 | available / unknown | 指标组 | 组状态 |
| --- | ---: | ---: | ---: | ---: | --- |
| 沪深 | 8 | 92 | 78 / 14 | 19 | 可比11、不可比6、unknown2 |
| 港股 | 8 | 84 | 68 / 16 | 21 | 可比10、不可比7、unknown4 |
| 美股 | 5 | 39 | 22 / 17 | 20 | 可比11、unknown8、单期1 |

该表由冻结输入及2.2原始计划重新计算，未访问新来源。组状态针对原选择的完整指标组；不能据此断言组内任何子集均不可比或均可比，实际被选择的范围仍须重新检查。

不变项：已有多市场非金融研究/金融股仅展示；已有金额映射、公式、原币与严格unknown；四条确定性监测规则；禁止假设及未经证据支持的经营原因；Go六发送/600秒权威预算、失败计数、未知结果不重发；已有版本和证据保留。393216输出上限及2.2字节容量本轮不再提高；它们是上限，不是输出目标或成功保证。

## 2. 根因与对应改造

| 失败或设计缺口 | 源码证据 | 修改 |
| --- | --- | --- |
| 日期、TTM等进入自由正文后被拒 | research_v22/validation.py全文词匹配；base/analyst提示词 | 财务断言用有限类型表达，日期/标签/公式按引用渲染 |
| 11/9条解释超过8条 | contracts.py Findings.interpretations.max_length=8 | 将主题数量与内部原子结论容量分开 |
| 绑定1项，支持事实却有12项 | Fact.metric_refs打包，validate_findings要求支持事实完整并集 | 一个原子事实对应一个指标；绑定由编译器生成 |
| 多个指标混入cross_period解释 | comparisons()按metric_id分组，校验要求只有一个可比组 | 每条比较只绑定一个经检查的指标范围 |
| 比较混入unknown | 旧validate_findings对非data_limitation支持范围拒绝unknown | 候选能力按状态分开，缺失单独表达，不自动改写错误类型 |
| 只反馈首个顶层字段 | parse()仅取errors()[0]及顶层loc | 有界的结构化多错误反馈，依赖不满足的检查明确跳过 |
| unknown错误被通用码遮蔽 | effects.py白名单缺少底层错误码 | 建立错误注册表与反馈schema，不用通用码替代已知业务错误 |
| Reviewer也手抄绑定和多个接受列表 | InterpretationCheck.metric_bindings等重复字段 | 按已编译结论ID返回审查决定，由程序生成最终绑定和接受投影 |

## 3. 新流程及职责

```mermaid
flowchart TD
    A[原冻结输入与现有指标] --> B[Planner选择问题与工具]
    B --> C[固定工具执行与结果重放]
    C --> D[程序生成原子事实与合法证据范围]
    D --> E[Analyst选择重点与结构化结论]
    E --> F[编译绑定并收集校验问题]
    F -->|可修复且预算允许| E
    F -->|通过| G[生成确定性的审查草稿]
    G --> H[Reviewer逐项审查与问题覆盖审查]
    H -->|revise且预留分析及复审预算| E
    H -->|pass| I[固定最终校验器重建全部依赖]
    I --> J[同一渲染结果生成JSON/Markdown/网页展示]
```

模型保留的自主能力：选研究问题、选工具和证据、排序重点、选择论证关系、组织主题、评估证据是否足够、提出中性待核实问题、独立审查和要求返修。程序负责精确数值与关系验证；Reviewer的pass无权越过程序校验。新增工作不增加常规模型调用。

## 4. 数据合同：选择、编译结果与展示分开

### 4.1 EvidenceCatalog：程序所有

从本run的冻结输入、现有指标和已重放工具结果生成只读目录：

- `FactUnit`：一项metric_ref对应一个fact_id；保存原值/null、状态、reason、真实期间、币种/单位、formula_id、semantic_hash及evidence_refs。92项指标成为92个原子事实，不再挤入12个大包。
- `ScopeUnit`：精确的事实集合及scope_id，标明单期、同指标跨期、缺失或不可比、允许的结论类型、具体限制。跨期合法性继续调用既有comparison_groups，按实际选择范围验证。
- 日期、字段标签与本地短ID映射由程序保存；ID与快照及目录版本绑定，不能拿另一个run的同名短ID复用。
- 目录包含已批准计划中的全部唯一指标，不因模型只选重点而丢掉其它数据。模型选择的分析范围与原始数据全量展示分开记录。

### 4.2 AnalystSelection：模型只做选择

模型输出`catalog_hash`、主题、原子结论选择及每个问题的覆盖说明。不填写金额、日期标签、证据ID、formula_id或semantic_hash，不复制一套可由目录唯一确定的绑定。

示意结构（字段命名为设计草案，最终schema在实施阶段冻结）：

```json
{
  "schema_version": "research-analysis-selection.2.3",
  "catalog_hash": "<由本次目录提供>",
  "themes": [{
    "theme_id": "cashflow_quality",
    "question_ids": ["q_cashflow"],
    "statements": [{
      "statement_id": "s_cash_sign",
      "scope_id": "scope_cash_current",
      "predicate": "value_negative"
    }],
    "verification_requests": [{
      "scope_id": "scope_cash_current",
      "missing_evidence": "operating_context_not_in_current_data"
    }]
  }],
  "question_results": [{
    "question_id": "q_cashflow",
    "status": "partially_answered",
    "statement_ids": ["s_cash_sign"],
    "unresolved_fact_ids": ["fact_missing_cash"],
    "reason_code": "source_field_missing"
  }]
}
```

示例不是实际市场结论，不允许程序凭该示例替真实输入设定正负。catalog_hash等机器锚点必须与当前请求一致。

第一版结论类型采用小的封闭集合：

| 类型 | 合法输入与校验 | 展示行为 |
| --- | --- | --- |
| `value_available` | 一项available事实 | 显示原指标、期间、单位和原值 |
| `value_positive/negative/zero` | 一项available事实，Decimal符号匹配 | 只说明数值正负，不解释经营好坏 |
| `formula_definition` | 单一指标及程序公式 | 复用已有公式/实际依赖区间说明 |
| `period_higher/lower/equal` | 同指标、两项available、精确范围可比，次序与数值匹配 | 只描述两个所选期间已有值的大小关系 |
| `missing_dependency` | unknown事实及其真实reason | 分别说明缺失原因和结论限制 |
| `comparison_unavailable` | 经程序核验不可比/unknown的范围 | 说明不能比较及实际原因 |

不得新增差额、增长率、评分、估值或阈值。符号与大小检查是对已有Decimal结果的断言验证，不改财务计算层；不能把大小关系扩写成“环比”“持续改善”“现金安全”或经营因果。任意跨期子集都必须重新用同一既有政策核验，不能用全集或另一个子集的comparable标签代替。

Scope初版为单事实，以及同指标在所选期间中相邻两期/首末两期的候选关系；这只是明确的候选范围，不宣称覆盖任意两期组合。若问题需要目录未提供的比较，返回`scope_not_supported`并显式说明；实施测试发现确需支持任意两期时，再采用有界的显式操作数选择，不能偷偷省略用户问题。不可比关系只提供局限候选，不拆分或改写模型原结论后当作原文成功。

### 4.3 CompiledFindings：程序生成、可重建

编译器从合法的scope、predicate和当前目录生成完整事实、引用、期间、binding和结论文本。保留原模型选择、raw模型工件、编译版本、目录hash、选择hash及编译结果hash。

程序不能把错误的`period_higher`改成`period_lower`，不能把unknown比较改成局限后自动接受，不能删除第九条或伪造模型选择。错误必须返回模型修正或明确失败。审计时从原快照、选择及版本重新编译，要求结果完全一致。

### 4.4 主题、容量与覆盖

最多8个展示主题；内部事实数量由Planner已选唯一指标决定，目前最多8×12=96项。结论和审查数量独立设上限，不继承旧Fact≤12、Interpretation≤8、Review接受ID≤12的类型限制。

Planner的问题增加有限`goal_code`和程序编译的`answer_contract`，例如已有数值/符号核对、同指标跨期次序、数据可用性、既有公式说明；范围仍来自明确metric_refs。它决定什么证据足以回答问题，而非让Analyst自行降低要求。要求跨期比较的问题不能只返回value_available就标answered；要求已有现金流覆盖指标核对的问题不能改成仅列营业收入。解释经营原因、估值或新增风险判断不属于本轮可选目标，不能通过宽泛问题正文绕入。

内部结论上限在阶段D2测量后冻结：使用本轮92/84/39项、最大96项、最长合法原因及所有候选范围，测量Analyst、Reviewer、返修、控制面、效应与完整报告。候选范围按单事实和有限同指标关系生成，避免任意两两组合平方增长。容量值写入版本化配置和合同，成为可审查的实施产物；未测量前不把某个新数字当成已批准值。

每个Planner问题必须出现且只能出现一次结果：`answered`、`partially_answered`或`data_limited`。编译器核对问题的原范围、结论覆盖和未解决引用；存在未解决部分不能标answered。未选作重点的指标仍出现在数据附表/覆盖表中，并明确“仅列示、未作分析”，不把列出数值等同于回答问题。

成功门槛：所有问题都获得实质性的、范围一致的结论或经核验的数据局限；无“待研究”问题，无未处理Reviewer问题；覆盖不足必须返修或失败。真实数据缺失可以按已有政策形成partial质量报告；节点失败、空主题或仅列事实的降级报告不能冒充分析成功。若当前模板不能表达某问题，应明确返回表达能力不足，不编造自由文本补齐。

覆盖状态还要区分`analysed`、`blocked_by_data`、`value_listed_only`和`not_analysed`：required范围内后两种不能凭“已披露未覆盖”获得完整成功；数据附表可以包含计划外的仅列示指标。表达能力不足、预算不足和模型未完成不能伪装成源数据缺失，也不能借partial质量标签降级发布。

## 5. Reviewer、渲染与提示词

Reviewer接收同一份CompiledFindings、目录、原计划、覆盖矩阵与确定性渲染草稿。只按已存在的statement_id/question_id输出审查记录，不复制绑定，不另填互相重叠的接受ID数组。程序由逐条决定派生最终接受集合。

审查内容仍包括公式/期间、可比性、证据支持、局限、无假设，并新增问题覆盖、遗漏/选择偏向、渲染是否忠实。结构化正确不等于研究完整；Reviewer不能因为所有ID存在就pass。每条原子结论及每个问题均需有审查决定；`pass`要求全部必需对象接受、无未解决问题。拒绝条目必须给有限issue_code和目标ID；目标删除后不能隐藏所对应的未回答问题。

Reviewer的依据采用reason_code和证据/问题引用，避免在rationale里再次手写财务断言。中性待核实问题首版由missing_evidence类型和真实scope生成；不得生成暗示原因的“是否由于……”句式。新增证据类型或自由经营解释属于将来扩展，本轮不自动开放。

提示词按节点写正例与反例：

- Planner：在现有目录能力内提出可回答问题，明确主题与需核对的范围；不新增来源或经营因果目标。
- Analyst：先核对每问题的available/unknown和可比性，再选scope与合法predicate，分配重点和主题；不能手填金额/日期/公式，不能将不支持关系归入已回答。
- Reviewer：独立检查被选择结论和未覆盖范围；指出重复、遗漏与表达能力不足，不能修改程序数据或接管预算。
- Repair：只修正结构化选择；依据具体issue和原目录核对全部对象，保留未受影响的有效选择；不得借修正缩掉研究范围。

固定渲染器一次生成可审查的内容树，JSON、Markdown和网页复用。数值、日期、TTM名称从原数据产生，因此合法展示中允许出现这些内容；模型不能借未知字段、主题标题、限制或问题文本绕过封闭合同。标题使用程序主题码映射。字符串按目标转义，不把数据解释成HTML。

## 6. 具体、完整且有界的修正反馈

替换现有`path/allowed`单错误形式，设计版本化`ValidationReport`：`stage`、`issues[]`、`total_count`、`returned_count`、`truncated`、`report_ref`。每条含有限code、精确JSON Pointer、可信目标ID、预期类型/数量/合法选项、观测计数与修复动作码。

示例：`/themes/0/statements/3/predicate`、`UNKNOWN_NOT_COMPARABLE`、`scope_id`、`allowed_predicates=[missing_dependency]`、`action=reselect_predicate`。数组超限给actual和maximum；绑定问题给缺少/多余的可信fact_id；不可比给实际scope及原因。未知业务码不能悄悄变成NODE_REJECTED。

先检查JSON/类型/必需引用，再并行收集可独立判断的语义问题；缺失上游对象的检查标记blocked，不报告虚假的下游错误。JSON无效时只返回位置/固定解析码，不猜修原文。编译器保留完整本地诊断工件，模型反馈建议最多32项/16KiB；超额必须显式标记，并提供有界后续诊断批次的确定性读取流程，不能表示“已列出全部错误”。超出反馈预算时先处理结构根错再复检，不触发额外隐式模型调用。

反馈仅包含schema字段、索引、程序目录中的可信ID、固定码和数字计数；不回显任意模型正文、异常输入、凭据或SDK错误正文。仅符合格式但不存在于可信目录的恶意ID也不原样写入提示词。新增错误注册表同时约束Python输出、Go摘要和网页可见错误，测试每个已知失败码的完整传播。

## 7. 预算、版本和落地文件

保持正常Planner→Analyst→Reviewer三次发送，最多三次额外发送；Planner最多2次、Analyst/Reviewer最多3次。Reviewer要求返修前预留分析和复审两次；不为了消耗剩余预算继续相同失败。此次不调整节点尝试上限，需另做收益评估才提出改变。

区分`NODE_ATTEMPT_LIMIT`、`TOTAL_SEND_LIMIT`、`ACTIVE_TIME_LIMIT`、`REPAIR_EXHAUSTED`、`REVIEW_STOP`、`MODEL_OUTCOME_UNKNOWN`等终止原因；记录实际次数、预算余额和阻塞节点。本轮四次后停止应明确显示Analyst节点限制。

建议独立2.3工作流、节点/报告/展示schema和提示词；固定Worker协议拟9，须与源码确认无占用后确定。新准入默认关闭；旧2.2及更早任务、报告和检查点按原版本运行，不重解释旧失败。新内容编译版本也需进入hash链。

| 位置 | 预计改动 |
| --- | --- |
| python/finrun_agent/research_v23/contracts.py | Selection/CompiledFindings/Review/覆盖合同；不再套旧12事实/8解释类型 |
| catalog.py、compiler.py、rendering.py | 原子目录、合法scope、predicate校验、精确绑定、统一渲染 |
| validation.py、effects.py | 分阶段多错误诊断、错误注册表、安全反馈、原文与编译工件保存 |
| workflow.py、prompts.py | 各节点输入投影、返修及预算守卫、全路径容量准入 |
| prompts/research-v2.3/ | 三节点及修正提示词、正反例 |
| contracts/schemas及fixtures | 独立2.3合同与保留来源/hash的真实反例 |
| internal/runtimeapp | 版本选择、Go最终工件链验证、报告/错误/trace适配 |
| internal/worker、internal/sandbox | 独立固定入口、检查点版本与新数量限制一致 |
| internal/runtimeapp/web | 最多8主题的多结论展示、覆盖与原因，不改变三页面划分 |
| tests/python、Go colocated tests、scripts | 单元/合同/压力/图/真实PG/固定镜像/浏览器及后续真实验收 |

复用财务计算与可比政策函数，但新大容量CompiledFindings不能直接转回2.0/2.2旧Findings校验；应建立自己的检查器并复用细粒度约束函数。否则旧限制会在适配器中再次拦截。

## 8. 分阶段实施和验收门槛

| 阶段 | 产物 | 进入下一阶段的条件 |
| --- | --- | --- |
| D0 证据固化 | 三市场原计划、九份Analyst输出、hash、逐项错误及最小反例 | 原始fail不变，反例能稳定指出已知错误；实际输出不得被当成新格式成功样例 |
| D1 合同与正反例 | 新Selection/Compiled/Review/覆盖schema，真实scope目录，渲染示例 | 精确引用、unknown、可比及无假设边界全有正反例；新方案可表达正常完整研究而非仅会拒绝 |
| D2 编译与容量 | 编译器、确定性渲染、所有节点/返修/完整报告测量；冻结内部容量 | 92/84/39与96范围覆盖不丢失，最长合法字段通过全链容量；不能靠增大token或切掉对象过关 |
| D3 反馈与提示词 | 错误注册表、多错误安全反馈、各节点正反提示与具体修正样例 | 每类已知错误可定位目标并给可执行修改；未知引用不能进入可信反馈 |
| D4 图及Go接入 | 版本化入口、预算/恢复、固定最终验证、报告/覆盖适配 | 不超6/600，暂停/取消/丢回调/结果未知安全；Reviewer失败绝不发布 |
| D5 综合离线验收 | 主机、锁定Linux、真实PG/Worker、浏览器截图与证据索引 | 正常完整路径、各类返修及失败路径通过；JSON/Markdown/网页语义一致，旧报告可读 |
| D6 真实模型验收 | 最终镜像与具体发送审阅、新批准、新独立账本 | 先交付全部修复与离线结果再申请；旧3run/12发送不能复用；实际质量单独判断 |
| D7 默认切换 | 受控发布/恢复方案与正式研究及监测验证 | 完整质量验收通过，再提交可审查的切换结果，不将设计选择当作部署批准 |

关键回归矩阵：

1. 本轮九份原始Analyst输出在原2.2规则下仍被拒绝，原码/错误事实可重现；新格式另造合法选择与有意损坏选择，不自动修饰原回复制造通过率。
2. 原子事实只绑定单个指标；多指标主题不改变每个结论的精确支持范围；跨run短ID、目录hash、编译hash错配全部拒绝。
3. 数字、TTM和公式只由程序渲染；错误JSON/额外自由字段/恶意HTML及注入ID不能绕过合同。
4. available与unknown混合、不同比较组、阶段/币种/范围不符、数值顺序相反均有反例；所有新比较用现有政策复核。
5. 8主题、多条内部结论、96项原子事实、最大容量边界、超一项明确拒绝；不能继承旧Review接受ID≤12而遗漏事实。
6. 每问题覆盖一次，未解决范围不能标answered；仅堆事实、空主题或全部删除困难结论不能发布完整研究成功。
7. Reviewer即使返回pass，篡改绑定、遗漏审查、未处理问题、与原始选择不一致仍由程序拒绝；同一草稿在三个展示格式一致。
8. 三次正常调用、六次含修正、Reviewer返修预留、节点上限、失败计数、未知不重发、每副作用边界暂停恢复和取消均测试。

真实验收至少要求三市场完整生成有审查记录的报告、硬约束零错误、问题覆盖真实且限制清楚；人工核对原值、期间、比较与unknown，不把schema通过当成研究质量通过。若任一市场失败，保留fail并诊断，不能总体宣布完成；少量三个样本成功也不代表统计可靠性，后续再扩大评测覆盖。

记录每run的预留数、实际供应商token、阶段时延、结构/语义错误及修正次数、覆盖和质量。与2.2相同冻结输入对照，但本轮尚无新token/费用测量，不能预先承诺节约比例。双Agent实验继续等单Agent质量通过后再做。

## 9. 本轮交付与下一步

本轮仅完成源码/失败证据核对与详细方案，用户两项报告形式决定已落实。没有修改运行代码、schema、提示词、额度或正式服务，没有运行测试或真实模型；不能把方案描述为已通过验收的实现。

下一步可按D0→D5实施，内部数量上限在D2形成具体可审查值。当前未发现需重新确认的既有金融政策；若实施过程中出现合同无法表达真实问题、需要新金融含义或必须改变覆盖/预算边界，再带具体反例提问，不重复询问已确定的两项形式决定。

依据：docs/implementation/agent-capacity-live-results-20261023.md；原运行artifacts/validation/agent-a22-live-20261023T065504Z-ab2b68/manifest.json及offline-diagnostics-20261023T070524Z.json；当前2.2源码。该方案是项目具体设计推导，本轮未引入新的第三方框架或未经验证的API能力。
