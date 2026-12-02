# 报告生成优化：第一阶段核对与开源参考

记录日期：2026-10-25（北京时间）。阶段：只读核对、公开项目调研、目标澄清；尚未提交正式设计方案，尚未取得实施批准。

## 授权和依据

本轮用户要求先核对完整提示词、源码和真实报告，确认未决目标，再提交设计与执行计划。可自动联网调研；未经确认不改代码、不上线、不调用真实模型。允许追加阶段文档及证据，不覆盖历史索引、失败或报告。

已读 AGENTS.md、report-generation-prompt/handoff-20261025.md、STATUS 最新记录、agent-envelope-live-results-20261025.md、ADR0012/0015/0016、PRD 当前范围和用户背景。交接中的候选方向仍是候选，未转为批准。

沿用三市场非金融完整报告、金融股先展示；现有财务数据、原币、严格期间/TTM/同比和 unknown；模型选择结构化结论、程序生成正文；Reviewer 仅输出 decisions、程序绑定来源与身份；原容量、每 run 六发送/600活动秒和无变化返修停止均不变。不增加 Writer、多 Agent、新闻、估值、假设、模型调用或额度。

2.7 默认完整流程、真实模型模式和 schema10 的结论来自已交接验收记录。本轮未重新检查生产运行状态，不能将交接时的健康观察当作现在的实测。未登录生产、提交研究、强刷来源或启停服务。

## 实物核对

已核对 research_v27/contracts.py、catalog.py、compiler.py、rendering.py、reporting.py、prompts.py、reviewer.py 的相关主路径，以及 semantics.py、capacity.py、实际 base/analyst 提示词、网页 history-research.js 和历史报告导出 API。Codegraph 返回未建索引，按工具指引改为本地只读搜索，没有建立索引。

三份正式验收报告均取自 artifacts/validation/agent-a27-live-20261025T071316Z-b61cf3/，并结合对应 JSON、工具回执和冻结输入阅读；未用主网页旧报告替代样例。对交接基线 file_sha256 的全部20项重新计算，均匹配。

| 样例 | 原子结论 / 事实 | 待核实项 / 不同显示文本 | 完全相同的结论文本组数 | 质量 |
| --- | --- | --- | --- | --- |
| CN 茅台 | 64 / 62 | 8 / 1 | 0 | partial |
| HK 腾讯 | 37 / 28 | 7 / 3 | 5（每组两条） | partial |
| US Apple | 47 / 39 | 7 / 3 | 3（每组两条） | partial |

三份各12期、240个指标单元；Markdown 行数分别417/358/379。三份均 formal_report=true；质量 partial 与完整流程通过可以同时成立，不能改称全部财务问题已解决。数值仅作为已有冻结样例的观察，不代表重新核验外部财报。

## 问题与根因

| 层次 | 观察 | 源码/样例依据 | 对后续设计的约束 |
| --- | --- | --- | --- |
| 分析能力 | 五类目标为值、符号、同指标期间大小、可用性、定义；没有通用跨指标组合解释或因果选项 | catalog.GOAL_PREDICATES；ADR0012 | 解释深度与排版是不同问题；新增表达必须定义合法语义和审查方式 |
| 研究重点 | 计划完整覆盖不等于读者最关心的信息已被分析 | CN 对利润TTM选的是 accounting_definition；收入TTM是 value_state；利润/收入同比虽在完整指标数据中，但没有因此自动成为研究结论 | 不能把表格中的可用数据自动升格为已审查摘要；若调整研究重点，需讨论 Planner/Analyst 的合同与选择规则 |
| 内容组织 | presentation 仅有 themes/question_results/coverage，没有独立关键发现对象 | reporting.candidate；三个样例没有 summary 主题 | 主题枚举里存在 summary 不代表已有可靠摘要能力或摘要覆盖规则 |
| 表达 | period_* 句只显示大小关系；单值句拼接 ratio CNY、native_currency_unit；unknown 原因码直出 | rendering.render_statement；三份 Markdown | 展示两端值、单位和人类可读原因需追溯原值，不能改变比较政策 |
| 重复 | CN 连续12条 missing_dependency、9条 comparison_unavailable；八条待核实同文 | CN JSON/Markdown；compiler 固定 VERIFICATION_LABELS | 聚合要保留每个期间、字段、原因、问题和证据，不能隐藏重要局限 |
| 重复的来源 | HK五组、US三组文本完全相同，来自不同问题的合法选择 | catalog 的 option_id 包含 question_id；compiler 只拒绝同 option 重复 | 不能直接按文本删除分析原子；展示合并必须保留多对多覆盖关系 |
| 证据阅读 | 网页结论展开主要显示 metric_ref/formula_id，未把值、实际区间和依赖字段组成阅读链 | renderStructuredResearchReport；JSON facts、periods、tool_results | report.evidence 只有 input_hash/snapshot_id/subjects；更深依赖来自 periods/tool_results 或受权限约束的冻结输入，不能假设已有完整公告原文或页码 |
| 导出 | JSON/Markdown 基于同份 findings，但 Markdown 另行拼装附录；网页也有独立渲染循环 | reporting.candidate；history-research.js；HistoryResearchReport | “同源”不等于所有阅读层次已经统一；任何改进要明确网页/导出一致性 |
| 完整性 | render_statement 生成的 text 已进入 CompiledFindings、Review hash 和精确重建 | compiler.validate_findings；reviewer.compile_review；reporting.candidate | 直接改冻结2.7模板可能改变重建结果，不能当作无合同影响的小改动 |

