# FinRun 全目录清理审计报告（只读，待确认）

日期：2026-11-14

> 本报告只提出候选，不表示已经删除任何内容。只有用户明确选择的范围才会进入后续删除步骤。

## 1. 覆盖范围与方法

- 已遍历项目根目录全部 **66,344 个普通文件**，合计 **8,501,436,669 字节（约 8.50 GB）**。
- 遍历错误 0，符号链接 0。Docker 镜像、容器和命名卷不在项目目录内，不属于本次清理范围。
- 已建立逐文件路径、大小、类型和时间清单，并对现役源码、启动脚本、配置、文档引用和代表性工件进行审查。
- 第三方依赖、缓存、二进制和大型证据采用完整清单、来源/引用核验、代表性阅读及精确重复散列分析；不将“扫描文件名”冒称为逐字理解全部内容。
- 私有配置只按文件名和用途分类，不展示秘密值。

完整机器清单位于 `.cache/cleanup-audit-20261114/`；该目录是本次新生成的审计输出，删除缓存时不应误当作项目历史证据。

## 2. 当前必须保护的边界

- 当前正在运行的是 S7 Runtime、Data、PostgreSQL，网页为 `http://127.0.0.1:8080`。
- 保留 `.cache/s7-validation.json`，否则现役 S7 启动、重启和清理脚本无法识别所属资源。
- `.cache/history-services.json` 是另一套现役文档所述 `history_services.py` 的私有配置；在统一生产入口前保留。
- 保留 `.env`、`.env.sec.local` 等私有配置，不公开、不移动到公开证据目录。
- 不处理任何 Docker 容器、镜像或命名卷，避免破坏当前服务及历史账本。
- 保留 `cmd/`、`internal/`、`python/`、`contracts/`、`tests/`、`deploy/`、现役 `scripts/`、`go.mod`、`go.sum`、许可和第三方归属文件。

### 发现的入口不一致

`AGENTS.md` 和 S7 文档把 `stage7_services.py` 作为当前入口，而当前 `README.md` 要求生产统一使用 `history_services.py`，且不要另起 S7。需要用户确认最终保留哪一套生产入口；在此之前不能将任何一套判为无用。

## 3. 顶层体积

| 路径 | 文件数 | 字节数 | 初步性质 |
|---|---:|---:|---|
| `.cache` | 36,371 | 6,003,113,709 | 缓存、构建副本、私有配置、历史备份混合 |
| `artifacts` | 11,891 | 1,742,305,737 | 验证证据、验收材料、报告工件 |
| `tmp-art-check` | 338 | 364,840,996 | 名称是临时目录，实际含真实冻结输入与归属收据 |
| `.tools` | 15,659 | 326,164,965 | 当前 Go 工具链及旧安装包 |
| `tmp-runtime-bin` | 1 | 21,937,096 | 临时 Linux Runtime 二进制 |
| `contracts` | 120 | 14,505,002 | 共享合同与固定样例 |
| `docs` | 442 | 13,759,460 | 当前文档、历史设计、证据索引、学习材料 |
| `python` | 576 | 5,547,175 | Python 源码及缓存 |
| `scripts` | 377 | 3,875,003 | 构建、启动、验证脚本 |
| `tests` | 260 | 2,961,140 | Python 测试 |
| `internal` | 236 | 1,522,441 | Go 源码及测试 |

## 4. 第一档：可再生成内容，优先考虑清理

以下内容不影响已经构建并正在运行的镜像，但可能影响下次构建、离线复现或历史证据的本地复核。不能只按“缓存”二字判断，需按用户对离线能力的选择执行。

