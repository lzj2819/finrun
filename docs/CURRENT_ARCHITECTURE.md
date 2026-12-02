# 当前架构与报告链路

2026-11-14。生产统一使用 `history_services.py`，当前为 3.2 / reading-policy 5.0、四角色研究链。2.7、2.8 与旧阅读版本继续保留兼容。`stage7_services.py` 仅作为 history 的基础模块保留，不再单独作为生产入口；历史真实演示和原始工件见 [归档说明](ARCHIVE.md)。

```mermaid
flowchart TD
    UI[网页 / 同源 API] --> GO[Go Runtime：身份、任务、预算、生命周期]
    GO --> DATA[Python 数据服务：既有 SDK 适配]
    DATA --> SNAP[冻结财务快照：原币 / 财年 / 来源]
    GO <--> DB[(PostgreSQL：任务、operation、预算、审查绑定)]
    GO --> WORKER[按 attempt 启动可信 Python Worker]
    SNAP --> WORKER
    WORKER --> P[Planner：选问题、完整引用、兼容工具]
    P --> TOOL[固定工具容器：禁网 / Decimal 计算]
    TOOL --> A[Analyst：选择程序提供的合法结论]
    A --> C[程序编译：事实、表达、问题覆盖]
    C --> R[Reviewer：只输出审查决定]
    R --> I[Interpreter：选择程序关系，非研究结论]
    I --> B[Go 派发上下文 + 程序审查信封核验]
    B --> READ[同源阅读对象：摘要、主题、图、证据]
    READ --> PUB[原子发布：JSON + Markdown 工件]
    PUB --> VIEW[网页 / Markdown / 带图 ZIP]
    WORKER <--> CP[(LangGraph PostgreSQL 检查点)]
    GO --> MON[独立订阅监测：固定 pins、基准、去重事件]
```

## 谁决定什么

| 层 | 责任与边界 |
| --- | --- |
| 数据层 | 从既有 AKShare / EdgarTools 等适配获取字段，标准化、保存来源和实际财期，不让模型猜财年 |
| Go Runtime | 任务与身份隔离、累计预算、operation、容器退出证明、持久绑定及正式发布 |
| Planner / Analyst | 有界结构化选择；规划必需问题，选择兼容工具及合法分析选项 |
| 固定工具与编译器 | 严格原币、Decimal、TTM/同比、unknown、可比性与逐题覆盖；程序生成财务正文 |
| Reviewer | 在真实证据和目标合同下选择审查决定；身份、父稿和 hash 由程序生成并验证 |
| Interpreter | 只选择程序生成并校验的合法关系；引用和措辞由程序绑定，解读不升级为研究结论 |
| 阅读投影 | 只重组已获准内容，全部块可定位；reading5提供论证式主旨、关键发现、指标表、任务图和证据manifest，网页、Markdown、ZIP同源 |

## 运行与故障边界

每个 history research run 最多 7 次模型发送预留、15 分钟活动预算；节点和返修各有既有限额。暂停后沿用原 run 与快照，预算不归零；失败后的显式重试是带关联的新 run。已预留而回复未知时不自动再发。新真实验收使用独立持久 scope，旧失败额度不重用。

3.1 在 Reviewer 后增加 Interpreter；3.2 起，模型只选择程序关系目录中的 relation ID，statement 绑定、数值、期间和比较方向由程序生成，旧 `.1` 自由文本仅作历史回放并在网页提示复核。每条解读仍引用至少两条互异获准结论，因果解释只进入明确标注的“假设（待核实）”字段，不进入研究 claims。有限 R1/R2 关系仍只能来自编译器与 Reviewer 已获准的关系，不增加来源、预测或经营原因。订阅监测仍用 `finrun-history-agent.1.0` 固定 pins，不能把上图监测理解为自动进入最新四角色流程。

## 源码导航

- `internal/runtimeapp/runtime.go`、`agent.go`：任务派发、控制和预算门。
- `internal/taskstore/`、`internal/artifacts/`、`internal/worker/`：数据库、工件和 Docker 生命周期。
- `python/finrun_agent/research_v27/`：已真实验收的旧生产链，保留恢复和查看兼容。
- `python/finrun_agent/research_v28/`：五必需槽位、有限关系、Interpreter 与正式 reading1/2/3 分流；`interpreter.py` 负责解读合同、引用和措辞校验。
  图拓扑由代码自动生成：[research28-graph.mmd](design/research28-graph.mmd)（`scripts/generate_research_graph.py` 再生成，测试锁定与代码同步）。
- `internal/taskstore/budgets.go`、`interpretation_schema.sql`：7 次发送/15 分钟预算及 3.1 迁移约束。
- `python/finrun_agent/research_v28/reader_v3.py`、`reader_v4.py`、`reader_v5.py`、`charts_v5.py`、`internal/runtimeapp/research28_reader3.go`、`internal/runtimeapp/web/research-reading.js`：旧阅读兼容、类型化claim、论证式正文、来源证据manifest、图表与跨语言导出。
- `internal/runtimeapp/history_monitor_loop.go`：独立监测固定版本。

初始设计与逐阶段演变保留在 [原架构文档](ARCHITECTURE.md) 和 [ADRs](adr/0016-program-owned-review-envelope.md)。
