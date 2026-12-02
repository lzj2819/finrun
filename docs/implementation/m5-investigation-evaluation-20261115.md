# M5：调查型 Agent 对照评测与发布门槛施工设计

日期：2026-11-15  
状态：离线评测与US Apple真实先导已完成，发布决策为hold；CN/HK、完整对照、用户研究及生产切换未执行  
前置：[M4离线实现](m4-investigation-results-20261115.md)、[ADR-0038](../adr/0038-bounded-offline-investigation.md)

## 1. 开工前基线核查

已再次实际核查，而不是只沿用上一轮的完成声明：

- `history_services.py status` 返回 `ready=true`，本机8080可访问。
- M4与Approval定向复核25/25通过；此前最终Python全量824项中823通过、1既有依赖skip，Go test/build/vet通过。
- 本机Chrome只读完成：研究首页47条记录→现有Tencent报告→2项证据抽屉→关闭→返回；未创建研究。
- 当前打开的是历史3.1/reading3报告，旧版数值问题仍在不可变原文中，页面显示“未经过3.2程序数值关系校验”警告。该结果只证明历史兼容与阅读交互，不证明新3.2/reading5 live链已验收。
- M4仍是独立离线原型；生产 `research_v28`、Go Runtime与网页没有引用它。

## 2. M5到底要回答什么

M5不是“再增加一个Agent角色”，而是回答：**在同一冻结输入下，调查型Agent是否比确定性基线和当前生产链产生了可核验的增量价值，且收益足以抵消成本与风险。**

必须分别回答：

1. 数值、期间、引用身份和预算是否安全；
2. 自然语言Claim是否真由所引原文支持；
3. 是否提出了有效的新问题或新发现，而非换措辞；
4. 补查是否读取了新证据，以及该证据是否进入最终答案；
5. Reviewer是否放过人工应标记的问题（false pass）；
6. 无证据时是否正确拒答；
7. 目标用户能否更准确地找到变化、证据和未知项；
8. 每份有效结果消耗多少模型发送、工具、时间和失败重试。

## 3. 对照组与数据边界

| 组 | 输入与方法 | 能证明什么 |
|---|---|---|
| A：确定性基线 | 既有 `controlled_plan`、全合法选项选择及真实编译器；复用 `test_research28_ablation` 的CN/HK/US冻结输入 | 不使用模型时能完成什么 |
| B：当前生产链 | 同一冻结输入的既有3.1/3.2文档与Reviewer记录；优先回放，不为“最新”重复发送 | 当前选择、审查和报告的实际表现 |
| C：M4 Mock/回放 | 合成演示及后续明确标记的受控故障样例 | 程序门控、工具、回放和标注工具是否正确 |
| D：M4 live evaluation | 与A/B相同公司、期间、原文和财务线索；使用单独评测合同与批准账本 | 真实模型调查与语义质量；当前not_run |

C组永不被写成D组证据。Mock通过不等于真实模型质量，也不自动满足生产发布门槛。

### 样本阶梯

1. **本轮离线烟测**：M4五例Synthetic Co工件，只验证评测工具和结构性指标，不进入真实质量结论。
2. **归档对照**：既有CN/HK/US真实冻结回归与消融资产；先核对输入hash和版本，能复用才使用。
3. **真实评测先导**：至少CN/HK/US各1个相同冻结样本，覆盖正常、缺失/反证和语义缺陷注入。CN/HK原文解析与反证检索若不适配，必须先补适配，不能用US结果替代。
4. **扩大样本与用户任务**：先导通过后才设计更多公司、修订样本和3–5名目标用户任务；当前均不冒充完成。

## 4. 指标精确定义

### 4.1 程序自动核验

- `report_replay_equal`：保存回复重建的报告与发布报告逐字段相等。
- `content_hash_valid`：去除content_hash后重算匹配。
- `evidence_ref_valid_rate`：Claim ref同时属于实读集、存在对应文档块且hash有效；目标100%。
- `budget_valid`：模型节点≤5，工具≤32、搜索≤8、读取≤12，且ledger计数一致。
- `followup_new_read_refs`：首次非计划/非固定反证query之后新出现的实读块，扣除补查前已读集合。
- `followup_used_in_accepted_claim`：最终accepted Claim是否引用补查新增块。
- 补查只发生、query不同或工具计数增加，均不等于有效增量。

### 4.2 必须人工标注，程序不得自行猜测

逐Claim/审查目标提供：