| 路径/类别 | 字节数 | 删除影响与建议 |
|---|---:|---|
| `.cache/upstream/` | 2,434,656,063 | AKShare、EdgarTools 等第三方源码克隆和测试数据，不是生产依赖。可重新克隆；保留 `LICENSES/` 和归属文档后可删。 |
| `.cache/history-data-build-*` | 946,013,826 | 历次数据镜像构建上下文，含复制源码和 wheel。当前镜像不依赖这些目录，可删。 |
| `.cache/history-agent-build-*` | 728,332,831 | 历次 Agent 镜像构建上下文。当前镜像不依赖，可删；旧证据若要求原地复核文件会受影响。 |
| `.cache/s4-agent-build-*`、`s5-agent-build-*`、`s6-agent-build-*` | 426,631,268 | 旧阶段构建副本，可删；同样需接受历史原地复核能力下降。 |
| `.cache/go-build/`、`.cache/go-mod/` | 633,376,582 | Go 构建和模块缓存，可重建。`build_runtime_image.py` 使用 `GOPROXY=off`，删除 go-mod 后需先联网恢复模块，否则无法离线重建。 |
| `.cache/sdk-evaluation-venv/` | 364,775,078 | SDK 评测虚拟环境，不是生产环境；删除后评测脚本需重建环境。 |
| `.cache/runtime-image-context/` | 21,948,320 | 本次 Runtime 构建生成的临时上下文，当前镜像已完成，可删。 |
| `.cache/runtime-linux` | 21,927,785 | 当前构建生成的 Linux 二进制副本，可重新编译。 |
| `tmp-runtime-bin` | 21,937,096 | 根目录临时 ELF 二进制，无活跃引用，可删。 |
| `.cache/alias-runtime-build-89c889b15641.exe` | 20,985,856 | 已移除登录别名功能的旧 Windows 构建，明确过时，可删。 |
| `.cache/datafetch.exe`、`finrun-history.exe`、`toolcheck.exe`、`finrun-sandbox.test.exe` | 46,905,344 | 可重新构建的 Windows 可执行文件，非当前容器运行依赖。 |
| `.tools/go1.27.2.windows-amd64.zip` | 79,008,081 | Go 安装包。保留已解压工具链时可删；bootstrap 在工具链存在时不再读取该 ZIP。 |
| `debug.log` | 3,918 | 旧 Chrome DNS/Vulkan 日志，无业务价值，可删。 |
| `artifacts/validation/a1a-staging-test-ej9fwxu9/` | 414,016 | 39 个文件均与当前 `python/` 对应源码逐字节相同，无 manifest，现役文件及验证证据均未引用；属于可删除的暂存副本。 |
| `python/`、`scripts/`、`tests/` 下的 `__pycache__` / `.pyc` | 7,611,523 | Python 字节码缓存，可按需重新生成；删除不影响源码。其他区域的 pycache 已随上游、虚拟环境等父目录计算，不重复计数。 |
| 根目录 6 个空 `tmp*` 目录 | 0 | `tmp6nely_cu`、`tmp85zekkas`、`tmphgd3pmu0`、`tmpll070txm`、`tmpoxvhwgk_`、`tmpqak9uznw`，可删。 |

上述可再生成候选、暂存源码副本和现役目录 Python 字节码合计 **5,754,527,587B（约 5.75 GB）**。这是优先清理池，不等于已经获得删除授权。

### 不建议直接删除的工具链

`.tools/go1.27.2/go/` 是当前 `scripts/go.ps1` 和 Runtime 构建使用的 Go 工具链。虽然可以重新安装，但若目标是保持立即可构建，应保留；只删除旧 ZIP 安装包。

## 5. 第二档：离线复现缓存，由用户决定是否保留

| 路径 | 字节数/性质 | 保留或删除的影响 |
|---|---|---|
| `.cache/history-linux-wheels/`、`.cache/s4-agent-wheels/` | 153,449,642 | 离线数据/Agent 镜像构建输入。保留可离线复现；删除后需重新下载。 |
| `.cache/s2-wheels/` | 3,562,189 | S2 和数据镜像离线构建输入，`build_history_data_image.py` 会复制它。建议与离线 wheel 一起保留。 |
| `.cache/history-data/` | 63,962,906 | 真实历史数据缓存、失败记录和身份元数据。不是当前 S7 命名卷，但可用于离线复核；建议归档后删除，而非当普通缓存。 |
| `.cache/go-mod/` | 201,969,302（已含于上文） | 若只保留一项离线能力，建议优先保留它和上述 wheel；可单独删除 go-build 释放其余空间。 |

## 6. 第三档：先归档，明确放弃证据/报告后才删除

