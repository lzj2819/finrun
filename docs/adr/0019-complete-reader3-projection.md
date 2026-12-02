# ADR 0019：完整 reading3 正式阅读投影

日期：2026-10-26。状态：用户已授权完善，主代理批准离线实现；真实试跑等待 gate1，生产切换等待 gate2。

## 决策

在 `history-report.2.8` / protocol14 中新增 `research-reading.3.0`、`reading-policy.3.0` 及闭合共享 schema。2.8 新 candidate 默认生成 reading3；显式 reading1/2 分流及原独立 `finrun_agent/reading_v3.py` 历史派生实现保留，已有 JSON/Markdown/ZIP 不回写。

正式阅读对象仍包含完整 blocks、facts/evidence、逐题覆盖、待核实成员和图；新增 reader 提供摘要、三个主题、完整历史比较和人读证据附录。每个块都有 claim 位置、原 statement 和全部支持事实入口。所有现有合法谓词均有确定性表达；无可选 R1/R2/history、缺字段、真实非日历财年和累计起止不明不应成为生成崩溃或猜值的理由。未知谓词明确拒绝。

父稿绑定沿用现有 normalized source_report_hash：剔除 reading / published_at，规范 formal_report=false、status=validated_candidate 后计算。findings_hash 和 snapshot_hash 继续独立绑定；content_hash 只排除自身。reader 不含 sidecar parent_hash，不产生自引用或发布前后 hash 不一致。

Python 固定 effect 先重建所有模型文档与审查信封，再生成完整阅读对象；Go Markdown/ZIP 从同一对象重建并核对工件、父稿、findings、快照与图 hash，API 继续先查 owner/run/artifact。网页同源渲染及校验；依据入口展开本句全部支持事实。外部文本转义，证据锚点和图路径严格限制。

报告正文无开发验收状态；独立“报告信息”页与 Markdown 末尾使用同一个人读信息字段，明确模拟/真实模型、在线冻结/样例、报告期及观察日期。旧 reader2 的 provenance 保留在旧路径，防止历史报告性质丢失。

## 不变边界

不新增 Writer、数据源、公式、因果、评级、投资建议或模型角色合同。Planner 工具组最多4，五必需槽位和最多8题不变；明确合组规则和精确反馈，不自动替模型改选，不接受5组宽松 draft。六发送/600活动秒及原父稿/来源/coverage 约束不变，无 DDL 变化。

本次真实候选只允许独立 `agent-a28-reading3-live-20261026`：CN/HK/US 各1run、总3run18预留，单run6发送600活动秒；旧三个scope不可复用。供应商请求和生产切换仍由主代理两道门分别调度。离线 mock 与 live-mode SDK MockTransport 不是供应商成功证据。

## 验证与限制

主机、隔离PG、跨语言导出、固定Linux/Worker、三市场桌面/窄屏与旧版本重建分层记录；失败和清理异常不追认成功。范围和具体证据见 `implementation/reading3-integration-execution-20261026.md`。固定三家公司仅为冒烟样本，“3–5分钟阅读”未做读者计时。
