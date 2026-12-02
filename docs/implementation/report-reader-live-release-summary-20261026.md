# 读者报告2.8真实试跑与发布：最终结果

2026-10-26。本轮三市场未全部通过，未上线2.8；现行生产仍为原2.7真实模式。仅沪深茅台生成正式独立验收报告，港股与美股在Planner两次尝试后停止。没有第三批真实试跑，没有生产新报告或补取财务来源。

## 可以查看的实际报告

- [CN读者预览](../../artifacts/validation/agent-a28-reader-recovery-live-20261026T031812Z-68d41c/cn-reader-preview/index.html)，本机只读网址 http://127.0.0.1:18930/ 。页面明确本批仅CN成功，HK/US按钮不可用；与生产身份A报告分开，未导入主库。
- [实际Markdown](../../artifacts/validation/agent-a28-reader-recovery-live-20261026T031812Z-68d41c/CN-report.markdown)、[实际ZIP](../../artifacts/validation/agent-a28-reader-recovery-live-20261026T031812Z-68d41c/CN-report.zip)、[桌面截图](../../artifacts/validation/agent-a28-reader-recovery-live-20261026T031812Z-68d41c/cn-reader-preview/CN-1280.png)、[390px截图](../../artifacts/validation/agent-a28-reader-recovery-live-20261026T031812Z-68d41c/cn-reader-preview/CN-390.png)。

CN使用reading2.0，606个Markdown字符（含语法/图路径），两张图、22事实、27原子结论、2个unknown，完整后台覆盖保留。Reviewer通过；原JSON、MD、ZIP成员与程序逐项重建一致。两尺寸浏览器零API调用/零页面错误/无横向溢出，主代理已独立目检。预览自有Python进程PID29620、仅绑定127.0.0.1:18930，目录与server.json记录在预览目录，按主代理要求保留。

## 真实发送与失败

| 批次/市场 | run数/发送预留 | 结果 |
| --- | --- | --- |
| 原独立scope agent-a28-reader-live-20261026 | 3 / 0 | 漏同步的model_begin硬拒绝，三run失败，无供应商请求 |
| 闭合恢复scope：CN | 1 / 4 | 首次Planner工具不兼容，返修后正式报告成功 |
| 闭合恢复scope：HK | 1 / 2 | 首次工具topic/指标不匹配，返修5工具组超原上限4，停止 |
| 闭合恢复scope：US | 1 / 2 | 同上，停止 |

真实供应商合计8发送，prompt169426 / completion9497 / total178923 tokens，活动时间合计58.340867秒。预留及tokens不是金额。两个scope的账本卷均停止保留；原scope未重跑/重置/退款，恢复由主代理在用户已批准试用内明确调度。剩余额度不用于新批次；未知不重发，未放宽每run6发送/600秒或财务审核。

原model_begin遗漏修复为复用research28LiveAllowed；新增闭合恢复scope，无任意scope参数，schema10不新增DDL。真实Go/Worker live bootstrap和DeepSeek SDK本地HTTP transport stub覆盖原验收/恢复/生产三个获批case各3受控预留及未批准0预留，完整报告/持久预算/资源清理通过；不是供应商质量证据。原242基线+26Reviewer沿用先前固定Linux通过；相关最终42阅读/门控、五E2E、Go223pass119skip、隔离PG197pass20opt-in skip通过。

## 审计与最小离线修复

冻结host auditor因Pydantic2.10与真实Linux2.14生成动态schema字面差异，在首个Planner请求hash核对失败。没有改原回复或放松hash；使用真实最终5887ad4e…镜像、network=none、必要白名单只读挂载重跑同一冻结auditor成功。实际报告与全部8回复的原请求hash/接受拒绝/来源重放核清，all_three_reports_verified=false。固定审计文件offline-audit-20261026T032208Z-8104bd.json；host失败及两个早期离线回归失败均保留。

HK/US原首稿第二工具组使用analyze_debt_liquidity，同时覆盖q_liquidity与q_availability；后者topic=data_coverage，还含gross_margin、cashflow_profit_gap、cashflow_profit_coverage，工具不兼容。第二稿5组超过原合同max4。

审计冻结后，仅补Planner提示词：最多4组、每组可多题、所有topic/metric均需兼容、financial_context可合并，并区分32执行拆批与4选择组。未改max4、工具注册表、反馈合同、指标、模型或预算。新提示词文件SHA256为81bc80742232fe084c3dd6791bf5eec3ecd89e580e6b8f7dfd05fa0a9b4701f9；真实5887镜像/审批保留旧提示词b8371374…，未为本次提示补字重新构建/调用真实模型或上线。

离线重放HK/US原两回复仍拒绝。明确标注人工修正：仅把首稿第二工具改financial_context（原问题/引用不变、仍4组）可过合同；把第二稿兼容问题合为1组也可达。人工稿→本地工具→Mock Analyst→程序稿→Mock Review→candidate完整通过，产物formal_report=false、model_mode=mock，不能冒称真实HK/US报告。证据reader28-planner-remediation-20261026T032751Z/result.json。首个合成fixture误填model_calls=2违反原3..6的失败保留；模拟metadata修正为3，真实调用数始终0。

## 当前状态与证据

原2.7服务独立后验20261026T032842Z-5eaf53通过：live/原版本旗标、schema10、上下文表、身份A、三旧报告/卷、健康、零队列/启用订阅/未完成检查保持。未实施cutover，原2.7无需回滚；2.8生产开关未启用。旧2.7冻结34文件与旧44工件保持。下一真实试用或上线需要另行决定；本轮不继续调用。

完整阶段/失败账本：report-reader-live-release-execution-20261026.md；最终补充哈希索引：docs/evidence/report-reader-live-release-final-20261026.json。
