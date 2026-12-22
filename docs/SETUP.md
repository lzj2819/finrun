# 从零配置与运行 FinRun

只想跑测试时，先执行 [README 的公开测试命令](../README.md#开发与运行)。以下部署命令在 Windows x64、PowerShell 7 下从仓库根目录执行。请先创建并安装项目虚拟环境，随后在当前 PowerShell 窗口执行 `./.venv/Scripts/Activate.ps1`，或把后续命令中的 `python` 换成 `./.venv/Scripts/python.exe`。

## 1. 仓库包含与不包含的内容

| 类别 | 是否在仓库 | 说明 |
|---|---|---|
| Go 控制面源码 `cmd/`、`internal/` | 是 | 含 `internal/artifacts/`，它是生产必需包 |
| Python 源码 `python/`、`contracts/`、`tests/`、`deploy/` | 是 | 含全部共享 JSON Schema 与受控 fixture |
| 启动、构建、验证脚本 `scripts/` | 是 | 统一入口 `history_services.py` |
| 产品/架构/ADR/演示文档 `docs/` | 是 | 内部验证台账 `docs/evidence/` 与活跃工作记录不在仓库 |
| 配置模板 `.env.example`、`.env.sec.local.example` | 是 | 密钥字段均为空占位符 |
| 第三方许可 `THIRD_PARTY_NOTICES.md`、`LICENSES/` | 是 | 自有代码许可见仓库根 `LICENSE` |
| Docker 镜像 | **否** | 必须自行构建或本地已有 |
| 离线 Python wheel 缓存 | **否** | 首次构建需联网 |
| Go 工具链 `.tools/` | **否** | 由 `bootstrap-go.ps1` 下载；见第 3 节 |
| 私有配置 `.env`、`.env.sec.local`、`.cache/history-services.json` | **否** | 需自行生成，绝不提交 |
| 公开测试数据 | 是 | `contracts/fixtures/` 和 `internal/runtimeapp/testdata/` 支持默认回归 |
| 本机验证工件 `artifacts/` | 否 | 部署和实验按需创建，历史实验另需对应归档 |

**已有部署**可以直接双击根目录的 FinRun.cmd 或运行 `python scripts/history_services.py start --pretty`。已有配置会被复用，真实模型和已启用的订阅设置保持不变。详见[服务管理及公司搜索](implementation/local-services-and-search.md)。

## 2. 前置条件

- Docker Desktop 且切换到 **Linux containers**；`docker context inspect` 的 endpoint 必须是本机引擎（构建脚本会校验）。
- Windows x64 + PowerShell（项目验证环境），或 Linux/macOS 自行安装 Go ≥ 1.25（`go.mod:3`）。
- Python 3.12+（主机侧跑服务脚本与单元测试；项目曾用 Python 3.14 跑全量单测）。
- **可联网**：首次需要下载 Go 官方包、Python wheels、Go 模块与基础镜像。完整离线构建不是本仓库当前能力。

## 3. 准备 Go 工具链与模块缓存

Windows x64：

```powershell
./scripts/bootstrap-go.ps1        # 下载约 79MB 官方包并校验 SHA256，解压到 .tools/go1.27.2/
./scripts/go.ps1 mod download     # 联网填充 .cache/go-mod；构建脚本使用 GOPROXY=off
```

其他平台：`bootstrap-go.ps1:16-18` 只支持 Windows x64，需自行安装 Go 并确保 `go build ./...` 可用；`go.ps1` 是 PowerShell 包装器，Linux/macOS 可直接使用系统 `go` 命令。

## 4. 准备基础镜像与 Python 依赖

```powershell
docker pull python:3.12-slim@sha256:57cd7c3a7a273101a6485ba99423ee568157882804b1124b4dd04266317710de
docker pull postgres:16-alpine
```

基础镜像 digest 记录在 `deploy/base-image.json`，构建脚本会用 `docker image inspect` 校验其 ID 与平台（`linux/amd64`）。若该 digest 已不可拉取，需要更新 `base-image.json` 与两个 Dockerfile 的 `FROM`，否则校验会拒绝构建。

下载三组 Linux CPython 3.12 依赖。命令使用当前 Python 环境中的 pip 获取 Linux 安装包，存放在项目缓存中。

```powershell
python -X utf8 -B scripts/prepare_history_wheels.py
```

| 缓存目录 | 用途 | 版本锁 |
| --- | --- | --- |
| `.cache/s2-wheels` | 数据服务进程 | `requirements-data.lock` |
| `.cache/s4-agent-wheels` | 研究进程 | `requirements-history-agent.lock` |
| `.cache/history-linux-wheels` | 数据源 SDK 的独立环境 | `requirements-history-sdk-linux-py312.lock` |

脚本只补齐缺失依赖。对仅提供源码的 jsonpath 0.82.2，脚本校验源码和构建工具的哈希，在本机禁网的临时 Linux 容器内构建，再核对产物。已使用的旧包与可重复构建的新包均有明确的哈希。若出现重复或不匹配的 wheel，先把对应目录移到项目外保留，再重新执行准备命令。

## 5. 构建镜像

依次执行以下命令，每步确认成功后再继续。前三条命令会在本机写入构建记录，服务管理器可以自动查找与本地源码一致的镜像。

```powershell
python -X utf8 -B scripts/build_history_data_image.py
python -X utf8 -B scripts/build_agent_image.py --stage HISTORY
python -X utf8 -B scripts/build_runtime_image.py --stage HISTORY
docker build -f deploy/Dockerfile.tools -t finrun-tools:s6 .
```

首次安装还需要兼容标签 `finrun-agent:s6`。在尚未设置该标签的新环境中，将第二条命令返回的完整 `image_id` 粘贴到下面的提示中。已有部署保留原标签。

```powershell
$agentImage = Read-Host '输入刚构建的 Agent 镜像 ID，含 sha256 前缀'
docker tag $agentImage finrun-agent:s6
```

`build_runtime_image.py` 使用本地 Go 工具链离线交叉编译 Linux 程序。第 3 节的模块下载需要成功。单独构建数据镜像时可以用 `python scripts/build_history_data_image.py --prepare` 补齐数据进程和 SDK 两组依赖。

## 6. 生成本机私有配置

```powershell
if (-not (Test-Path .env.sec.local)) { Copy-Item .env.sec.local.example .env.sec.local }
```

- 在 `.env.sec.local` 中填写 `SEC_USER_AGENT`，包含应用名称与自己的真实联系邮箱。正常部署的数据服务需要该身份声明。公开回归测试无需此文件。
- 模拟模式不要求模型配置。启用付费模型前再从 `.env.example` 创建本机 `.env` 并填写密钥。不要将私有文件发给他人。
- `.cache/history-services.json`：由 `start` 自动生成，包含本次部署的容器/卷/镜像 ID、DSN 与随机口令。不要提交、不要复用他人的文件。

## 7. 启动与验证

```powershell
python scripts/history_services.py status
python scripts/history_services.py start --model-mode mock --pretty
```

如自动发现失败，可以在 start 命令中使用 `--data-image`、`--worker-image`、`--runtime-image` 分别传入第 5 节构建得到的三个完整镜像 ID。需要公告核查时，准备宿主侧 PyMuPDF 等[公告依赖](implementation/cashflow-investigation-guide.md)，在首次 start 或后续 restart 时加入 `--enable-filings` 使用默认独立目录。已有自定义目录的配置沿用原路径。

`status` 返回实际的本机服务状态。未配置时为 unconfigured，已停止为 stopped，已清理为 cleaned。就绪时还需查看公告、目录及版本警告。自动化请使用 JSON 中的 ready 和 fully_ready，人工检查可加 `--pretty`。状态检查不调用模型。

`start` 会创建项目网络、3 个命名卷、PostgreSQL、finance-data 与 Runtime 容器，并轮询 PG 与 `/healthz`；只有 Runtime 把 `127.0.0.1:8080` 暴露到宿主。启动后验证：

```powershell
Invoke-RestMethod http://127.0.0.1:8080/healthz
```

浏览器打开 `http://127.0.0.1:8080/`，`GET /v1/me` 会自动建立本机会话，无需登录。日常停止用 `stop`，重启用 `restart`，操作前可通过 `status` 检查。只有需要移除本部署的容器和网络时才使用 `cleanup`，保留数据库、报告与缓存卷。

`--model-mode live` 需要有效模型配置；提交研究会访问外部数据源并调用模型，不能用生产任务代替离线演示或独立验收。

## 8. 代码验证命令与已知限制

```powershell
./scripts/go.ps1 build ./...
./scripts/go.ps1 vet ./...
./scripts/go.ps1 test -count=1 ./...
python -X utf8 -B -m unittest discover -s tests/python -p 'test_*.py' -v
```

- 新克隆无需创建 `artifacts/`。8 个旧 Go 测试使用 Python 生成的公开样本。已有历史实验目录时，缺文件、摘要或导出内容不一致仍会失败。Python 读取三市场公开输入，只对依赖未公开历史实验的用例明确标注跳过。
- 本机要严格复查时，先设置 `$env:FINRUN_REQUIRE_ARCHIVES='1'`，重跑上述命令，再用 `Remove-Item Env:FINRUN_REQUIRE_ARCHIVES` 恢复默认模式。严格模式要求相关归档目录存在，不能替代真实数据库、容器或付费模型的独立验收。
- 需要真实 PostgreSQL 的 Go 测试用 `FINRUN_TEST_DSN` 门控，未配置时 **skip 不等于通过**；需要真实 Docker / 真实模型的测试另有显式批准环境变量与不可变 approval 文件。
- 主机依赖见 [requirements-test.txt](../deploy/requirements-test.txt)，与部署镜像的 Linux 环境独立。
- 项目验证环境为 Windows + Docker Desktop Linux containers；Linux/macOS 主机、Kubernetes / MicroVM 执行后端未在代码中提供实现。

## 9. 运行边界

产品只输出已获准的财务事实、有限组合关系和待核实项，不生成投资建议、估值预测或未经证实的经营原因（`README.md`、`docs/PRD.md`）。数值保留原币、实际财期与累计/TTM/期末存量区分，缺失输出 `unknown` 并保留原因，不补零、不猜财年。

## 公开样本复验

以下检查使用仓库内的受控样本。先按前文配置 Go、Python 依赖。浏览器检查需安装 Node.js、Playwright 与 Chromium，可用 FINRUN_PLAYWRIGHT_MODULE 和 FINRUN_CHROMIUM_EXECUTABLE 指定路径。浏览器脚本拦截接口，使用本地模拟响应，不需要启动 8080，不发送真实研究请求。

```powershell
./scripts/go.ps1 build ./...
./scripts/go.ps1 vet ./...
./scripts/go.ps1 test -count=1 -run '^(TestCompany|TestBriefReader5|TestBriefComparison|TestBriefCashflow|TestQuick|TestDisclosureOverlay|TestSameStage|TestHistoryFailure|TestResearchSummary|TestDirectory|TestEarningsBridge|TestProfitTransitions|TestComparisonRejects|TestCashGap|TestWeeklyAndUnmatched|TestNoGrowthSpeed|TestResearchValue|TestDisclosureVerification|TestVerifiedDisclosure|TestCompressedProfile|TestNonCalendarHK|TestCNVerifiedIndustry|TestResearchBudgetRejects)' ./internal/history ./internal/runtimeapp ./internal/taskstore
python -X utf8 -B -m unittest discover -s tests/python -p 'test_disclosure*.py'
python -X utf8 -B -m unittest discover -s tests/python -p 'test_history_control.py'
python -X utf8 -B -m unittest discover -s tests/python -p 'test_history_source_boundaries.py'
python -X utf8 -B -m unittest discover -s tests/python -p 'test_research28_budget.py'
node scripts/check_research_workspace.cjs
node scripts/check_company_workspace.cjs
node scripts/check_cashflow_investigation_browser.cjs
```

公告测试中的本地冻结快照回放在缺少快照时跳过。浏览器输出保存在本机 artifacts/validation 目录。以上检查不覆盖真实模型、联网取数和长期订阅调度。
