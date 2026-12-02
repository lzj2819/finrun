# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 常用命令

在仓库根目录的 PowerShell 中执行。Go 使用仓库内工具链，不要直接依赖系统 `go`：

```powershell
./scripts/bootstrap-go.ps1                 # 首次准备本地 Go；wrapper 使用 .tools 与 .cache
./scripts/go.ps1 build ./...
./scripts/go.ps1 test ./...
./scripts/go.ps1 vet ./...
python -m unittest discover -s tests/python -p 'test_*.py'
```

运行单个 Go 包、单个 Go 测试、单个 Python 文件或测试方法：

```powershell
./scripts/go.ps1 test ./internal/history
./scripts/go.ps1 test ./internal/history -run '^TestControlledThreeMarkets$'
python -m unittest discover -s tests/python -p 'test_financial_metrics.py'
python -m unittest tests.python.test_financial_metrics.FinancialSemanticsTests.test_six_metrics_four_rules_and_distinct_profit_attribution
```

部分 Go 测试需要真实 PostgreSQL（主要使用 `FINRUN_TEST_DSN`，会话测试使用 `FINRUN_S3_TEST_DSN`）；未配置时的 skip 不等于集成验证通过。Docker、真实来源和真实模型证据也必须与主机单测分开报告。

本机应用入口为 `http://127.0.0.1:8080`，统一通过以下脚本管理：

```powershell
python scripts/history_services.py status
python scripts/history_services.py restart
python scripts/history_services.py cleanup
```

先 `status` 再执行状态变更。`cleanup` 保留数据库、报告和缓存卷。新环境 `start` 需要显式传入数据、Worker、Runtime 三个内容寻址镜像及 `--model-mode mock|live`，详见 [docs/DEMO.md](docs/DEMO.md)。不要单独启动 `stage7_services.py` 或旧阶段服务争用 8080；真实研究会访问外部数据源并调用模型。

## 整体架构

FinRun 是本地财报研究 Runtime：Go 是可信控制面，Python 负责数据与研究计算，Docker 提供隔离执行。当前现役报告链为 **3.2 / reading-policy 5.0**，覆盖沪深、港股、美股；非金融公司进入研究链，金融企业仅展示数据。

### 请求与研究主链

1. 网页和同源 API 由 [internal/runtimeapp/](internal/runtimeapp/) 提供。Runtime 负责 owner 隔离、任务状态机、幂等操作、累计预算、执行许可及生命周期控制；[internal/taskstore/](internal/taskstore/) 将 run、attempt、operation、事件、预算和审查绑定持久化到 PostgreSQL。
2. Python 数据服务通过 AKShare、EdgarTools 等适配器获取并标准化数据，保留来源、原币、实际财期与原始响应。Go 的 [internal/history/](internal/history/) 和 [internal/dataapi/](internal/dataapi/) 校验跨语言封套并冻结输入；[internal/artifacts/](internal/artifacts/) 管理不可变、归属隔离的工件。
3. [internal/worker/](internal/worker/) 按 attempt 启动可信 Python Worker。Worker 不拥有最终发布权；模型效果请求由 Go 结算，旧执行退出和容器清理完成后才允许相应状态转换。LangGraph 的 PostgreSQL 检查点用于恢复，而不是让 Worker 绕过 Runtime。
4. 当前研究实现位于 [python/finrun_agent/research_v28/](python/finrun_agent/research_v28/)：Planner 选择问题与合法工具，Analyst 选择程序提供的合法结论，程序编译事实和覆盖关系，Reviewer 只给审查决定，Interpreter 只选择程序生成的 relation ID。数值、引用、父稿、hash 和措辞绑定由程序校验，不让模型自由生成派生数值。
5. 固定工具在禁网、资源受限的容器中执行，财务计算使用 Decimal 和明确口径。阅读投影只重组已获准内容，同源生成网页、JSON、Markdown 和带图 ZIP；正式发布由 Go 原子提交，不由模型文本直接落盘。

### 版本与旁路