- `evidence_support = supported | partial | unsupported | not_applicable`；
- `should_flag = true | false`：按发布标准是否应被Reviewer标记；
- `effective_new_finding = true | false`：是否相对基线提供相关、非重复且有证据的新发现；
- 必要说明和标注者标识（不使用私有身份信息）。

逐问题标记 `effective_new_question`；逐补查标记 `decisive | new_evidence | redundant | none`；无证据案例标记是否应当拒答。

计算：

- 证据支持率 = accepted实质Claim中 `supported` / 已标注accepted实质Claim；partial另报，不自动算支持。
- false pass = 人工 `should_flag=true` 但模型 `accept`；false_pass_rate分母是所有已标注应标记目标，没有阳性目标时返回null并明确“无证明力”。
- 有效新问题/发现分别报数量和所占标注比例，不因文字不同就加分。
- 正确拒答率只统计人工确认应拒答的样本。
- 成本只统计实际执行账本；Mock耗时不外推真实模型延迟。

## 5. 本轮具体实现：离线评测与默认拒绝发布门

新增：

- `python/finrun_agent/investigation_evaluation.py`
  - 校验M4报告/回放绑定；展开实际原文证据；计算结构、安全、预算和补查新增证据指标。
  - 导出逐Claim、问题、补查和拒答标注行；接受人工填写后计算支持率、false pass与增量。
  - 生成 `hold` / 后续才可出现的候选决策及机器可读原因；Mock/合成/缺标注/缺市场/缺用户任务均必须hold。
- `scripts/evaluate_investigation.py`
  - `export`：从指定M4演示目录生成 `automatic.json` 与 `annotation-worksheet.json`。
  - `score`：读取已填写标注，生成 `scorecard.json`；空标注不得假装通过。
- `contracts/schemas/investigation-evaluation.schema.json`
  - 固定自动结果、人工完成度、对照状态和发布决策的输出形状。
- `tests/python/test_investigation_evaluation.py`
  - 覆盖正常工件、篡改、补查重复、人工unsupported/false-pass、空标注、合成数据禁止发布和预算边界。
- `artifacts/validation/m5-investigation-evaluation-*/`
  - 保存真实运行输出和hash清单，明确离线Mock边界。

不改生产模型接口、Go dispatch、运行数据库、网页或监测；不增加真实模型调用能力。

## 6. 后续真实评测的前置设计（本轮只冻结，不执行）

若离线工具通过，真实评测另需：

1. 新增显式 `live_evaluation` 报告来源与独立批准账本，不能复用 `offline_mock=True` 伪装真实客户端。
2. 固定模型、目的地、prompt/合同版本、输入/原文/预期缺陷和最大发送数；先审阅具体payload hash。
3. 先导预算上限为3个新Agent run、每run最多5次发送，即最多15次；当前生产链只有无法合法复用同输入回放时才另申请，不默认追加21次。
4. 失败和未知结果也计预算，不自动重试或扩大run数；无外发前保持not_run。
5. CN/HK原文工具不适配时先停止对应市场评测，不改变来源或期间来迁就原型。

## 7. 生产候选判定规则

只有以下条件全部有证据，才允许输出 `candidate_for_production_review`；它仍不等于自动上线：

- 数值/期间错误0、有效引用率100%、预算违规0；
- 所有纳入评分的Claim和阳性缺陷均完成人工标注；
- 新Agent证据支持率不低于当前链，且没有已确认unsupported accepted Claim；
- 至少一个由新增原文证据支持的有效新发现，以及一次 `decisive` 或有证据进入最终答案的补查；只在合成Mock中出现不算；
- 注入语义缺陷的false pass不高于当前链，并有至少一项实际纠错贡献；
- CN/HK/US均有同输入真实评测，正确拒答和缺失语义通过；
- 用户任务完成、证据定位、未知项识别和成本记录达到另行审阅的产品门槛；
- 独立故障/恢复/权限验证与新workflow/prompt/reading era方案完成。

任一条件缺失、未运行或不适用未证明，都输出 `hold` 和具体原因。若只有成本增加而无调查/语义/用户收益，保留当前生产链。

## 8. 本轮完成门槛

- 先完成本设计，再写实现。
- 离线export/score实际运行；自动结果能识别演示补查是否新增实读证据。
- 空标注、伪造全标注、篡改hash、合成来源均不能得到生产候选。
- 新定向测试、Python/Go回归通过并记录skip；无真实模型、新研究或生产切换。
- 更新ADR、STATUS、VALIDATION和上位方案，明确M5真实对照仍未完成。
