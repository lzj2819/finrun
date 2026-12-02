# 报告生成2.8：B最小范围离线交付

2026-10-25。用户已批准的离线实现与受控验收已完成。没有调用真实模型、补取财务来源、占用旧真实验收额度或替换生产容器。现行2.7配置未改，新2.8默认关闭，live入口仍明确拒绝派发。

## 先看实际样例

- [三市场网页预览](../../artifacts/validation/report-b28-offline-20261025T104531Z/preview-site-final/index.html)：顶部可切换沪深、港股、美股，下载链接指向本地JSON、Markdown及ZIP，无需启动服务。
- Markdown：[贵州茅台](../../artifacts/validation/report-b28-offline-20261025T104531Z/reports-final-format/CN-report.md)、[港股样例](../../artifacts/validation/report-b28-offline-20261025T104531Z/reports-final-format/HK-report.md)、[Apple](../../artifacts/validation/report-b28-offline-20261025T104531Z/reports-final-format/US-report.md)。单独移动Markdown时需同时保留charts目录，或下载带图ZIP。
- [茅台带图包](../../artifacts/validation/report-b28-offline-20261025T104531Z/reports-final-format/CN-reading.zip)、[Markdown主体实际渲染截图](../../artifacts/validation/report-b28-offline-20261025T104531Z/reports-final-format/CN-markdown-body.png)、[网页窄屏截图](../../artifacts/validation/report-b28-offline-20261025T104531Z/browser-final/US-mobile.png)。

这些样例使用原三市场冻结财务输入和显式MockModel，Review来源标明受控预览，不能当作新供应商审查或生产正式报告。三份各28事实、33原子结论、41审查目标，均保留完整覆盖映射与2张有来源的图。

## 完成的行为

主体顺序为关键发现、六行关键财务变化、0–2张图、不能判断项、待核实项；随后是完整主题分析、逐题覆盖、精确事实与证据、全部逐期M2/TTM附表、既有规则和审计绑定。网页与Markdown取自同一不可变阅读树。合并重复句保留全部原statement/question/fact引用，主体未展示的获准内容仍在完整分析中。

研究计划必须覆盖最新规模、最新同比方向、负债与流动性、关键指标可用性、现金流差额五类问题。另可选择历史窗口及两种有限关系：收入/归母净利润TTM同比方向，和同期累计经营净现金流/合并净利润数量关系。模型仍只选择结构化选项，程序形成财务正文；没有新增Writer、自由经营归因、估值、来源或公式。Reviewer仍仅输出decisions，原父稿、身份、hash、持久绑定和返修约束保留。

R1覆盖九种正/零/负组合；R2覆盖高于/低于/等于。缺数、币种/范围/期间不符不能生成肯定关系；R2另要求已确认的累计起点与阶段，不把单季度写成累计。港股财报原币CNY不改为HKD，Apple保留2026-06-27实际期间及合并净利润TTM unknown，不以归母替代。格式化不改变Decimal、公式或判断，极小非零数保留方向，百分比与倍数分别显示。

图表每点引用已接受结论，横轴按真实日期间隔，柱图从零起；只有合法比较边齐全才连线，缺失不补零、不插值。SVG由标准库确定性生成，网页保留键盘操作和精确表格回退。证据呈现已有字段、期间、公式及来源引用，不补造公告正文、PDF页码或外部链接。

独立版本为research_v28 / research-nodes.2.8 / protocol14 / history-report.2.8 / research-reading.1.0。SVG和阅读树嵌入新JSON，与现有JSON/Markdown候选一起原子发布；ZIP校验父稿、阅读hash、事实稿及图像hash后生成，无新增数据库DDL。owner/run权限不扩大。候选发布前检查全部导出满足原4MiB界限，超限直接停止，不裁剪。

## 验证与证据

