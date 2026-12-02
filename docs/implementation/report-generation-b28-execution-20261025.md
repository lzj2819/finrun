# B最小范围离线实现：版本、合同与阶段账本

2026-10-25用户明确批准离线实现。范围和语义以设计方案与ADR0017为准；未批准真实模型、强刷来源或部署。

| 部分 | 确切版本/入口 | 变更边界 |
| --- | --- | --- |
| Python节点 | research_v28、research-v2.8 | 独立复制后实现；冻结research_v27不改 |
| 研究合同 | research-plan/analysis/findings/review/effect/validation *.2.8 | Question新增slot_id和两goal；Analyst仍选option_id；Reviewer仍只有decisions |
| 运行 | finrun-research-agent.2.8 / research-nodes.2.8 / protocol14 | 独立开关、旧pins兼容；本轮live与发布均拒绝 |
| 报告/阅读 | history-report.2.8 / research-reading.1.0 | 阅读树及SVG内嵌新JSON，Markdown/ZIP同源；已有候选原子发布，不新增DDL |
| 财务定义/工具 | history-metrics.1.0 / research-tools.2.0 | 原实现/公式/口径不改；关系仅程序解释既有结果 |

基线：artifacts/validation/report-b28-offline-20261025T104531Z/baseline.json，冻结34文件hash、共享Go/UI变更前副本。新真实验收账本不存在，本轮不建立或预留。

计划完成清单（阶段证据继续追加）：

- D0：批准及确切版本/合同清单已记录。
- D1/D3：新Python档案、最小研究槽位、两类有限关系、编译/审查/返修。
- D1/D2：同源阅读、精确格式化、覆盖映射、局限/待核实分别归组、证据、SVG/Markdown/ZIP。
- 集成：Go/Worker/固定工具/API/UI新版本路由；默认2.7生产不改。
- D4：有意义的Python/Go回归、容量、离线浏览器、固定容器/必要PG受控验证。
- 交付：三市场明确mock的报告与载荷、验证证据、旧2.7保持核对；新真实额度及上线另行确认。

初次本地受控冒烟发现Mock Reviewer沿用旧适用性判断导致4条comparability冲突；已修为按程序review_contract适用性生成受控决定，新真实合同的关系目标也已登记comparability。之后三市场冻结输入均28事实/33结论且受控Review pass，US现金流关系保留数据阻断。此为本地模拟，不是真实模型质量结果；后续增加回归覆盖。


### D4首轮隔离PG检查及修正

隔离PG i1-history-pg-20261025T112200Z-0e509d 保留fail：197个事件中只有TestResearch28ErrorRegistryAndProjection失败，原因是新JSON错误注册表漏列基础设施RESEARCH_MODEL_CONTEXT_MISMATCH；Go映射含该码。已将其补入公开注册表，不加入可付费返修CODES，完整性错误仍直接停止。新增绑定持久不可变/原operation父稿/缺上下文零预算、live零派发等PG项已通过，17项真实模型/固定容器opt-in明确跳过，临时PG已清理。待完整复验，不追认首轮成功。


### D4首轮固定Linux检查及边界修正

固定镜像0aa2b47f...的受控验收agent-a1-acceptance-20261025T112419Z-b2090b保留fail：旧基线242项和Reviewer26项通过；新阅读组23项中22通过，唯一失败为主机Pydantic2.10生成的单值enum+const与固定2.14仅const的字面差异。改为仅规范化冗余enum/title/默认additionalProperties=true后比较约束，仍检验Reviewer闭合decisions合同，不跳过有效约束。该轮未进入真实Go/Worker/PG场景；自有容器/网络均清理。

同时补充R2边界：只有已确认起点和阶段的year_to_date累计期间可生成“累计”关系，单季/缺起点/未确认阶段明确阻断，即使两个原指标各自可用；不改原数值或原工具状态。增加负例并重建镜像，旧镜像保留，不将旧轮视为最终通过。


### D4完整受控验收通过与Markdown排版补正

主机25项（17阅读/合同＋8工作流）通过；Go全量build/vet/test通过；隔离PG180通过、17项独立opt-in跳过；固定镜像773d33eb...的Linux242＋26＋24＝292项零失败零跳过，真实Go/Worker/工具/PG的CN暂停恢复、HK、US、未知结果、取消五场景全部通过，JSON/Markdown/带图ZIP和跨owner拒绝通过，临时容器与网络已清理。完整manifest为agent-a1-acceptance-20261025T113820Z-f04bc1。此处“真实”仅指容器/数据库，全部模型均为mock、数据均冻结/合成，不属于供应商验收。

实际使用主机既有markdown-it渲染器检查时，发现图表下“未绘制时点”说明缺少空行而被当作td，已仅补两处段落空行。原通过轮和原样例保留；重建最终镜像并复验主机25项、固定Linux阅读24项及完整五场景Go/Worker/PG。原242项旧流程及26项审查合同已有完整证据，最终增量focus明确不冒充再次执行它们；最终镜像与已通过镜像的打包源码应只差markdown.py，后续逐项hash核对。不得以渲染检查代替财务或真实模型质量验收。

导出容量也在候选发布前检查JSON、Markdown及带图ZIP是否能满足原4MiB下载界限（预留4096字节发布元数据/ZIP头空间）；超过则停止，不裁剪内容。无新增返修额度。实际可达B档案为28事实/33结论/41审查目标，协议96/192/200上限仍在，但未伪造不可达的满96事实合规计划。


## 2026-10-25 报告生成B最小范围离线实现完成（D1–D4）

五必需研究槽位、R1/R2有限关系、新独立2.8节点/程序Review绑定、同源阅读树/0–2SVG/精确格式化/证据与完整覆盖/Markdown及ZIP、Go/Worker/API/UI版本集成已完成；默认不开启2.8，live硬拒绝，生产配置/容器未替换。最终打包镜像7c770a64bc8e2b0769b5643d4460d11356692f2ccae488520c3e728d771b80c4；无真实模型、新财务来源或旧额度消费，无新DDL。

最终主机25通过；Go build/vet/test通过（207 pass事件/114 opt-in skip）；独立PG180通过/17 opt-in skip；完整固定Linux292通过、零skip；最后仅Markdown段落空行补正后，195个其余打包源文件hash相同，最终镜像24项阅读/工作流及完整五场景Go/真实Worker/工具/隔离PG复验通过，临时容器/网络均清理。9项离线网页检查、三市场Markdown实际渲染/图像/说明段落、本地九下载链接均通过。容量6场景最大请求200303B/安全上稿12175B/效应输出857452B/ZIP1167183B；真实可达28事实/33结论/41目标，不冒充满96/192/200实测。原2.7冻结34文件hash及变更前共享副本保持；旧CN64结论、12unknown、原8待核实成员分别保留。

首轮PG错误注册表、Linux schema生成差异、Markdown实际排版问题及修复证据均保留；完整阶段账本docs/implementation/report-generation-b28-execution-20261025.md。交付docs/implementation/report-generation-b28-offline-results-20261025.md，汇总证据docs/evidence/report-b28-delivery-20261025T115422Z.json（含44工件hash）。三市场可切换网页和本地下载在artifacts/validation/report-b28-offline-20261025T104531Z/preview-site-final/index.html；最终JSON/Markdown/ZIP/具体请求载荷在reports-final-format目录。真实供应商质量/返修/预算成功率与3–5分钟阅读时长仍未验证；新真实额度及部署未获批，D5/D6不执行。