| 路径 | 字节数 | 为什么不能直接当垃圾 |
|---|---:|---|
| `artifacts/validation/` | 1,479,740,148 | 大量验证清单、原始日志、截图、模型与故障证据；项目惯例要求保留失败记录，且当前文档引用这些路径。 |
| `artifacts/acceptance/` | 209,333,270 | 验收工件与财务证据，删除会破坏可复核性。 |
| `artifacts/history/` | 53,213,118 | 历史报告/冻结对象，不是普通临时文件。 |
| `tmp-art-check/` | 364,840,996 | 抽查确认含真实 `history-freeze.1.0` 收据、owner/run/input_hash、原始响应和冻结输入。名称虽为 tmp，仍是研究证据。 |
| `.cache/agent-*-live-artifacts/` | 36,504,231 | 各版本真实模型验收工件副本，涉及报告和预算核查。 |
| `.cache/history-before-*.dump` | 约 9.5 MB | 数据库回滚备份，已被交付证据明确引用。 |
| `.cache/history-services-before-*.json` | 小 | 私有配置备份，被交付证据引用，且可能含敏感配置；只能安全归档，不能公开。 |
| `.cache/agent-*.json`、live approval 配置 | 小 | 真实模型运行/预算账本相关私有配置，删除前需确认不再需要对账。 |
| `.playwright-mcp/` | 187,033 | 含真实模型报告和浏览器验收记录，属于历史证据。 |
| `.firecrawl/` | 164,380 | 被 `docs/research/jobs-public.md` 明确引用，是岗位调研原始材料；删除需同步归档或修改文档。 |
| `.workbuddy/` | 10,287 | 保存项目讲解手册进度和技术笔记，不是应用依赖，但有用户工作价值。 |
| `task_plan.md`、`progress.md`、`findings.md` | 约 472 KB | 当前规划与历史决策记录，清理期间仍使用；可在最后归并归档，不宜中途删除。 |

### 精确重复文件分析结果

已对所有“大小相同且至少两个路径”的文件计算 SHA256：

- **3,238 组、18,354 个文件**，理论重复空间 **2,734,399,484B**，散列错误 0。
- 其中 **2,044,508,051B** 来自镜像构建上下文与 wheel，已经包含在第一档估算中，不能重复计入释放空间。例如同一 pyarrow wheel 有 8 份、重复部分 377,523,524B；同一 zstandard wheel 有 52 份、重复部分 282,896,643B。
- `artifacts` 相关重复理论值 511,261,292B，但大量路径被交付索引或演示引用，不能直接删除。
- `tmp-art-check` 相关重复理论值仅 19,203,496B；其约 364.84MB 总量的大部分并未证明是其他证据的副本，因此仍需归档。
- 完整分组在 `.cache/cleanup-audit-20261114/duplicates.json`。

重复散列只证明内容相同，不证明路径无意义。即使同一报告在 `.cache`、`tmp-art-check` 和 `artifacts` 中各有一份，也必须先检查交付索引、收据和复现脚本引用，再决定删除哪一份。重复分析结果用于辅助归档，不作为自动删除依据。

### 未计入优先池的其他测试临时目录

另有 S2/S3/S6 构建测试临时目录、S4～S6 Agent 测试目录及 `.cache/tmp*`，合计 **89,058,666B**。这些内容可随对应历史验收组归档清理，但未纳入前述 5.75GB 优先池，避免在引用检查前扩大直接删除范围。

## 7. 现役源码、脚本和文档的处理原则

- 现役源码和共享合同不能仅因存在旧版本目录就删除；恢复旧 run 时可能仍需旧工作流和旧 schema。
- S3–S7 的历史启动/验证脚本不能仅因“阶段已结束”就删除；它们与历史证据和复现说明相连。若只保留当前生产，可将整组历史脚本与对应文档一起归档，而不是零散删几个文件。
- `docs/` 体积仅约 13.8 MB，删除收益很小。优先保留当前需求、架构、状态、验证、ADR 和证据索引；学习/演示材料可按用户需要单独归档。
### 已确认的现役文档漂移：应校正，不是删除

当前 ADR-0033、`interpretation-layer-20261108.md` 和实际预算代码已明确实现 era `research-nodes.3.1`、第四角色 `interpreter`、每 run 最多 7 次发送、history research 15 分钟；以下入口仍停留在旧事实：

