# Reading3 正式发布结果

2026-10-26。三项完善已完成：新版真实三市场验收与正式阅读接入、可复现评测、当前 README/架构/启动演示材料。生产默认现为 `finrun-research-agent.2.8` / `research-nodes.2.8` / protocol14 / `research-reading.3.0`，DeepSeek真实模式，schema10。

- [生产网页](http://127.0.0.1:8080/)：保留原身份A、原数据库/报告/缓存卷及三份旧报告。
- [本轮真实只读演示](http://127.0.0.1:18935/)：独立验收的三市场报告，不创建任务；未将验收报告导入生产身份A。
- [完整评测与复现命令](../evaluation/README.md)、[当前架构](../CURRENT_ARCHITECTURE.md)、[启动演示](../DEMO.md)、[贡献与故障案例](../PROJECT_EVIDENCE.md)。

## 本轮真实结果

| 市场 | 发送预留 / 确认回复 | 结果 |
| --- | --- | --- |
| CN | 3 / 3 | Planner、Analyst、Reviewer首稿通过，正式reading3 |
| HK | 4 / 4 | 一次Planner工具主题拒绝，按反馈恢复后正式reading3 |
| US | 3 / 3 | 正式reading3，非日历财年与美元原币保留 |

唯一scope `agent-a28-reading3-live-20261026` 实际3run10预留，未追加run或复用旧scope。252264 prompt / 14736 completion / 267000 total tokens；tokens不是金额。活动99.1911秒，“创建至记录更新时间”合计100.501665秒，并非专门的终止计时。未补取新财务来源。

[真实manifest](../../artifacts/validation/agent-a28-reading3-live-20261026T083756Z-132e59/manifest.json)与[固定Linux精确审计](../../artifacts/validation/agent-a28-reading3-live-20261026T083756Z-132e59/offline-audit-20261026T084130Z-833c11.json)核对10个原请求/回复、原Analyst/Reviewer重放、程序审查信封和完整JSON/Markdown/ZIP成员重建；三市场均通过。CN/HK/US实际展示16/18/19 claims，全部依据可定位。

## 发布与验证

[Gate1](../evidence/report-reading3-pre-live-review-20261026.json)冻结324实现绑定、两固定镜像及21具体请求样例。Agent为 `298d88ae…`，Runtime为 `977a1d49…`。主机52项阅读+5旧sidecar、Go build/vet/test、显式三市场跨语言导出及隔离PG分层记录；固定Linux242基线/26Reviewer/51阅读及九live-mode本地SDK场景均有实际日志。后续test-only增量与原host/PG快照差异明确列示，不把本地stub当供应商结果。

[Gate2](../evidence/reading3-gate2-review-20261026.json)绑定实际audit、manifest、两镜像、成功preflight及真实浏览器。新切换前发现原2.7三容器已在本轮试跑之前停止，退出0/OOMfalse，停止原因未知；先只启原PG并确认五项idle计数为0，再恢复原ID/镜像/配置的data与Runtime，经health、身份A和旧报告复核后继续。[切换](../evidence/reading3-cutover-20261026T085211Z-f82f01.json)与[独立后验](../evidence/reading3-post-cutover-20261026T085219Z-f7a2c2.json)均pass，原卷/旧报告保持，停旧后的idle/订阅/checks再核对通过。私有配置备份、pg_dump与原停止Runtime保留供回滚；未执行回滚，发布与后验零模型/来源请求。

真实预览三市场1280/390：全部claim/精确依据集合、报告信息、下载、篡改拒绝、无溢出/页面异常/外网请求；默认三附录折叠截图与依据展开态分开。实际Markdown六尺寸渲染通过。顶端只保留公司切换，验收/只读说明位于页尾折叠区，HK运行记录使用真实4预留。

## 失败与限制保留

旧2.8的0/3门控失败与1/3恢复失败仍进入评测。本轮完整Linux首轮虽分批通过，但finally清理超时导致整体失败；本地stub首轮语法错误、notfound误判、浏览器检查折叠链接超时及首次审计缺cmd只读挂载均保留，不重写为成功。后续通过与清理核查另记，详见[实施记录](reading3-integration-execution-20261026.md)。

评测在独立新目录复算全部12行/4批，JSON、CSV、Markdown逐字节和SHA256一致。每市场只有一家公司、固定冻结输入，不代表泛化成功率、严格AB或金融分析准确率；未做并发/生产规模压测或读者阅读计时。原币、unknown、严格财期、有限关系与无投资建议边界保持。