## GitHub 公开项目参考

仅通过连接的 GitHub 工具检索公开仓库、README、许可证和相关源文件。联网检索词未包含本地公司样例、配置或凭证；未安装、克隆或运行外部项目。README 宣传和代码观察分别记录，未验证项目质量声明。

### FinRobot

- 仓库：[AI4Finance-Foundation/FinRobot](https://github.com/AI4Finance-Foundation/FinRobot)。根 LICENSE 已读，Apache-2.0；实际代码复用前仍需检查目标目录/依赖的适用声明。
- 已定位提交：63e1884a42ea7b729551a5424b4bd6a65af636e0。
- 代码：[reportData.ts](https://github.com/AI4Finance-Foundation/FinRobot/blob/63e1884a42ea7b729551a5424b4bd6a65af636e0/finrobot_desktop/desktop/src/pages/artifact-detail/reportData.ts) 第1–240行。可见网页与HTML导出共享数据推导、快照内容不随阅读时重取、提示信息分层的实现。
- 可借鉴：共享展示投影、快照一致性、重要局限与方法说明分层。适配时应使用本项目已有冻结数据和引用体系。
- 不直接套用：目标价、预测、估值、多 Agent 和模型自由叙述职责；其前端为 React/TypeScript，本项目为原生网页。其警告过滤规则也不能直接复制，否则可能隐藏本项目必须保留的局限。当前结论是“参考设计模式”，尚无已验证可直接接入的组件。

### Template-Based Financial Report Generation

- 仓库：[bryant-nn/Template-Based-Financial-Report-Generation](https://github.com/bryant-nn/Template-Based-Financial-Report-Generation)。根 LICENSE 已读，MIT。
- 已定位提交：2f109d67d3d9def02c4e57bc285e1fc31bf1afcc。
- 代码：[Finance/AgenticIR/report_template.py](https://github.com/bryant-nn/Template-Based-Financial-Report-Generation/blob/2f109d67d3d9def02c4e57bc285e1fc31bf1afcc/Finance/AgenticIR/report_template.py)。实际模板把章节关联到问题列表。
- 可借鉴：以问题组织章节，在写作前明确每节要回答什么，并与证据对应。
- 不直接套用：模板含半导体业务细分、管理层评论、指引和原因，依赖本项目没有的数据；不适合直接用作三市场通用模板。其检索/自由生成管线也不符合当前封闭选择边界。README 的部分数据待发布说明不等于模板代码不存在，代码已实际取得。

### FinRpt

- 仓库：[jinsong8/FinRpt](https://github.com/jinsong8/FinRpt)。README 声称MIT，但请求根 LICENSE 返回404；当前仅确认README声明，未完成独立许可证文件核验，不建议直接复制源码。
- 已定位提交：55e0e8516245001ba5c45e6067db4739d6b1f038。
- 代码：[finrpt/benchmark/exec_eval.py](https://github.com/jinsong8/FinRpt/blob/55e0e8516245001ba5c45e6067db4739d6b1f038/finrpt/benchmark/exec_eval.py)。实际可见分章节、整体和数字/趋势等评分入口；README另描述多类型数据和多Agent生成。
- 可借鉴：将内容、数字一致性、完整性和表达质量分开衡量，而非用“流程通过”代表阅读质量。
- 不直接套用：文本相似分数不能证明期间/公式/unknown正确；源码的整体聚合路径也需复核。代码还包含运行环境依赖和模型评分路径，本轮没有执行。可将评测维度转为本项目离线确定性检查与人工阅读任务，不直接引入其模型评委或微调流程。

目前没有证据支持整套替换或无适配直接接入。较有价值的是展示投影、问题模板和评测分维度这三类思路，待用户目标确认后与现有 Go/Python/原生网页链路比较。

## 尚待用户确认

PRD 已记录本人研究为主、面试官观察为辅；不再重复问项目背景。已发送三组目标问题，等待答复：

1. 优先突出关键发现/财务变化，增强现有数据的解释深度，还是先改善阅读与证据核对？
2. 网页与Markdown同步采用短主体加完整分析/附录，还是完整长分析为主，或网页先行？
3. 方案是否同时比较重组现有结论与新增可验证组合解释，还是本轮只做其中一种？

这些是设计范围选择，不是实施/部署/模型额度授权。未回答不视为同意推荐选项；不据此默认采用摘要、图表或新表达。

收到答复后，再提供两种方案及取舍、标明来源的真实样例重组示意、内容/展示合同、角色职责与费用、版本兼容、风险、验收标准和分阶段执行计划；方案确认前不实施。

## 验证边界和阶段记录

本轮只运行文件读取、JSON统计、SHA256检查和公开GitHub请求；未运行Go/Python测试、Docker/PG验收、真实供应商或新财务来源。没有应用实现改动，不能把统计检查表述为新功能测试通过。只读核对证据另存 docs/evidence/report-design-discovery-20261025T093923Z.json；公开来源元数据另存 report-design-github-20261025T093923Z.json。

旧交接基线和原验收索引不修改。根task_plan/progress/findings及STATUS/VALIDATION只追加本阶段记录。


## 2026-10-25 第二阶段追加：目标已答复

用户已确认关键发现/财务变化优先，同时明确报告顺序、展示省略与图表；网页和Markdown同步，3–5分钟主体加完整分析/附录；同时比较既有结论重组与可验证组合解释。前文等待答复是第一阶段的历史状态，现已完成澄清。正式方案见report-generation-design-proposal-20261025.md；实施、上线和真实模型额度尚未批准。
