# 可直接粘贴到新对话的交接提示词

下面正文可整段复制，不需要粘贴旧对话历史。

---

请接手 `E:\pythonproject\金融agent实习项目`，继续优化目前**报告生成部分的设计**。

先读根目录 `AGENTS.md`，然后阅读：

1. `docs/implementation/report-generation-handoff-20261025.md`
2. `docs/STATUS.md` 的最新状态
3. `docs/implementation/agent-envelope-live-results-20261025.md`
4. `docs/adr/0012-structured-research-compilation.md`
5. `docs/adr/0015-grounded-review-and-semantic-revision.md`
6. `docs/adr/0016-program-owned-review-envelope.md`

按交接文档核对实际源码，重点看 `python/finrun_agent/research_v27/` 中的 `contracts.py`、`catalog.py`、`compiler.py`、`rendering.py`、`reporting.py`、`reviewer.py`、`prompts.py`，以及 `internal/runtimeapp/web/history-research.js`。不要只凭历史建议推断现状。

请先看现有真实报告，目录为：
`artifacts/validation/agent-a27-live-20261025T071316Z-b61cf3/`

其中 `CN-report.markdown`、`HK-report.markdown`、`US-report.markdown` 及对应JSON是三市场真实样例。它们在独立验收库生成，不是生产身份A旧报告。现行2.7已经完成三市场真实验收并切为默认完整流程，生产是DeepSeek真实模式、schema10；不要重复做已完成接入或关闭现行服务。

我这次想优化的是报告的内容组织、重点和解释价值、可读性及证据阅读，不预先限定为页面样式，也没有批准你直接新增Writer、自由作文、图表、数据源或多Agent框架。先说明现状与具体问题，并向我提出最关键的未决问题，确认目标后给出合理设计、报告示意、契约/职责变化、风险、验收标准和分阶段执行计划；方案未经我确认不要直接实施或上线。交接文档里的候选方向不是我已经批准。

沿用明确决策，不重复问：沪深/港股/美股非金融走报告、金融股先展示；先只用现有财务数据；保留原币、严格期间/TTM/同比、unknown和证据规则；只输出事实、基于证据的解释和中性待核实问题，不输出假设、无证据经营原因或投资建议。模型选择结构化结论、程序生成财务正文；Reviewer仅输出decisions，身份/父稿/hash/status由程序生成并持久验证。不能为了文章流畅而取消校验、覆盖局限、截掉超限内容或重新让模型抄hash。

先在每run6次发送、600活动秒和现有容量内设计；新增模型节点、财务定义、解释边界、来源或预算必须明确向我确认。具体上限、无变化返修停止、旧版本兼容等以交接文档及源码为准。

本轮先做设计，不创建研究/监测任务、不调用真实模型、不强刷数据。`agent-a27-live-20261025` 三个run已经用完，实际11发送，余7不能作为新设计额度，也不要通过普通生产任务绕过。后续确需真实验收，要先准备具体可审阅版本/载荷，再申请独立新额度。

可以按需要联网查官方文档或公开项目，但不要把公司样例、私有配置或凭证发送到未经批准的额外服务。设计相关不明确或需要决定的内容请问我；已有明确决策不要重复问。每阶段追加记录进度、变更及验证依据，不覆盖历史证据、已发布报告或旧索引。先读取和理解，再提问与设计。