| 检查 | 实际结果及范围 |
| --- | --- |
| 主机Python最终复验 | 17项阅读/合同＋8项真实LangGraph受控工作流，共25项通过；包含主机JSON Schema验证 |
| Go全量 | build、vet、test通过；207个通过事件、114个明确opt-in跳过，不将跳过计为通过 |
| 独立PostgreSQL | 180通过、17个另行opt-in跳过；原上下文/父稿持久绑定、零预算live拒绝、新旧pins等通过；临时PG已移除 |
| 完整固定Linux轮 | 镜像773d33eb…运行242项旧流程＋26项Reviewer＋24项新阅读/工作流，共292通过，零失败零跳过 |
| 最终镜像增量轮 | 7c770a64…与上述镜像196个打包源文件中只差markdown.py的段落空行；24项阅读/工作流再次通过，未宣称重跑242＋26项 |
| Go→Worker→工具→PG | 完整轮与最终镜像轮均通过CN暂停恢复、HK、US、未知结果、取消五场景；正常3发送，未知/取消1发送且无报告；JSON/Markdown/ZIP、跨owner拒绝及资源退出通过 |
| 浏览器 | 实际应用JS/CSS的9项桌面/窄屏/键盘/旧2.7/错快照/SVG回退检查通过；零HTTP、零API、零页面异常；使用独立离线上下文 |
| Markdown实际渲染 | 三市场图像均显示，六处时点说明均在表格外；最终本地预览三市场/九下载链接通过 |
| 容量 | 三市场普通与长ID/8主题/64待核实，共6场景通过；最大请求200303字节、安全上稿12175、反馈3644、效应输入188176/输出857452、ZIP1167183字节 |
| 历史保持 | 冻结2.7源码/提示词/合同/真实报告34文件hash全部一致，变更前共享文件副本保留；旧CN派生副本仍覆盖64结论，并分别保留12个unknown与原8个待核实成员 |

容量按当前B档案真实可达的28事实/33结论/41目标测量；96/192/200仍是协议上限，不能将不可达的满上限合规计划冒充已实测。每run6发送/600活动秒及原节点/修正限额不变。jsonschema等开发检查未加入生产依赖，固定Linux排除项在manifest中明列；节点约束对比仍实际执行。主机Pydantic保护命名空间警告保留，测试未因此跳过。

总索引：[交付证据与44项工件hash](../evidence/report-b28-delivery-20261025T115422Z.json)。主要原始记录：

- [最终主机](../../artifacts/validation/report-b28-host-20261025T114756Z-96dcbc/result.json)、[Go全量](../../artifacts/validation/report-b28-go-20261025T112951Z-d3ca79/result.json)、[隔离PG](../../artifacts/validation/i1-history-pg-20261025T113704Z-2d05bd/manifest.json)。
- [完整固定镜像与五场景](../../artifacts/validation/agent-a1-acceptance-20261025T113820Z-f04bc1/manifest.json)、[最终镜像与五场景](../../artifacts/validation/agent-a1-acceptance-20261025T114928Z-74f69b/manifest.json)、[最终镜像构建](../../artifacts/validation/history-agent-image-20261025T114907Z.json)。
- [容量](../../artifacts/validation/report-b28-capacity-20261025T115300Z-ff080c/result.json)、[网页](../../artifacts/validation/report-b28-offline-20261025T104531Z/browser-final/result.json)、[Markdown及最终预览](../../artifacts/validation/report-b28-offline-20261025T104531Z/markdown-and-preview-browser.json)。
- 最终三市场*-requests.json在reports-final-format目录，已准备具体Planner/Analyst/Reviewer载荷供后续评审；未建立新真实scope或预留额度。

## 保留的失败与修复

首轮隔离PG漏列基础设施错误码，首轮Linux遇到Pydantic单值enum/const生成差异，均保留原fail并分别修复注册表和冗余schema表达的比较方式，没有放松Reviewer合同。另补累计/单季阻断边界。最后实际Markdown渲染发现图下说明误入表格，仅补空行，保留原通过轮与旧样例，并重建镜像、主机及容器复验。首次Go构建扫描到变更前.go副本时，副本目录改为Go忽略的.before，内容保持；正式全量构建随后通过。详见[阶段账本](report-generation-b28-execution-20261025.md)，不覆盖旧证据或追认失败轮成功。

## 当前可确认的结论与后续边界

离线实现、合同/财务边界、证据映射、导出与受控运行已验证。真实模型的选题质量、返修率、预算内成功率，以及读者能否在3–5分钟内理解主体仍未实测。两类有限关系只是证据内数量/方向解释，不等于经营原因判断。

下一步可先审阅三市场样例。若继续真实验收，需要另行确认固定版本、独立新scope、三市场run/发送额度及验收标准，并实现对应授权门禁；当前live硬门禁不会因普通开关或旧额度而放行。上线仍需单独决定，不属于本次离线实现。现有2.7原报告与服务入口继续保留。