| 路径 | 过时内容 | 建议 |
|---|---|---|
| `README.md` | 仍写“当前生产为 2.8 / reading3” | 保留主索引并更新当前版本、角色和预算；旧 2.8 内容可链入历史页。 |
| `docs/CURRENT_ARCHITECTURE.md` | 架构图和责任表只有三角色，写每 run 6 次发送、600 秒 | 保留并补 Interpreter、3.1、7 次发送、15 分钟及新证据链接。 |
| `docs/implementation/s7-deploy.md` | 仍是现役启动说明，但写每 run 6 次发送 | 保留并校正；同时解决与 README 的生产入口冲突。 |
| `docs/DEMO.md` | 固定 2.8 真实演示与“本轮已上线”容易混淆为当前 3.1 | 保留，但明确它是版本固定的历史演示。 |
| `docs/RESUME.md` | 主要覆盖 S7，未覆盖后续 2.8～3.1 | 保留；用于当前求职材料前补充或更新。 |
| `docs/PROJECT_EVIDENCE.md` | 部分当前能力需随 3.1 更新 | 保留并校正证据链接，不能删除旧故障案例。 |

### 历史文档与合同的结论

- `docs/PROJECT_BLUEPRINT.md`、初始 `docs/ARCHITECTURE.md`、早期交接/候选/未批准初稿可从**现役导航**撤下，但只能完整归档、记录 SHA256、修正链接后移除现役副本，不能直接销毁。
- 失败实验、付费授权、未知预留、TLS/供应商故障、回滚记录和 `docs/evidence/` 均默认保留。后续成功不能覆盖这些事实。
- S0～S7 阶段文档和 `research_v21`～`research_v28` 合同/fixture 仍承担旧 run 恢复、回放和证据复现，不因当前为 3.1 而删除。
- `contracts/drafts/` 和 experimental schema 仍被测试或编译器引用，本次没有确认任何共享合同可直接删除。
- `artifacts/validation/a1a-staging-test-ej9fwxu9/` 已核实为 39 个当前 Python 源码的逐字节副本，无 manifest、无现役或证据引用，414,016B，可删除；已移入第一档表格。

### 明确过时的旧登录验收脚本：归档或改写

当前 `GET /v1/me` 已自动建立会话，`POST/DELETE /v1/sessions` 和登录 DOM 均已删除。下列脚本仍使用旧接口、`user_a_token/user_b_token` 或旧登录控件，原样运行会失败：

- `scripts/drive_s7_smoke.py`：最明确的单个归档/改写候选；还会提交 live sample，不能为清理而试跑。
- `scripts/check_stage7_web.cjs`：仍查找 `logout`、`access-token`、`login-form`；需与依赖它的 stage5/stage6 DOM 套件一起归档或更新。
- History 验收组：`check_history_controls.py`、`check_history_faults.py`、`check_history_hk_upgrade.py`、`check_history_live.py`、`check_history_monitors.py`、`check_history_primary.cjs`、`check_history_primary_state.py`、`check_history_report_web.cjs`、`check_history_research.py`、`check_history_retry.py`、`check_history_web.cjs`、`prepare_history_live_review.py`、`check_reading3_post_cutover.py`、`check_workspace_pages.cjs`。
- Release/cutover 组：`cutover_reading3.py`、`cutover_research27.py`、`cutover_research28.py`、`cutover_research28_recovery.py`、`check_research25_release_gate.py`、`check_research26_release_gate.py`、`check_research27_release_gate.py`、`check_research27_post_cutover.py`、`check_research28_post_cutover.py`。

这些文件与历史镜像、部署操作和证据相连，不能为验证清理效果而运行。建议整组归档；需要当前复验的，改为 `GET /v1/me` 自动会话后再保留。

### 局部死代码与维护候选

- `scripts/history_services.py` 的 `BASE_LOAD=base.load_config` 只有赋值、没有读取，可局部删除，不影响 monkey patch。
- `internal/runtimeapp/runtime.go` 的 `UserAToken/UserBToken` 仍被旧 Go 测试赋值，不能在未改测试时直接删字段；可统一删除兼容字段及测试赋值，行为不受影响。
- 私有 `.cache/s7-validation.json` 仍有 `user_a_token/user_b_token` 键，`.cache/history-services.json` 还留有 `access_token_aliases`。这些值已不再被 Runtime 使用，应在备份私有配置后按键清理，不能公开其值。
- `scripts/check_research_acceptance.py` 的模块清单未纳入 interpretation、positions、fairness 等新测试，应更新覆盖范围，不能删除后宣称当前全量验收。
- `scripts/build_agent_ui_fixture.py` 未发现命名引用，可归档；但其手工用途和生成物需先确认。
- S1～S6 服务/验证脚本、`cmd/datafetch`、`cmd/toolcheck`、`python/finrun_probe` 和历史 Compose 可整组归档，不能直接当无引用垃圾删除。
- `python/finrun_agent/evidence_*.py`、SEC/原文实验链、source_mapping 系列虽不在生产运行闭包内，仍有测试和实验证据，不能判死；更适合调整生产镜像允许列表，而不是删除源码。

