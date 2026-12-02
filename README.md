# FinRun：财报研究与任务运行管理

面向沪深、港股、美股非金融公司的本地财报研究项目。Go 管理任务、预算、隔离执行与持久化；Python 获取和标准化财务数据、运行 Planner → Analyst → Reviewer → Interpreter，并由程序生成可核对的报告。

当前生产链为 **3.2 / reading-policy 5.0**，使用 Planner、Analyst、Reviewer、Interpreter 四角色；Interpreter 只选择程序生成的关系，不能自由书写派生数值。reading5提供论证式主旨、关键发现、同源指标/图表和证据manifest。每个 history research run 最多 7 次发送预留、15 分钟活动预算。当前实施状态和验证边界以 [STATUS](docs/STATUS.md) 与 [VALIDATION](docs/VALIDATION.md) 为准。应用入口为 [本机生产网页](http://127.0.0.1:8080/)，历史真实只读演示及原始工件已按 [归档说明](docs/ARCHIVE.md) 移到项目外保存。

## 能展示什么

- 冻结输入、原币、严格累计/TTM/同比与 unknown，不补零、不猜财年。
- 模型选择合法结构，程序核验数值、证据、逐题覆盖及父稿；Reviewer 只输出审查决定。
- 每个 history research run 最多 7 次发送预留、15 分钟活动预算；暂停/恢复累计计数，未知模型结果不自动重发。
- 不可变 JSON/Markdown 工件、owner/run 隔离、检查点与关联重试；新版网页、Markdown 和带图 ZIP 同源。
- 订阅监测保留独立固定版本与去重/基准事务；不将其误称为当前四角色报告链。

项目只输出已获准的财务事实、有限组合关系与待核实项；不提供投资建议、经营原因猜测或估值预测。金融企业目前仅展示数据。

## 先看离线演示

已有报告与演示不会自动调用模型。按 [演示说明](docs/DEMO.md) 启动只绑定 localhost 的静态预览；其中模拟报告与真实报告派生展示分别标识。静态演示不需要启动生产服务。

[当前架构图](docs/CURRENT_ARCHITECTURE.md) · [可复现评测](docs/evaluation/README.md) · [故障案例与项目贡献](docs/PROJECT_EVIDENCE.md)

## 开发与运行

**首次 clone 请先阅读 [从零配置与运行](docs/SETUP.md)**：本仓库不含 Docker 镜像、离线 wheel 缓存、Go 工具链与私有配置，需要按文档顺序联网准备后才能启动 8080 应用。

在仓库根目录 PowerShell 执行：

```powershell
./scripts/bootstrap-go.ps1
./scripts/go.ps1 build ./...
./scripts/go.ps1 test ./...
./scripts/go.ps1 vet ./...
python -m unittest discover -s tests/python -p 'test_*.py'
```

完整容器验收另需 Docker Desktop Linux containers、预备镜像及隔离 PostgreSQL。普通单元测试中的 opt-in skip 不代表这些集成检查已执行。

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