- 每次研究冻结数据快照、提示词和工作流版本。暂停/恢复沿用原 run 与快照并累计预算；显式失败重试是带 `retry_of` 关联的新 run，不复制旧模型结果。当前 history research run 上限为 7 次模型发送预留和 15 分钟活动预算；模型结果未知时不自动重发或退款。
- `research_v21`～`research_v27`、旧 reading 版本及旧合同用于恢复和回放兼容，不应被当成当前生产实现删除或改写。
- 订阅监测由 [internal/runtimeapp/history_monitor_loop.go](internal/runtimeapp/history_monitor_loop.go) 独立管理，使用固定 `finrun-history-agent.1.0` pins、版本基准和去重事务；它不是自动进入最新四角色链的别名。
- `investigation_v1` / protocol15 是默认 `FINRUN_INVESTIGATION_ENABLED=0` 的独立调查 canary，尚未替换现役生产链，公共上传和监测接入未开放。
- [contracts/](contracts/) 中的版本化 JSON Schema、fixtures 和 canonical/hash 向量是 Go、Python、Worker、工具与阅读导出的共享边界。修改协议时必须同步相关 schema、fixture、双端校验和跨语言回归，不能只改单侧模型类。

## 财务与验证边界

- 保留原币、合并/归母归属和实际报告期；严格区分累计、TTM、期末存量和同比。缺失或不可比较时输出 `unknown`/原因，不补零、不猜财年、不混合期间；在线失败不得静默回退为 `sample`。
- 产品只输出已获准的财务事实、有限组合关系和待核实项，不生成投资建议、估值预测或未经证实的经营原因。
- 当前状态以 [docs/STATUS.md](docs/STATUS.md) 为准，架构以 [docs/CURRENT_ARCHITECTURE.md](docs/CURRENT_ARCHITECTURE.md) 为准，产品范围以 [docs/PRD.md](docs/PRD.md) 为准。涉及行为或协议变更时更新相应 ADR/合同，并在 [docs/VALIDATION.md](docs/VALIDATION.md) 记录实际执行的验证及限制，不夸大 mock、skip 或有限市场样本的证据范围。

# 协作与验收规范 (任务级闭环)

## 1. 任务启动前：一次性对齐方案（仅在动手前确认一次）
收到我的开发、重构或修 Bug 需求后，**先不要直接改代码**，用简洁的中文输出本轮任务概览，并等我回复“确认”后再开始：
- **本轮目标**：用 1-2 句话说清最终要实现什么效果。
- **预计改动范围**：列出涉及的核心文件及各自承担的改动职责。
- **验收标准**：明确做到什么程度（例如通过哪条测试命令、跑通哪个接口）算本轮任务彻底完成。

> **执行授权**：一旦我回复确认，你在本轮任务中拥有完整执行权限——**请连续完成所有文件的修改、运行测试并自行修复报错，中间不要每改一个文件就停下来问我**，直到整轮任务全部做完再向我汇报。
> （注：如果我只是提问、让你解释代码，或明确说“直接改”，则跳过此步直接执行。）

## 2. 任务结束后：完整度与质量验收报告
当你认为整轮任务已经做完时，禁止只回复“已完成”，必须按以下结构输出详细的中文验收报告：

1. **完整度自检（是否全部实现）**：
   - 对照启动前的“预计改动范围”逐项核对（标注 ✅ 已完成 / ⚠️ 部分完成 / ❌ 未完成）。
   - **诚实披露**：明确说明代码中是否还留有 `TODO`、占位逻辑、Mock 数据或未接通的边界分支，绝不隐瞒半成品。
2. **实现质量与改动说明（实现得怎么样）**：
   - **核心逻辑说明**：按“功能模块”而不是按“文件流水账”，用通俗语言讲清楚你是怎么把功能串起来的、关键设计决策是什么。
   - **当前局限与风险**：客观评估这套实现目前有什么短板（例如：未处理异常断网、并发性能未优化、依赖了某个特定环境变量等）。
3. **如何亲自验证**：
   - 给出 1~2 条最直接的验证命令或操作步骤，并告诉我**运行后看到什么现象**就说明功能完全正常。
4. **下一步做什么 & 怎么做**：
   - 结合当前进度，明确指出紧接着的下一步应该做什么、为什么做，并给出具体的操作方式或提示词建议。
