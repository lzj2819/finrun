# FinRun：财报研究与任务运行管理

面向沪深、港股、美股非金融公司的本地财报研究项目。Go 管理任务、预算、隔离执行与持久化；Python 获取和标准化财务数据、运行 Planner → Analyst → Reviewer → Interpreter，并由程序生成可核对的报告。

当前手动深度研究使用 **3.3 / reading-policy 5.0**。规划、分析、审查、解读四个角色分工，程序根据审核通过的事实计算差额并保留依据。开始前可选 4、5 或 7 次发送上限，打开已有报告不另发请求。具体操作和限制见[深度研究与模型用量](docs/implementation/deep-research-quality.md)。当前实施状态和验证边界以 [STATUS](docs/STATUS.md) 与 [VALIDATION](docs/VALIDATION.md) 为准。应用入口为 [本机生产网页](http://127.0.0.1:8080/)，历史真实只读演示及原始工件已按 [归档说明](docs/ARCHIVE.md) 移到项目外保存。

## 日常启动与查公司

Windows 已完成[首次配置](docs/SETUP.md)后，双击根目录的 **FinRun.cmd** 即可恢复服务并打开工作台。日常管理可双击“检查 FinRun.cmd”“停止 FinRun.cmd”“重启 FinRun.cmd”或“更新 FinRun.cmd”。见[本机服务管理与搜索](docs/implementation/local-services-and-search.md)。

## 从查公司到核对公告

在工作台输入公司简称、拼音首字母、英文名称或证券代码，从候选中选择市场与证券。可按财期重看历史版本，核对报告依据，按需创建深度研究或关注公司。深度研究及订阅依部署配置可能产生费用。

| 需要做什么 | 从哪里开始 | 使用边界 |
| --- | --- | --- |
| [启动工作台、查公司](docs/implementation/local-services-and-search.md) | 搜中文名、英文名、拼音首字母或证券代码，确认市场后打开公司页 | 证券目录不可用时仍可输入代码 |
| [核对财期与来源](docs/implementation/market-source-reliability.md) | 展开原始财务数据，查看截止日、原币和缺失原因 | 金融企业或行业未确认时只展示数据 |
| [读懂财务变化](docs/implementation/report-analysis-depth.md) | 生成基础速读，查看同期对比、利润拆分和现金流缺口 | 期间或口径不可比时保留缺失原因 |
| [进一步研究](docs/implementation/deep-research-quality.md) | 先查已有报告，需要新研究时选择 4、5 或 7 次发送上限 | 上限按单次任务计算，不能保证成稿或固定费用 |
| [查阅同期公告](docs/implementation/disclosure-quality.md) | 核对公司原话和金额各自的 PDF 页码，查看仍待核实的问题 | 需启用公告进程，仅覆盖具备可核实来源的沪深非金融公司 |

**验证范围**　港股 09988 的财期核验与美股 JPM 的大响应读取已经修复并完成复测。JPM 作为金融企业只展示数据。真实模型仅做了有限样本验证，跨披露期自动更新和人工阅读效率仍需长期观察。旧实验报告 ZIP 仍有压缩字节差异。详见[验收记录](docs/VALIDATION.md)和[公开样本复验](docs/SETUP.md#公开样本复验)。

## 快速阅读与公告核查

从公司页选择“生成基础速读”，只取数和计算指标。已有速读可直接重开。符合条件的沪深非金融公司在启用原文准备队列后可选择“查阅同期公告（不调用模型）”。新版分别标注公司说明和金额行的 PDF 页码，区分单季与累计同比，并列出缺少证据的问题。具体操作见[公告核查与证据质量](docs/implementation/disclosure-quality.md)。手动深度研究可设置发送上限。订阅仍沿用原有模型策略。速读与支持新版阅读的深度报告可以同时核对本期与上年同期，区分归母盈亏、毛利率、经营现金流和最近单季变化。详见[财务分析与样本解读](docs/implementation/report-analysis-depth.md)、[速读操作](docs/implementation/quick-phase4-20261214.md)、[原文核查与运行限制](docs/implementation/disclosure-phase5-20261214.md)和[历史验收与本机维护](docs/implementation/phase5-acceptance-20261215.md)。

## 能展示什么

- 冻结输入、原币、严格累计/TTM/同比与 unknown，不补零、不猜财年。
- 模型选择合法结构，程序核验数值、证据、逐题覆盖及父稿；Reviewer 只输出审查决定。
- 手动深度研究默认预留上限 7 次，活动时间上限 15 分钟。暂停后恢复继续累计，结果未知不自动重发。
- 不可变 JSON/Markdown 工件、owner/run 隔离、检查点与关联重试；新版网页、Markdown 和带图 ZIP 同源。
- 订阅监测保留独立固定版本与去重/基准事务；不将其误称为当前四角色报告链。

项目只输出已获准的财务事实、有限组合关系与待核实项；不提供投资建议、经营原因猜测或估值预测。金融企业目前仅展示数据。

## 先看离线演示

已有报告与演示不会自动调用模型。按 [演示说明](docs/DEMO.md) 启动只绑定 localhost 的静态预览；其中模拟报告与真实报告派生展示分别标识。静态演示不需要启动生产服务。

[当前架构图](docs/CURRENT_ARCHITECTURE.md) · [可复现评测](docs/evaluation/README.md) · [故障案例与项目贡献](docs/PROJECT_EVIDENCE.md)

[报告内原文核查](docs/implementation/cashflow-investigation-guide.md)可在配置了配套冻结公告的财报中，沿着同期现金流规则核对公司披露。核查使用独立任务，并提供同源原文证据与下载。

## 开发与运行

首次克隆可以先运行公开测试。Windows x64 使用 PowerShell 7 和 Python 3.12 以上版本。首次安装依赖需要联网，默认测试无需 Docker、私有归档、模型密钥或 SEC 身份配置。

```powershell
git clone https://github.com/lzj2819/finrun.git
Set-Location finrun
./scripts/bootstrap-go.ps1
./scripts/go.ps1 mod download
./scripts/go.ps1 build ./...
./scripts/go.ps1 vet ./...
./scripts/go.ps1 test -count=1 ./...
python -m venv .venv
./.venv/Scripts/python.exe -m pip install -r deploy/requirements-test.txt
./.venv/Scripts/python.exe -X utf8 -B -m unittest discover -s tests/python -p 'test_*.py'
```

原先依赖本机文件的 8 个 Go 测试可直接在公开仓库执行。依赖真实归档、独立数据库、容器或额外授权的其他测试会标出跳过原因。参见[测试范围与复验记录](docs/VALIDATION.md#公开仓库测试与首次启动)。

想先看看输出，可通过[离线演示](docs/DEMO.md#公开仓库的离线报告)在本地生成三份旧版格式示例报告，不会发起真实模型请求。

要运行完整工作台，请按[首次配置步骤](docs/SETUP.md)准备 Docker 镜像和自己的 SEC 联系信息。首次建议使用模拟模式，无需模型密钥。配置完成后，Windows 的五个启动器优先使用项目内的 `.venv`。

已配置本机应用先用 `python scripts/history_services.py status` 查看状态。生产入口统一使用 `history_services.py`；`stage7_services.py` 仅作为其基础模块保留，不要另起 S5/S7 服务争用 8080。启动参数、镜像与私有配置条件见 [启动与演示](docs/DEMO.md)，历史工件位置见 [归档说明](docs/ARCHIVE.md)。真实模式下提交研究会访问数据源并调用模型，不能用生产任务代替离线演示或独立验收。

## 代码与证据

| 位置 | 内容 |
| --- | --- |
| `cmd/`、`internal/` | Go Runtime、任务/预算/工件、API、Docker 管理与网页 |
| `python/` | 数据适配、财务计算、模型工作流、Worker 与受限工具 |
| `contracts/`、`tests/python/` | 共享协议、固定样例和回归测试 |
| `scripts/`、`deploy/` | 构建、启动、隔离验证与依赖锁 |
| `docs/adr/`、`docs/SETUP.md` | 设计决策与从零配置运行说明 |

[需求范围](docs/PRD.md) · [验证台账](docs/VALIDATION.md) · [许可与第三方归属](THIRD_PARTY_NOTICES.md) · [开源复用边界](docs/OPEN_SOURCE_REUSE.md)

这是个人本机项目。三市场每次各一家公司仅是固定冒烟样本；不能据此声称金融分析准确率、泛化成功率或生产规模可靠性。所有失败、回滚与历史版本保留。旧 README 全文已按字节保存至 [历史页](docs/history/README-before-reading3-20261026.md)；内部交付索引与归档哈希记录未随公开仓库发布。