## 8. 建议的清理套餐（待用户选择）

### A. 保守清理：只处理已量化的可再生成内容

预计释放约 **5.75 GB**。不主动删除验证证据、历史报告、真实模型账本、私有配置、离线 wheel 或现役源码。Go 模块缓存是否包含在此套餐中，需要用户确认接受下次联网恢复依赖。

### B. 保留离线构建能力的清理

在 A 的基础上保留 `.cache/go-mod/`、`.cache/history-linux-wheels/`、`.cache/s4-agent-wheels/` 和 `.cache/s2-wheels/`。释放空间略少，但最大限度保留离线重建能力。

### C. 归档后深度清理

先由用户选择是否保留历史验证、真实模型账本、报告工件和调研材料，再将需要保留的部分移到项目外安全归档。之后可处理 `artifacts/`、`tmp-art-check/`、历史 live 工件、数据缓存及辅助目录，释放空间可达到约 **7–8 GB** 量级。

### 不建议的做法

- 直接对整个 `.cache` 或 `artifacts` 执行删除：会同时删掉私有启动配置、当前资源标识和唯一证据。
- 只按修改日期删除：旧 run 恢复、历史报告和 ADR 仍有实际用途。
- 只按文件散列删除重复路径：可能破坏证据索引和复现入口。
- 在没有确认生产入口前删除 S7 或 history 任一启动链。

## 9. 防止再次堆积

清理完成后建议：

- 给临时构建上下文、旧二进制、浏览器输出增加明确的忽略规则；目前 `.gitignore` 未覆盖根目录全部 `tmp*` 形式。
- 让构建脚本在成功后可选清理上下文，同时保留离线 wheel 和模块缓存。
- 将“现役配置”“离线构建缓存”“必须保留的证据”“可删除的临时输出”分目录管理，避免继续混在 `.cache`。
- 将 `.env.sec.local.example` 中的真实联系信息改为占位符；不要通过删除示例文件来掩盖问题。

## 10. 用户确认项

在收到明确选择前，不执行删除。建议用户按以下格式回复：

- 选择套餐：A / B / C；
- 是否删除 Go 模块缓存：是 / 否；
- 是否删除第三方源码克隆和 SDK 评测虚拟环境：是 / 否；
- 是否处理历史证据与报告：全部保留 / 归档后删除 / 明确永久删除；
- 生产入口最终保留：`history_services.py` / `stage7_services.py` / 暂时两者都保留。


## 11. 实际执行结果（2026-11-14）

用户选择 C 深度清理、项目外归档后删除，并统一 `history_services.py`。

- 项目外归档：`E:\pythonproject\finrun-cleanup-archive-20261114`。
- 318 项迁移中，归档 12,949 文件/2,219,680,829B；删除可再生成 36,315 文件/6,000,184,068B。独立迁移核验 0 错误，详见归档中的 `migration-plan.json`、`migration-actions.jsonl` 和 `migration-verification.json`。
- 新 HISTORY Runtime `630d531253e3…` 先在8081验证，再切换8080；S7容器清理、命名卷保留。`stage7_services.py` 因被history复用而保留为基础模块。
- 回归发现24个目录是现役Go/Python测试输入，已恢复并登记 `active-test-fixtures.json`；约796MB夹具继续保留在项目内。Go build/test/vet通过。Python全量786项有1个依赖skip，唯一临时目录占用错误已处理并复跑相关10项通过；最终全量命令曾因该占用返回1，未冒称exit0。
- 统一页面经真实CDP验证无登录控件、显示研究主界面。无头Chrome未生成截图，未将截图失败算作通过。
- 前15条旧研究记录中13条因卷和归档均缺少工件而返回503，未伪造或修改数据库，不能宣称旧报告全部可读。
- 最终项目约1.08GB，保留现役测试夹具和Go工具链；新生成的Go/Python缓存已清理，规划与审计记录已归档。

