# 从零配置与运行 FinRun

本文面向首次 clone 本仓库的使用者。目标是说明**仓库里有什么、还缺什么、按什么顺序补齐才能把 8080 应用跑起来**。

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
| 验证工件与测试夹具 `artifacts/` | **否** | 运行时会自动创建输出目录；全量回归需另备夹具 |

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

Agent 镜像的构建脚本要求 `.cache/s4-agent-wheels/` 内是**固定版本的 Linux CPython 3.12 wheel 全集**（`deploy/requirements-agent.txt`）。仓库不含该缓存，可联网生成：

```powershell
python -m pip download --only-binary=:all: --platform manylinux2014_x86_64 --implementation cp --python-version 312 --abi cp312 --dest .cache/s4-agent-wheels -r deploy/requirements-agent.txt
```

> 此命令为环境准备建议，本项目未在当前环境验证其与构建脚本的逐包一致性；脚本会校验每个 wheel 的 name/version 与 `requirements-agent.txt` 精确匹配，不一致会报 `Main dependencies differ from the selected versions`。

## 5. 构建镜像

按依赖顺序执行（每条成功后用 `docker images` 记下完整镜像 ID）：

```powershell
python scripts/build_history_data_image.py --prepare    # 联网下载 SDK wheels 并构建 finrun-data:history-<uid>
python scripts/build_agent_image.py --stage HISTORY      # finrun-agent:history-<uid>
python scripts/build_runtime_image.py --stage HISTORY    # finrun-runtime:history-<uid>
docker build -f deploy/Dockerfile.tools -t finrun-tools:s6 .
docker build -f deploy/Dockerfile.data  -t finrun-data:s6 .
docker tag <上面构建出的 agent 镜像> finrun-agent:s6
```

`deploy/Dockerfile.tools` 与 `Dockerfile.data` 是可直接联网构建的常规路径（前者只复制 Python 源码，后者用带 hash 的 `requirements-data.lock` 安装依赖），不依赖本地 wheel 缓存。`finrun-tools:s6` 与 `finrun-agent:s6` 是 `history_services.py:95-96` 启动前会 `image inspect` 的固定标签；后者不会被实际启动，打标签即可满足校验。

> `build_runtime_image.py` 用 `GOPROXY=off` 交叉编译 Linux ELF，因此第 3 节的 `go.ps1 mod download` 必须先成功。

## 6. 生成本机私有配置

```powershell
Copy-Item .env.example .env
Copy-Item .env.sec.local.example .env.sec.local
```

- `.env`：`DEEPSEEK_API_KEY` 等密钥字段保持为空即可跑 `mock` 模式；`live` 模式需填入有效 Key，并且**会产生真实外部模型请求**。`.env.example:3` 注明 Go 二进制不自动加载 `.env`，实际由 `history_services.py:46-63` 注入容器。
- `.env.sec.local`：必须填写 `SEC_USER_AGENT`（SEC 公开接口身份声明）。启动时会导入 `finrun_data.history_provider.sec_user_agent`，缺失会抛 `SEC_CONFIG_REQUIRED`（`history_services.py:121`）。
- `.cache/history-services.json`：由 `start` 自动生成，包含本次部署的容器/卷/镜像 ID、DSN 与随机口令。不要提交、不要复用他人的文件。

## 7. 启动与验证

```powershell
python scripts/history_services.py status
python scripts/history_services.py start --data-image <data-image-id> --worker-image <agent-image-id> --runtime-image <runtime-image-id> --model-mode mock
```

首次启动也可以自动选取源码一致且镜像在本机存在的成功构建记录。未找到时需要显式指定镜像。需要公告核查时，准备宿主侧 PyMuPDF 等[公告依赖](implementation/cashflow-investigation-guide.md)，在首次 start 或后续 restart 时加入 `--enable-filings` 使用默认独立目录。已有自定义目录的配置沿用原路径。

`status` 返回实际的本机服务状态。未配置时为 unconfigured，已停止为 stopped，已清理为 cleaned。就绪时还需查看公告、目录及版本警告。自动化请使用 JSON 中的 ready 和 fully_ready，人工检查可加 `--pretty`。状态检查不调用模型。

`start` 会创建项目网络、3 个命名卷、PostgreSQL、finance-data 与 Runtime 容器，并轮询 PG 与 `/healthz`；只有 Runtime 把 `127.0.0.1:8080` 暴露到宿主。启动后验证：

```powershell
curl http://127.0.0.1:8080/healthz
```

浏览器打开 `http://127.0.0.1:8080/`，`GET /v1/me` 会自动建立本机会话，无需登录。日常停止用 `stop`，重启用 `restart`，操作前可通过 `status` 检查。只有需要移除本部署的容器和网络时才使用 `cleanup`，保留数据库、报告与缓存卷。

`--model-mode live` 需要有效模型配置；提交研究会访问外部数据源并调用模型，不能用生产任务代替离线演示或独立验收。

## 8. 代码验证命令与已知限制

```powershell
./scripts/go.ps1 build ./...
./scripts/go.ps1 vet ./...
./scripts/go.ps1 test ./...
python -m unittest discover -s tests/python -p 'test_*.py'
```

- 本仓库不含本机 `artifacts/`。缺少历史文件时，完整 Go 回归有 8 项因找不到文件失败，部分 Python 测试也依赖本机归档。当前 Go 回归涉及 `artifacts/validation/` 下的 `canary-input-adaptation-20261116`、`report-b28-offline-20261025T104531Z/reports-final` 和 `agent-a28-reading3-live-20261026T083756Z-132e59/reader-preview`。无归档时可执行下面的核心测试。
- 需要真实 PostgreSQL 的 Go 测试用 `FINRUN_TEST_DSN` 门控，未配置时 **skip 不等于通过**；需要真实 Docker / 真实模型的测试另有显式批准环境变量与不可变 approval 文件。
- 主机侧缺少 `jsonschema`、`httpx`、`pydantic` 等开发依赖时会产生导入错误；请用已安装这些依赖的 Python 环境运行单测。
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
