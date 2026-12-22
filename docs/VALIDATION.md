# FinRun 验证与未决项

## 公开仓库测试与首次启动

2026-12-22，修复此前公开版本 `8219330` 在没有 `artifacts/` 时的 8 个 Go 顶层测试失败。原先有 3 组文件来自单台开发机，测试在读取输入或预期输出时就中断。新版用 [Python 生成器](../scripts/build_public_export_fixtures.py) 从合成常量生成[公开样本](../internal/runtimeapp/testdata/public-exports.json)，包含三市场输入摘要、旧版报告、SVG 和 Markdown。Go 直接读取仓库内样本，Python 另做逐字节再生成检查。

| 原失败用例 | 保护的行为 |
| --- | --- |
| `TestInvestigationCanonicalHashMatchesPython` | 跨语言核对输入的标准化序列及摘要，包括中文、特殊字符、布尔值和空值 |
| `TestResearch28BundleBindsFrozenJSONAndExactMarkdown` | 同一报告的 ZIP 可重建，原始 JSON、Markdown 和图表字节一致 |
| `TestResearch28BundleRejectsForeignParentAndTraversal` | 拒绝错配的快照、父报告、阅读内容和越界图表路径 |
| `TestResearch28BundleMarkdownHashBinding` | 验证有摘要和无摘要的两种旧 Markdown，拒绝错误摘要 |
| `TestReader3RejectAttributeAndLinkInjection` | 正常证据锚点能渲染，非法属性、跳转及编号会被拒绝 |
| `TestReader2BundleOnlyMarkdownAndReaderImages` | 阅读包只包含 Markdown 与移动端图表 |
| `TestReader2ExportsRejectMismatchedContentAndMarkdown` | 拒绝 Markdown、正文、父报告、快照、移动图及图表引用六类不一致 |
| `TestReader2MalformedProjectionFailsClosed` | 缺少阅读结构时拒绝导出 |

### 公开路径与历史路径

- 在 Windows x64 的干净副本执行 Go 全量构建、vet 与 `test -count=1 ./...`。396 个顶层测试中 254 通过、142 个需要额外条件而跳过、0 失败。原来失败的 8 项与相关 6 个子项均执行并通过。使用本机归档及 `FINRUN_REQUIRE_ARCHIVES=1` 再测，256 通过、140 跳过、0 失败。
- 独立 PostgreSQL 回归有 329 项通过，23 项按单独启用条件跳过。两项调查测试复核了既有的独立容器凭证。新增公开导出样本在该环境执行通过。临时数据库已移除，记录为 `artifacts/validation/i1-history-pg-20261222T133012Z-dfd40a/manifest.json`。
- 反向检查分别模拟归档被明确要求但缺失、目录存在但报告缺失、输入金额改变及 Markdown 多出一个字符，四种情况均失败。样本完整且未指定归档时通过。
- 全新 Python 3.14 虚拟环境按 [主机依赖](../deploy/requirements-test.txt) 安装，`pip check` 通过。无私有配置和历史归档的副本执行完整 `unittest discover`，共 942 项，903 通过、39 项因缺少历史归档跳过、0 失败。新版读取器可使用仓库中已有的 `research-2.8-live-regressions.json`，其中三份财务输入已与原本机快照逐份比对一致。专用于复查真实实验、供应商回执及审批记录的 Python 测试，缺少整组历史目录时会报告跳过原因。已有目录的读取错误仍会失败。严格模式下本机相关测试 152 项通过，另验证了 3 个依赖准备测试。
- 不带 Docker 的离线演示生成 CN、HK、US 三份旧格式报告，每份包含两张图。示例使用已公开的冻结财务输入和模拟模型，未发送新的模型或取数请求。

### 部署复验

- 全新缓存按三份锁文件取得并验证数据服务 16 个、研究进程 45 个、SDK 58 个 Linux 依赖。固定版本的 jsonpath 由校验过的源码在禁网容器构建，两次结果字节一致，解包后的 5 个文件与旧 wheel 一致。验证时使用已有的本机 Go 工具链、Go 模块缓存、Docker 基础镜像及兼容标签。
- 在独立目录构建数据、Agent、Runtime 镜像。用三份新构建记录、空数据库和合成证券目录启动 8193 模拟工作台，自动发现三个镜像，`fully_ready=true`。数据库、数据服务、工作台和公告进程均就绪。只读核对健康状态、首页与目录，随后清理独立服务并保留卷。五个 Windows 启动器用受控程序核对虚拟环境选择和参数。本轮未测试真实外部数据、真实模型、重装 Docker 或全新操作系统。
- 安装步骤及额外验收条件见[从零配置与运行](SETUP.md)。下方是上一版的原始验收记录，公开副本的 8 项失败已由本次复验解决。

## 五个优先级整体验收

2026-12-22，五项核心功能已通过用户分项验收。整体复验覆盖工作台、三市场数据、同期分析、研究预算和公告证据。新增检查使用本地回放、受控样本及隔离数据库，没有新增付费模型请求或在正式工作台提交任务。各阶段在线请求与模拟研究的明细见下方分项记录。

| 项目 | 本次复查 | 范围与结果 |
| --- | --- | --- |
| [服务与搜索](implementation/local-services-and-search.md) | 8080 状态、真实页面只读搜索、启动脚本及故障回归 | 三个镜像与源码一致，数据库、数据服务、工作台与公告进程就绪。沪深、港股、美股目录各有 5,581、2,803、7,608 条。未重启整台电脑 |
| [三市场数据](implementation/market-source-reliability.md) | 核对此前 59 条查询记录，复查港股财期、压缩响应与行业分类用例 | 50 只证券，含复测共 59 条。09988 可生成速读，JPM 仅展示财务数据。未重新访问上游取数 |
| [财报分析](implementation/report-analysis-depth.md) | 用原始金额重新计算同期表及变化 | 40 份速读，37 份可比。复核 232 行直接金额、59 行利润率、31 行毛利、28 行现金流缺口、28 组利润拆分、31 项单季变化 |
| [研究与模型](implementation/deep-research-quality.md) | 预算、修正停止、暂停恢复、任务复用和归档一致性 | 复查已有 4 份模拟研究与 1 份真实研究的结果记录及压缩包。各使用 4 次发送，均未超过各自上限。实际成本和跨公司质量未做推断 |
| [公告核查](implementation/disclosure-quality.md) | 重放同一批 14 份三季报的来源、页码、摘录和金额 | 187 页，9 份命中，12 段说明和 12 处金额行。结果与原验收 JSON 一致。没有满足两期勾稽要求的现金流调节表 |

### 运行与回归

- 具备历史归档的工作区中，Go 的 `build ./...`、`vet ./...` 和 `test -count=1 ./...` 均通过。普通 Go 测试仍包含按环境跳过的集成项。
- 125 个 Python 测试文件按 7 组执行。沙箱临时目录不允许创建硬链接，改在主机按同样分组重跑。947 项中 946 通过，缺少检查点依赖跳过 1 项。禁网、只读的 Agent 镜像内复跑控制模块，含该项的 7 项均通过。
- 首次独立 PostgreSQL 测试达到 110 秒上限。使用完整速读、三市场阅读样本及两份历史调查凭证，在同一超时限制下重新运行。328 项通过，23 项按单独启用条件跳过，临时数据库容器已移除。两份调查凭证通过原始日志和源码比对，本轮未重新执行这两项容器实验。记录为 `artifacts/validation/i1-history-pg-20261222T071323Z-21cd4c/manifest.json`。
- 只读公司搜索、受控公司页、研究页和现金流核查页均通过浏览器检查。搜索、公司页、研究页分别以 1240 和 390 像素宽度执行。

### 公开仓库复验

从 Git 暂存区导出 1,386 个项目文件，使用已安装的工具链和依赖进行离线构建。未复制私有配置、数据库、历史报告及公告缓存。Go 构建和静态检查通过。[公开样本](SETUP.md#公开样本复验)中 40 项 Go 检查通过（含子测试），34 项 Python 检查有 33 项通过，1 项因缺少本地冻结公告跳过。三组受控浏览器检查通过。没有重装 Docker Desktop 或从空缓存下载依赖。

另在不附带历史归档的旧提交 `8b4668e` 与新版各运行一次全量 Go 测试。按顶层测试统计，旧版 228 通过、新版 245 通过，两版均有 142 项按环境跳过、8 项因三组历史文件缺失失败。失败名称和缺失路径逐项相同。保留原测试和校验条件，历史文件仍留在本机。完整回归的依赖见[配置说明](SETUP.md#8-代码验证命令与已知限制)。

## 第五优先级 · 公告原文核查与证据质量

2026-12-22 完成 [v2 公告原文核查](implementation/disclosure-quality.md) 和本机部署。验收材料位于本机 `artifacts/priority5-results/index.html`，打包文件为 `artifacts/FinRun-priority5-acceptance.zip`。打开本机材料不会触发模型请求。

### 真实公告回放

- 8187 隔离模拟环境沿用第二优先级已保存的 14 家沪深非金融公司快照，财期均为 2026-09-30。复用 9 份已有公告缓存，其余 5 份从同一快照固定的巨潮公开链接补取。核查结果对应 14 个不同 PDF 摘要，共 187 页，187 页均有可提取文字。没有刷新财务数据，没有请求付费模型。
- 同一批文件旧版在 5 份中提取 7 条说明，新版在 9 份中提取 12 条，原有 7 条的主题与页码均保留。实际命中的同比说明为营业收入 2 条、归母净利润 2 条、经营现金流 8 条。42 个累计同比问题中 30 个仍缺少可采纳的说明。另 14 个利润与现金流差额问题均未取得合格调节表。
- v2 队列回放逐项验证快照、PDF、页数、可读页、原因及金额行。独立使用 pypdf 在对应物理页复核，忽略排版空白后 12 段原文和 12 处金额行均唯一匹配。用 Poppler 渲染并查看 9 份命中报告的引文页及恒瑞医药的单季说明页。部分文件渲染时出现 Symbol 和 ArialUnicode 字体替代提示，已核对相关区域。金额与同比按原币元、千元、万元和披露精度另行复算。详见验收包 `audit.json` 和 `amounts.csv`。
- 中国建筑第 2 页金额对应第 4 页的三项说明，取上年同期调整后列。五粮液第 2 页排除单季注 1，按累计注 2 和注 3 核对。格力电器第 2 页金额对应第 3 页的原始与剔除影响后两种降幅。铁建重工第 1 页以万元列示，原因在第 2 页。宁德时代第 1 页收入与第 3 页变动表匹配，概括性归因未拆为量价因素。比亚迪、伊利股份、贵州茅台和海尔智家的现金流说明分别在第 4、3、3、6 页。
- 5 份未提取的公告中，青岛啤酒、长江电力的变动原因栏勾选不适用。恒瑞医药的归母净利润说明仅指单季。美的集团选页没有能绑定目标指标的原因。光明乳业的经营现金流指标名在分页处拆开，保留未核实。没有匹配不等于公司没有披露。样本参与规则调整，不能据此推断覆盖率或普遍正确率。

### 测试与部署

- Go 对 `./cmd/...` 和 `./internal/...` 的 build、vet、test -count=1 均通过。独立 PostgreSQL 的 351 条结果中 328 通过，23 项需要单独启用的测试跳过。见 `artifacts/validation/i1-history-pg-20261222T064854Z-8eb37b/manifest.json`。
- 125 个 Python 测试文件按模块分 7 组执行，947 项中 946 通过，主机因缺少 langgraph-checkpoint-postgres 跳过 1 项。最终禁网 Agent 镜像重跑 test_agent_controls.py，7 项均通过，包含该跳过项。见 `.cache/p5-suite.json` 与对应分组日志。
- 核对 14 份基础速读及上轮中国建筑模拟、真实深度研究各一份。冻结财务输入、原正式报告对象和已用模型次数未变。16 个速读 ZIP 均通过完整性检查，JSON 与接口一致并通过格式合同，核对 HTML、Markdown 页码和受限说明。1240 与 390 像素检查 16 份离线导出、6 家隔离服务页面和验收目录 100 条链接。线上公告只核对链接与缓存 PDF 的对应关系，未逐项测试第三方阅读器跳页行为。受控交互记录见 `artifacts/validation/company-workspace-1797922221948`。
- 8080 空闲且启用监测数为零时升级，三个镜像与源码一致。原有任务共 104 条，成功 79、失败 21、取消 2、中断 2，前后分布一致。只读搜索验证见 `artifacts/validation/company-search-1797922409552`。镜像构建记录为 `history-runtime-image-20261222T064734Z.json`、`i1-history-image-fdd62bf289f8.json`、`history-agent-image-20261222T064755Z.json`。隔离环境与本机工作台分别保存记录，未把验收报告导入 8080。

## 第四优先级 · 深度研究与模型质量

2026-12-22 完成手动研究 3.3 的隔离实验和本机部署。功能入口与限制见[深度研究与模型用量](implementation/deep-research-quality.md)。本机材料保存在 `artifacts/priority4-results/`，打开 `index.html` 可阅读样本并核对用量。

### 真实调用与研究增量

- 获准使用一份现有财务快照，硬上限 5 次。仅在隔离环境对中国建筑 601668、2026-09-30 的已保存在线快照运行一次 deepseek-flash，任务 `h_d73e6fc3ce75daefd4f3744a4b13d471`。规划、分析、审查、解读各完成一次，合计 4 次结算、0 次修正、0 次未知。活动耗时约 21.9 秒，审查通过，报告已发布到隔离环境。输入 37,798、输出 2,172，共 39,970 Token。分步合计分别为 18,577、13,154、3,745、4,494。来自返回用量，未查询账单，不能由次数推断金额。
- 本次规划的 5 个指标问题均获回答，分析包含 19 条陈述。真实样本里一项解读同时引用滚动期和累计期。随后在速读补充了累计差额与对应依据，通过只读回放复核，不再请求模型。用 Decimal 对照已审核的原始金额，滚动经营现金流减合并净利润为 27.37 亿元，本年累计为 −831.82 亿元。滚动合并与归母净利润差额为 124.06 亿元，货币资金减两项近期负债为 482.53 亿元。所有结果从未舍入原值计算。模型提出的营运资金、少数股东损益、受限资金等仍要查附注，单例不说明普遍准确率。
- 另有中国建筑、联想集团、特斯拉、Meta 四份模拟研究，均用已有快照，各使用 4 次模拟发送。8 个问题中分别完整回答 8、6、7、1 个，部分回答 0、1、1、1 个。Meta 受限 6 个，无新增对照。模拟问题集合与真实规划不同。五份共 10 项对照逐项复算，核对原值、币种、依据和累计差额。检查五份速读的格式合同，速读包 JSON 与 API 相同，HTML 和 Markdown 包含对应文字。五份完整报告 ZIP 通过完整性检查。最终镜像回放时原报告对象一致，三份旧 3.2 报告保持原样。记录在 `checks.json` 和 `live.json`。
- 真实研究的速读见 `601668-live.html`，原始研究 Markdown 与六张图表见 `601668-bundle.zip`。没有将隔离任务导入 8080。此次没有重新下载源财报，没有测试新的付费模型或跨期监测，也没有以模型评审代替人工核验。

### 稳定性、预算与服务

- Go 对 `./cmd/...`、`./internal/...` 的 build、vet、test -count=1 通过。独立 PostgreSQL 验证 339 条结果，316 通过，23 项须单独启用的测试跳过。验证了重复提交、重新研究、跨用户隔离、模拟及真实版本隔离、过期中断任务、4 次上限下拒绝第 5 次预留，以及 3.2 和 3.3 原文核查入口。见 `artifacts/validation/i1-history-pg-20261222T015835Z-6f709e/manifest.json`。
- 首次 Python 全量 935 项，4 项失败、1 项依赖跳过。两份受控跨语言样本仍对应旧版选择结果，两项行为断言仍要求隐藏新关系或在相同审查错误下继续发送。用原输入和相同分析事实重新离线构建 reading4 与 reading5 模拟样本，分别验证有效关系只呈现一次、纯复述省略、可修复错误 5 次成功、重复错误 4 次停止。相关 43 项复跑通过。
- 最终在主机按模块分 7 组复跑全部 124 个 Python 测试文件。新增预算和纯复述回归后共 940 项，939 项通过，0 项失败，1 项因主机缺少 langgraph-checkpoint-postgres 跳过。禁网只读 Agent 镜像中的 test_agent_controls.py 共 7 项全部通过，包含主机跳过的检查点暂停测试。分组及结果见本机 `.cache/p4-suite.json` 及 `.cache/p4-suite-0.log` 至 `.cache/p4-suite-6.log`。
- 受控浏览器在 1240 与 390 像素回放五份报告和新跨语言样本，检查阅读、来源入口、执行用量与证据不足状态。离线检查五份 HTML 和验收页 13 条链接。8187、8080 的公司页用 1280 和 390 像素检查上限切换、取消和 Esc，屏蔽所有非 GET 和外站请求。8080 的桌面、手机公司搜索通过，见 `artifacts/validation/company-search-1797904853061`。
- 新 Agent 与运行镜像记录分别见 `artifacts/validation/history-agent-image-20261222T013401Z.json`、`artifacts/validation/history-runtime-image-20261222T015445Z.json`。8080 空闲确认后保留真实模式和历史卷更新。前后任务均为成功 79、失败 21、取消 2、中断 2，合计 104 条，启用监测 0。未在 8080 提交研究任务。隔离服务 8187 已关闭并保留数据库、报告和缓存卷。验收包 `artifacts/FinRun-priority4-acceptance.zip` 共 25 个文件，已核对压缩包完整性、文件内容与目录页链接。解压后打开 `index.html` 即可离线阅读。
- 当日下午复查时 Docker Desktop 已停止。执行 `python -X utf8 -B scripts/history_services.py start --pretty` 恢复 8080。服务状态显示 fully_ready 为 true，三类镜像均与源码一致。历史任务仍为 104 条，状态分布未变。再次运行禁网镜像中的 7 项控制测试均通过，桌面及手机搜索复查通过，见 `artifacts/validation/company-search-1797921047478`。恢复过程没有新增付费请求。

## 第三优先级 · 财务分析深度与报告实际价值

计算方法、使用入口与具体样本见[同期财务分析](implementation/report-analysis-depth.md)。原始样本沿用第二优先级的冻结在线快照，本轮检验相同输入下的计算、引用和展示。没有重新下载 50 只证券的最新财报，也没有进行投资判断或真实付费模型评估。

- 对 ./cmd/... 和 ./internal/... 运行 Go build、vet、test -count=1 均通过。覆盖利润正负转换、零基期、缺期、非相邻单季、不同周数、重复候选、币种及来源冲突、合并利润与归母利润区分、现金流提示去重和导出一致性。独立 PostgreSQL 验证通过，334 条结果中 311 通过、23 项需单独启用的容器或模型验证跳过。证据在 artifacts/validation/i1-history-pg-20261221T142157Z-e34cc0/manifest.json。
- Python 全量首次在 Windows 沙箱中执行有 20 项报错、1 项跳过，末条错误为临时缓存创建硬链接时被拒绝。主机上重跑全部 933 项，932 通过，因缺少 langgraph-checkpoint-postgres 跳过 1 项，见 .cache/p3-python-tests.log。在只读、禁网的工作镜像中复跑 test_agent_controls.py，7 项均通过，包含该跳过项。导出格式合同测试 4 项通过。
- 在 8187 隔离运行最终镜像，核对 50 份历史查询的输入摘要、原始期间和速读资格均与上一轮一致。沪深 14、港股 12、美股 14 份速读，模型调用均为零。同期表分别为 14、12、11 份。META 的累计证据不足，KO 和 DIS 的比较期间不匹配，保留可验证指标。9 只金融证券及 1 只行业未确认证券仍仅展示数据。
- 逐项核对新增来源的原始金额、币种、字段日期、输入及来源摘要。以 Python Decimal 单独复算 232 行直接金额及变化、59 行利润率、31 行毛利、28 行现金流减合并净利润、28 组利润拆分及 21 只证券的 31 项单季变化，核对通过。见本机 artifacts/priority3-results/checks.csv 和 calculations.json。
- 沪深 5 份公告的选页中，中国建筑第 4 页有收入、归母净利润及经营现金流同比说明，贵州茅台、格力电器第 3 页仅有经营现金流说明，长江电力、铁建重工未提取到符合条件的说明。本组未获得可勾稽的净利润与经营现金流调节表。页码和主题仅反映实际选页的提取结果。
- 7 份速读 ZIP 检查 HTML、Markdown 和 JSON。中国建筑、联想集团、特斯拉三份 history-report.2.8 模拟研究各消耗 4 次模拟调用。重读最终镜像的同期表与对应速读一致，速读包 JSON 与 API 一致。40 份基础速读和 3 份模拟研究速读通过 financial-brief.schema.json 校验。该校验仅覆盖数据格式，数值和引用另行核对。
- Playwright 只读检查 1280 与 390 像素的 3 份模拟深度报告与 1 份基础速读，核对标题、折叠、指标依据和页面宽度。受控页面在 1240 与 390 像素复核新旧阅读页、离线两张表和内容篡改拦截。截图在 artifacts/priority3-results 和 artifacts/validation/research-workspace-1797862964564。
- 受控公司页复查中国建筑、联想集团。逐行比对同期金额与变化，核对证据卡片数量。中国建筑公告的每条引文和页码均与返回数据一致。离线验收页 artifacts/priority3-results/index.html 支持按名称和代码筛选，1280 与 390 像素下展开所有样本后均无整页横向溢出，14 个文件链接检查通过。
- 本机 8080 更新运行镜像前后均有 104 条任务、0 项启用监测，未在该工作台提交查询或研究。服务和公告进程就绪，沿用原模型模式。公司搜索复测通过。8187 测试容器已清理，保留数据卷。镜像证据为 artifacts/validation/history-runtime-image-20261221T141951Z.json。

## 第二优先级 · 取数稳定性与财务期间

见[规则、对照样本与适用边界](implementation/market-source-reliability.md)。以下证据均来自本地环境。

- Go 的 build、vet、test -count=1 对 ./cmd/... ./internal/... 通过。另运行 check_history_pg.py，独立 PostgreSQL 验证通过，记录 327 条测试结果。证据在 artifacts/validation/i1-history-pg-20261221T133324Z-3b8fe0/manifest.json。
- Python 全量 932 项，931 通过，主机缺少 langgraph-checkpoint-postgres 跳过 1 项。随后在禁网工作镜像中运行 test_agent_controls.py，7 项全部通过，含该跳过项。补充乳制品、啤酒路径后再跑行业规则 6 项、历史模块 82 项、合同 3 项，均通过。
- 原镜像复现 HK 09988 的 DATA_PERIOD_MISMATCH 和 US JPM 的 SOURCE_RESPONSE_TOO_LARGE。四只非自然年港股均完成采集和本地重放，3 只有可复算的速读。JPM 原始目录、财务事实及主档案约 12.75 MiB，主档案另测 gzip 约 0.45 MiB。修复后 JPM 两次完整在线查询均成功，均识别为金融企业。
- 独立 8187 共 59 条成功查询，含 9 次复测，重启后读取 data 与保存时逐项一致。初始复现的两条失败记录单独统计。模型使用为零。真实来源与模拟模型组合未覆盖付费模型质量。
- 首轮只读搜索在从公司页返回后偶发丢失茅台或腾讯候选。将清理候选的时机移到离开搜索页时，加入延迟 hashchange 回归。8187 和 8080 均通过 1240、390 宽度的中英文、拼音、跨市场选择和离线回退检查。
- Playwright 拒绝非 GET 和跨站请求，在 1260、390 宽度检查跨财年日期、原币、中文缺失提示与金融企业提示。截图和按证券查询明细在 artifacts/priority2-online/。应用三个镜像后，本机 8080 状态为 fully_ready。升级前后任务均为 104，启用的监测为 0，未向正式服务提交研究任务。

## 第一优先级 · 统一管理与公司搜索

[操作、恢复和功能边界](implementation/local-services-and-search.md)

- Go 包装脚本 build、vet、test -count=1 对 ./cmd/... ./internal/... 通过，含按条件跳过的外部依赖测试。增加目录同源、开关、只读返回、超限回退测试。Python 的 test_history_control、test_history_services_status、test_cninfo_filing_preparation、test_disclosure_notes、test_prepare_report_investigation_evidence 共 33 项通过。未重跑完整 Python 套件。
- 真实 Docker 隔离端口 8186 测试首次部署、重复启动、停止、恢复、重启及源码漂移后的更新。结束时清理三个临时容器并保留测试卷。正式 8080 更新三个镜像，模型配置保持 live，升级前启用订阅为 0。升级前后 app.runs 均为 104 条，重复启动后检测到一个公告进程。命令行检查及 Windows 检查入口均返回正常。未在真实环境提交研究请求。
- 真实公开证券目录筛选后为沪深 5581、港股 2803、美股 7608 条，不能当作完整覆盖率。浏览器 1240 / 390 两种宽度只读检查 8186 和 8080，覆盖比亚迪多市场选择、茅台、GZMT、腾讯、苹果、英文名称、空结果、键盘、市场筛选和模拟目录缺失时使用代码。最终 8080 截图保存在本机 artifacts/validation/company-search-1797844282732。原有公司、研究工作台和现金流浏览器脚本也用拦截响应回归通过。
- 真实电脑重启、Docker Desktop 冷启动及付费模型未验证。未解决 09988 和 JPM 数据源问题。

## 五阶段核心功能发布复核

本轮按工作台、报告与导出、公司与关注、基础速读、同期公告五项核心范围检查。后续增强和真实付费模型效果对比另行评估。

- 在仅含待提交文件的目录使用本机工具链和模块缓存，Go build、vet、[公开样本复验](SETUP.md#公开样本复验)的 10 项 Go 测试通过。三组离线浏览器检查通过，含 1240 和 390 像素视口。公司页测试改为检查可见的公司、财期与正文，兼容仅有原报告的公司。带速读的报告及原文展开另以本机快照回放。
- 公开文件目录中完整 Go 回归有 8 项受历史归档缺失影响，补入三组本机归档后重新运行通过。代码未放宽断言。相关 Python 专项 75 项，本机通过 75 项，公开目录通过 74 项，缺本机冻结输入跳过 1 项。未重跑全量 Python，旧版 ZIP 字节差异仍记录在下文。
- 本次临时 PostgreSQL 验收通过，325 条记录含 302 条通过和 23 条跳过。两项独立调查沿用上次单独验证凭据。复核未向 8080 提交任务，未再次进行实时市场查询或调用真实模型。下文的在线数字和服务状态描述对应当时的本机验证，原始工件保留在本机。

## 2026-12-15　第五阶段部署与复验

[验收范围、实测结果和使用方法](implementation/phase5-acceptance-20261215.md)

- Go 包装脚本 build、vet、test ./cmd/... ./internal/... 通过。真实 PostgreSQL 记录 artifacts/validation/i1-history-pg-20261215T040019Z-5a57b8/manifest.json，含子测试 325 项，302 通过，23 跳过，0 失败。两项调查测试另用隔离容器验收，不计入 302。check_history_pg.py 支持传入阅读夹具和单独验收证明，校验关键代码摘要及实际成功事件。
- 单独验收见 artifacts/validation 下的 agent-a1-acceptance-20261215T035205Z-1632ad 和 agent-a1-acceptance-20261215T035249Z-b2f1d0。模拟模型，真实容器。运行时镜像记录 history-runtime-image-20261215T035935Z.json，数据镜像 i1-history-image-01731e715658.json，研究镜像 history-agent-image-20261215T035120Z.json。
- 宿主 test_disclosure_notes.py 9 项通过。真实 PDF 复验 7 家，核对 7 条逐字引文，2 家无匹配。详见 artifacts/phase5-online/filings-replay.json 和 filings-final.json。真实来源 41 次查询含失败重试，明细 market-checks.csv。截图 8080 和 8185 各两张。
- 宿主 Python 全量发现时 915 项，903 通过、11 失败、1 跳过，原日志 .cache/phase5-final-tests.log。测试启动后增加一条公告反例，已单独跑完该模块。宿主 LangGraph 1.0.1、Pydantic 2.9.2、OpenAI 1.30.0 与镜像版本 1.2.15、2.14.1、3.31.0 不同。断网研究镜像只读加载当前代码与测试专用 jsonschema，图、容量、协议、信封和规划五个模块 68 项通过，另测阅读器 4、5 及两项协议共 4 项通过，覆盖上述 11 项失败中的 10 项。见 .cache/p5-pinned.log 与 .cache/p5-pinned2.log。宿主缺少检查点依赖跳过的测试，补齐模拟 reviewer_model，改为拦截实际 build_model 入口，容器 test_agent_controls 7 项通过。
- 剩余 test_evidence_reading_acceptance_v3 的旧 ZIP 逐字节重建断言在两种环境均失败。AAPL-B_current_MDA 归档与重建包 CRC 检查均通过，6 个成员名称、顺序及解压后字节相同，压缩大小不同。未替换历史样本或放宽断言。未在单一锁定环境跑完整套件。
- 8185 验收结束后按脚本清理 3 个临时容器，保留测试卷。8080 状态 ready，宿主公告进程在运行。未在 8080 创建任务。

## 2026-12-14　第五阶段原文与同期分析

[实施说明、运行前提及未验收范围](implementation/disclosure-phase5-20261214.md)

- Go 包装脚本 build、vet、test ./... 通过。首次全仓发现时 Python 同时清理临时目录造成一次 setup failed，串行复跑通过。最后一次更新三期对照后再次 build、vet、test ./cmd/... ./internal/... 通过，含缓存及依赖跳过。本轮未运行真实 PostgreSQL。TestDisclosureRoute 核查登录、CSRF、额外字段和跨对象拒绝。TestDisclosureOverlay 校验来源、摘要、公司、财期、选页与 sample 隔离。TestSameStageBoundaries 覆盖由盈转亏、币种和应收增速比较。
- Python 的 test_investigation*.py 共 70 项通过，含模拟模型及固定证据。现金流专项 14 项为其中子集。新增 test_disclosure_notes.py 6 项、test_cninfo_filing_preparation.py 8 项和 test_prepare_report_investigation_evidence.py 3 项通过。沙箱拒绝临时目录的硬链接，相关专项在沙箱外复跑。其中一项使用本机中国建筑冻结数据、禁止网络、运行真实队列消费函数和重复请求，缺少该工件时跳过。未运行全量 Python。
- scripts/evaluate_cashflow_investigation.py 固定输入六例，完整回答 1、部分回答 3、未解决 1、输入拒绝 1。零网络和外部模型请求。不能据此估计真实回答正确率。结果见 artifacts/phase5/eval.log。
- TestQuickReplay 按第四阶段说明设置两个样本变量，另设 FINRUN_DISCLOSURES 为 artifacts/phase5 绝对路径，并将 FINRUN_QUICK_OUTPUT 指向同目录。两个已有快照及四个受控样本通过。中国建筑 PDF 引用第 4 页。铁建重工第 6、21、147 页为独立 PDF 样稿，不是已注册财务分析。四个 ZIP 均已验证 CRC 和包内 HTML、Markdown、JSON 一致性。
- Chromium 本地拦截所有接口。1240 和 390 像素通过，含速读后显式请求公告、原句数量、PDF 页码链接、展开三年同期并查看三张证据卡。截图在 artifacts/validation/company-workspace-1797249823389。第四阶段速读回归见 company-workspace-1797249826941，原公司与监测见 company-workspace-1797249517887，现金流专题见 cashflow-investigation-browser-20261214T120032891Z。
- 本机历史服务不可达，Docker Desktop 启动时意外退出。未重建或替换现役服务，未连接生产模型。完整线上取数、容器、订阅与发布链路和三市场真实样本量仍未验收。

## 2026-12-14　第四阶段基础速读

[操作、样本和复验](implementation/quick-phase4-20261214.md)

- Go build、vet、test ./... 通过。临时 PostgreSQL 16.6 回环实例执行 go test -p 1 -count=1 -json ./...，含 Test 的记录 444 通过、35 跳过、0 失败，见本机 .cache/phase4-pg-tests.jsonl。跳过包括缺少历史输入、真实容器和专项模型环境的用例。首轮新增测试在启动后才固定版本被拒，调整为启动前固定后通过。数据库验证了零发送上限、拒绝模型和无关工具、允许 history_observation。测试库已停机。
- 独立执行 TestQuickReplay，两个本地历史快照和四个受控样本均通过。使用 Python 协议 5 工作进程逻辑、模拟步骤通信、实际 observation 计算和 Go 速读渲染。检查哈希错配、币种冲突及行业资格边界。无真实模型发送，没有在线调用账单或真实服务耗时数据。
- Python 全量发现长时间未返回，已中止，未计为通过。历史专项 test_history*.py 在沙箱内有 13 个临时缓存重命名权限错误，在沙箱外复跑 68 项全部通过。含负基数、盈亏转换、52/53 周财年、币种与口径不一致的计算层测试。
- Chromium 离线拦截，1240 与 390 像素宽度通过。验证仅提交一次基础查询、首屏展示标题、查看依据、导出链接和无页面横溢。最终一轮从点击到正文可见两端均为 138 毫秒，各测一次，接口使用预设回包，不能推算实际取数速度。截图位于 artifacts/validation/company-workspace-1797239817455。原公司与关注回归通过，见 company-workspace-1797239558566。
- 本地 Docker Desktop 不可用，未执行真实容器闭环、线上发布或模型调用。三市场独立测试集、读者盲测与真实成本比较尚缺。

## 2026-12-14　第三阶段公司工作台

- [操作与接口](implementation/company-phase3-20261214.md)。全仓 Go build、vet、test 通过，主机常规测试含缓存与依赖跳过。独立 PostgreSQL 16.6 使用随机凭据和本机回环地址，另运行 go test -p 1 -count=1 -json ./...，按含 Test 的记录统计 437 项通过、35 项跳过、0 失败。包括新增公司接口与数据库测试及原有名额、暂停、迟到版本、规则发布回滚检查。跳过项包括历史 D1 输入、可选速读回放、真实容器、专项和受控模型环境测试。日志保存在本机 .cache/phase3-pg-tests.jsonl。临时集群已停止并清理。
- Playwright 使用拦截请求模拟公司、历史和监测接口。1240 和 390 像素宽度均通过。覆盖已存报告只读打开、满额、重试请求键、报告直接关注、暂停恢复、监测关联报告、历史版本哈希，以及修订、无变化、失败及暂不可比摘要。公司页截图在 artifacts/validation/company-workspace-1797231003003，监测事件为合成输入。原研究页与现金流专项浏览器回放均通过。
- 独立预览 artifacts/phase3/index.html 经本机浏览器直接打开，在两个宽度下切换腾讯控股和中国建筑、查看速读、模拟关注与暂停恢复，无对外请求。腾讯为冻结真实模型样本，中国建筑为冻结模拟模型样本。未运行实时数据源、真实模型或 Docker 全链路。未改 Python，未运行 Python 全套。127.0.0.1:8080 不可达，Docker Desktop Linux 引擎不可用，未部署。


## 2026-12-14　财报生成与阅读第二阶段

[实现、复验与盲测任务](implementation/financial-brief-phase2-20261214.md)。Go 包装脚本 build、vet、test ./... 通过，部分包使用缓存。Python 仅运行 test_research_reader_v5.py 的 9 个测试，全部通过。常规 Go 测试跳过依赖 PostgreSQL、真实容器及专项环境的用例。TestBriefReplay 默认跳过，另传入以下五份冻结工件逐一运行通过。

- 腾讯控股取 tencent-live-acceptance-20261115 的既有真实模型报告，中国建筑取 agent-a1-acceptance-20261203T014754Z-d23262 的在线数据与模拟模型父报告。另回放 agent-a1-acceptance-20261116T115343Z-6f1b9b 的 CN-pause、HK、US 合成样本。五份速读均通过 JSON Schema、Digest 独立复算、ZIP 三个成员逐字节对照。结果在本机 artifacts/phase2 下。
- Playwright 以拦截请求回放 1240 和 390 像素视口。腾讯、中国建筑、无速读字段的受控样本均通过。验证首屏、证据、累计期间、原版展开、摘要篡改拒绝、离线 HTML 与窄屏宽度。截图目录依次为 artifacts/validation/research-workspace-1797218739220、research-workspace-1797218741848、research-workspace-1797218744447。现金流专项模拟流程另通过 check_cashflow_investigation_browser.cjs。
- 未连接真实数据库、未重启服务、未发起实时取数或模型请求。浏览器使用固定响应，不能替代真实服务的端到端验收。未开展真人理解速度盲测。


## 2026-12-14　工作台第一阶段

- 当前工作树的 Go build、vet、test 全仓通过。未指定集成 DSN 时 317 项通过、148 项跳过。另以独立临时 PostgreSQL 16.6、仅本机监听和随机凭据运行 `./scripts/go.ps1 test -p 1 -count=1 -json ./...`，按含 Test 的事件计 431 项通过、34 项跳过、0 项失败（含子测试）。其中 taskstore 87 项全通过，含新增的正式发布、候选隔离和不同 owner 的批量引用回归。两轮结果不可相加。跳过项为 8 个 D1 历史输入、旧 reader2 输出目录、单独要求 FINRUN_S3_TEST_DSN 的会话重启测试，以及容器、专项和受控真实模型检查。未连接现役数据库。测试集群已停止，项目内临时 PostgreSQL 包已清理。
- `python -B -X utf8 -m unittest discover -s tests/python -p 'test_history_services_status.py'` 4 项全过，含本地回环 HTTP 和模拟异常。未跑全量 Python。主机实际 `status` 返回 `unreachable`、`ready=false`，Docker Desktop Linux 引擎未运行，未重启、切换或清理现役服务。
- 7 个网页 JS 通过 node --check。Playwright 用实际前端和拦截响应验证 1240、390 两种宽度，分别使用阅读 5 固定夹具和腾讯既有正式任务详情，覆盖列表与详情独立请求、浏览器前后退、失败重读、表格与正文证据、键盘焦点与滚动恢复、导出链接、缺失说明、篡改拒显。专项模拟 6 场景全过。另以本机文件形式打开第一阶段只读预览并验证报告、证据、JSON 下载。本轮未新增财务来源或模型请求。
- 本机证据在 `artifacts/validation/` 的 `research-workspace-1797217046390`、`research-workspace-1797217049710` 和 `cashflow-investigation-browser-20261214T025732947Z`，这些目录默认忽略。详见[变更及复核](implementation/workspace-phase1-20261214.md)。

## 2026-12-03 现金流核查整改

新版报告内核查先生成可定位的候选原句，再校验模型选择的原文、问题、口径、期间、变化方向和解释类型。中国建筑冻结样本离线复放仍引用第 4 页并保留部分回答。父报告的同口径数值复算同比增加 24,198,335,000 元。六种由脚本化审查放行的错误草案均被程序拦截，详见 `artifacts/validation/cashflow-real-cn-601668-20261202/semantic-source-span-preflight.json`。最终宿主 Python Investigation 70 项、六项固定案例通过。旧版已发布报告可读，按旧版合同中断的任务恢复应继续使用原固定镜像。

试点在失败断言或回收资源前，保留脱敏运行状态、预算消耗、外发尝试和补查/返修类型。对实际到达发布校验的公开样本，另行保留校验输入及摘要，可用 `scripts/replay_cashflow_candidate.py` 零模型、零来源请求重放。宿主 Go 检查输入归属、固定校验工具及敏感字段过滤，离线 Python 回放 3 项通过。网页区分可检索原文、实际读取和正式引用页，展示未答原因。最终六项 Chromium 模拟检查通过，工件 `cashflow-investigation-browser-20261203T014345965Z/manifest.json`。

A 股公告准备通过待办队列使用父报告已冻结的巨潮公告版本。首次应用验收 `agent-a1-acceptance-20261203T013134Z-087968` 保留了数据库原始候选状态与签收后正式视图不一致，以及外层执行器超时。修正为绑定正式发布时间且保留原始 JSON 字节。用同批保留工件重放，正确取得公告 `1225650391` 的既有缓存，生成登记文件，外部来源与模型请求 0。铁建重工 190 页公开半年报另外验证了发行人封面与长报告选页，只准备 40 页，保留原件第 147 页调节表；这项是原件选页验证。相关本地定向 31 项通过。工件分别见 `queue-publication-projection-20261203.json` 和 `artifacts/validation/cashflow-real-cn-688425-20261203/long-report-selection.json`。

中国建筑正式隔离 Mock 验收通过，实际走通应用公告队列、第 4 页部分回答与三种导出，发布离线重放摘要一致，见 `agent-a1-acceptance-20261203T014536Z-f697c2/manifest.json`。另一次隔离回归的 42 个 Linux 用例、三市场、旧流程、PostgreSQL 并发提交和默认关闭均通过，见 `agent-a1-acceptance-20261203T014622Z-ebbd00/manifest.json`。宿主 Go 源码包 test、build、vet 全部通过。保留两个未通过的中间运行 `agent-a1-acceptance-20261203T014222Z-b3c1de` 和 `agent-a1-acceptance-20261203T014349Z-df9af3`。两次均由 Go 可比金额投影构造了冻结格式未支持的映射类型导致，已改为同一规范 JSON 对象并补冻结测试。

用户单独授权后，真实验收 `agent-a1-acceptance-20261203T014754Z-d23262` 完成 3/5 次模型操作，网关记录 3 次实际 HTTPS 请求，全部完成，无未知项。正式 JSON、Markdown、ZIP 发布通过。审查接受第 4 页的正确解释，发布器因 PDF 断行空白与表头省略误拒，正式报告整体未回答，利润背离拒答符合人工基线。下一修订允许确定的版式差异，仍使用冻存原句发布。最终 Worker `sha256:2e8a698337c879f879c257d46391d3e3cfa469614acd086f49b58b17fcf49800` 断网重放同一原始候选，恢复第 4 页的部分回答。真实报告保留原样，修复的语义结果来自离线回放。见 `pilot-evaluation-20261203.md` 与 `post-fix-container-replay-20261203.json`。

新增零发送的同样本检索对照。中国建筑固定检索和真实任务均读取第 4、7、22 页的 5 个原文块。真实正式报告引用为空，现有样本未显示检索增量或人工耗时收益。离线对照见 `comparison-20261203T014754Z-d23262.json`。扩样候选清单含季报、半年报、未触发和更正场景。候选的结构化数据、公告版本和完整人工标签仍需逐例冻结，见 `artifacts/validation/cashflow-real-cn-601668-20261202/benchmark-candidates-20261203.md`。

## 2026-12-02 中国建筑 R-03 真实披露首例

巨潮资讯披露的 2026 年三季报与实际供应商数据逐项核对。2026 年 1–9 月合并净利润为 37,789,317,000 元，合并经营活动现金流量净额为 −45,393,152,000 元，分别对应公告第 14、16 页。程序判定 R-03 触发。第 4 页支持前三季度经营现金流同比变化的公司说明，预先标注的预期为部分回答，保留合并净利润与现金流背离一问。样本、人工标注、PDF 和源数据的哈希保存于 `artifacts/validation/cashflow-real-cn-601668-20261202/sample-manifest-v3.json`。[巨潮资讯公告原文](https://static.cninfo.com.cn/finalpage/2026-10-31/1225650391.PDF)

初次隔离验收在启动 Worker 前发现 SDK 两个日期入口返回同一清单，触发来源登记冲突。`agent-a1-acceptance-20261202T125407Z-a18866/manifest.json` 保留原记录。补充未被引用 SDK 元数据的去重，以及行业规则 `.3` 对供应商叶标签「房屋建筑」的识别。实际旧版 `.2` 数据包摘要保持一致，Go 和 Python 复放仍为行业未确认。公告准备命令兼容主报告使用证券代码和单列交易所的形式。

首个完整 Mock 运行生成了 JSON、Markdown 和 ZIP，实际读到了第 4 页，但把第 22 页母公司现金流量表列为现金流解释。`agent-a1-acceptance-20261202T125953Z-4f6b6f/manifest.json` 保留工程通过和语义问题。程序增加针对现金流核查的叙述和报表范围检查，试点派发前额外验证 Mock 正式结论引用了第 4 页实际读取的原生原文。本地全量 Go test、build、vet 已重跑通过。

修正后完整 Mock 复验通过，正确引用第 4 页，外部模型发送为 0，隔离资源已清理。见 `agent-a1-acceptance-20261202T130620Z-6e9b7a/manifest.json`。首个真实任务在初始化时报 `MODEL_CAPACITY_INVALID`，模型发送预留和 HTTPS 发送均为 0，未生成正式专项报告。失败回执与清理结果保存在 `agent-a1-acceptance-20261202T130729Z-d796a1/manifest.json`。修正调查 Worker 的 12 MiB 请求容量，统一使用共享网关的 512 KiB 请求上限，并在创建真实任务前使用同一镜像在断网容器内检查客户端初始化。

经用户单独确认的同样本重试通过离线初始化和 Mock 证据门槛。真实任务预留 4/5、记录 4 次 DeepSeek HTTPS 请求，第二次分析的编译后结论与原结论相同，报 `REVISION_NO_CHANGE`，未生成正式专项报告。此次调用数在批准的五次内，真实回答未形成可评分报告，隔离清理完成。工件见 `agent-a1-acceptance-20261202T131150Z-783378/manifest.json`。

已补充报告内核查的无变化修订处理。发布器逐项核对两次分析的已校验结论、原审查与同一检索范围，保留原先通过的结论并剔除仍需修订的结论。宿主 Investigation 62 项、Gateway 6 项和固定工具案例 5 项通过。最终镜像上的中国建筑 Mock 复验再次发布第 4 页和三种导出，无外部模型发送。证据见 `agent-a1-acceptance-20261202T131633Z-801d9d/manifest.json`。

最终隔离回归的 Linux 用例 39 项通过。Go、Docker Worker 和真实 PostgreSQL 一起验证了旧流程、三市场绑定及无变化修订路径。脚本化修订在 4 次模拟发送后发布部分回答，保留一条经过审查的结论和另一条结论的拒绝原因，校验 JSON、Markdown、ZIP、最终状态和资源清理。第一次隔离回归在成功取回报告后，因测试先断言后解码而失败，记录保存在 `agent-a1-acceptance-20261202T131703Z-eafbf8`。修正测试后全组通过，外部模型和来源请求均为 0，证据见 `agent-a1-acceptance-20261202T131943Z-fa20b3/manifest.json`。无变化修订修补后的真实模型报告及其语义仍待验证。

## 2026-12-02 报告内现金流原文核查

| 验证范围 | 结果 |
| --- | --- |
| 宿主 | Go 全量 test、build、vet 通过。Python 全量 870 项，869 通过，1 项因宿主缺少 `langgraph-checkpoint-postgres` 跳过。最终繁体修正后调查定向 57/57；另有稍后加入的本地公告准备测试 3/3。仓内 JavaScript 语法检查通过。 |
| 固定案例 | 5/5，涵盖三市场定位、部分回答、OCR 排除、反证后的未解决和错期拒绝。`artifacts/validation/cashflow-investigation-fixed-20261202.json`。 |
| Chromium | 4/4，验证桌面和窄屏、提交、原文抽屉与页码跳转、焦点、缺证和未触发。使用真实页面资源和模拟 API。`cashflow-investigation-browser-20261202T121020256Z/manifest.json`。 |
| Docker/PostgreSQL | 34 项 Linux Python 测试通过。三市场各完成 3 次模拟发送、正式发布独立报告、同源下载和退出清理。旧独立调查的正常、暂停恢复、未知结果重试通过。真实 PG 的归属、幂等、快照保护及默认关闭均通过。`agent-a1-acceptance-20261202T121542Z-bbc464/manifest.json`。 |

前两轮隔离测试中，港股合成正例进入证据不足分支。禁网复现说明检索读到了繁体段落，模拟 Analyst 的关键词筛选漏掉繁体。修正并新增纯繁体回归后，三市场通过。保留首次和第二次失败记录 `agent-a1-acceptance-20261202T120857Z-b84d8c`、`agent-a1-acceptance-20261202T121132Z-d2a8b2`。最终隔离资源清理完成，外部模型与来源请求均为 0。新 Runtime 和 Worker 镜像已在本机构建，核查开关默认关闭。本轮验证覆盖工程行为，真实公告的模型回答质量与人工核对耗时尚待评估。复现见[操作指南](implementation/cashflow-investigation-guide.md)。

2026-11-16 P6-C冻结证据canary验证：新workflow/prompt/reading/protocol15、5发送/900秒、schema14与默认关闭已实现。Python新合同13项、调查新旧定向33项通过；Linux镜像内30项通过，3项Schema因镜像无jsonschema仅在宿主执行。真实Docker/PostgreSQL Mock完成正常发布、真实PG暂停恢复、unknown禁止原run重发及新run重试、默认关闭0 operation、foreign owner拒绝和资源清理；最终Worker `sha256:f49287c3…3e6d`，manifest `agent-a1-acceptance-20261116T121659Z-48628b`，外部模型/来源0。现役2.8真实兼容manifest `agent-a1-acceptance-20261116T115343Z-6f1b9b`通过。最终Python865项中864通过、1既有依赖skip（483.282秒，exit0），Go test/build/vet通过，7个JS文件通过。未部署、未执行真实模型canary或新报告浏览器视觉验收，P6-D=not_run。详见[结果](implementation/investigation-canary-results-20261116.md)与[ADR-0044](adr/0044-frozen-evidence-investigation-canary.md)。

2026-11-16 最终门槛：用户完成15目标评价，实质accepted支持率4/4=100%，false-pass 0/2，有效发现3、有效问题4、US正确拒答1/1。CN OCR说明program_reject、HK问题Claim revise/reject，保留审计草案；三市场/用户任务/对照completed，release_decision=candidate_for_production_review，production_dispatch=false。最终Python852项1006.331秒，851通过、1既有依赖skip、exit0；Go test/build/vet通过。候选不等于部署，生产workflow/checkpoint/权限/回滚仍需另行评审。详见[对照](implementation/investigation-comparison-20261115.md)与[ADR-0043](adr/0043-human-and-market-gates-for-production-review.md)。

2026-11-15 人工评价验证：用户标注完整度5/5 Claim、4/4问题；实质accepted支持率100%，但should_flag目标false-pass 3/3=100%。有效发现1、有效问题2；CN/HK用户任务均完成且ref有效，错误5。覆盖感知复测CN 4次settled、3 Claim、0 unresolved，但新Claim未复评；HK Planner额外字段被Schema拒绝，未继续调用。最终Python848项463.835秒，847通过、1既有依赖skip、exit0；Go test/build/vet通过。生产dispatch=false，Reviewer语义可靠性仍not_pass。详见[用户评价](implementation/user-evaluation-results-20261115.md)与[ADR-0042](adr/0042-human-evidence-evaluation-gate.md)。

2026-11-15 前四项整改验证：语义块/OCR/bbox/旧profile相关37/37通过；HK 63块、CN 41块，CN另有4个低置信OCR块被隔离。CN source_registry重复元数据经Go单测与真实分析输入验证后部署，CN真实run h_918ba378… succeeded、4发送、6图ZIP、analysis complete；US h_e1d260f9…4发送、5图ZIP；HK h_b1df58ce…4发送、6图ZIP。CN/HK语义调查均通过hash/预算/写盘回放并形成实质原文Claim，followups=0，初次证据足够，无补查新增贡献。最终Python847项927.810秒，846通过、1既有依赖skip、exit0；Go test/build/vet通过。人工语义评价与用户研究not_run，调查Agent生产dispatch=false。详见[整改结果](implementation/four-remaining-fixes-results-20261115.md)与[ADR-0041](adr/0041-semantic-evidence-and-source-deduplication.md)。

2026-11-15 后续整改验证：腾讯3.2/reading5真实E2E succeeded，4次发送，详情/JSON/Markdown/6图ZIP完整，数值检查通过；旧三值TTM错误未再出现，累计366.92期间正确，旧报告未改。CN/HK适配定向及联合33/33通过；CN真实run4次settled、回放一致但followups=0，HK v1/v2共6次settled，补查新增3块均未进入终稿（no_new_evidence_used），v3因旧ledger hash在零发送时停止，缺陷已修复。最终Python844项970.777秒，843通过、1既有依赖skip、exit0；Go test/build/vet通过；敏感字段扫描无匹配。人工语义评价与用户研究按用户要求not_run，生产dispatch=false。详见[CN/HK记录](implementation/bilingual-investigation-20261115.md)与[ADR-0040](adr/0040-bounded-bilingual-corrective-retrieval.md)。

2026-11-15 US Apple真实先导：live/M4/M5替身联合31/31后，使用既有公开冻结公告执行1个run，实际2次settled、0重试；报告unresolved、2问题未解决、0 accepted Claim、0补查，未使用剩余run。真实report/replay排序写盘后逐字段一致，live评分hold；原因为人工标注、增量发现、补查贡献、CN/HK、对照及用户任务不足。执行器本地回放RuntimeError与失败计数0的缺陷均保留，recovery以ledger确认真实2发送且新增调用0。最终Python837项913.997秒，836通过、1既有依赖skip、exit0；Go test/build/vet通过。真实目录敏感字段扫描无匹配，生产dispatch=false。详见[M5真实先导](implementation/m5-investigation-live-20261115.md)。

2026-11-15 M5离线评测：定向9/9、M4+M5联合27/27；实际 `m5-investigation-evaluation-20261115-r2` 导出五例14个标注目标，所有content hash/写盘回放/引用/预算检查通过。补查为no_new_read_evidence，空标注的支持率/false-pass/正确拒答均为null，release_decision=hold。新M4/M5清单41个hash复核一致。最终Python837项913.997秒，836通过、1既有依赖skip、exit0；Go test/build/vet通过。并行build曾因Python临时目录扫描竞态失败，串行复跑通过并保留记录。真实对照、人工语义、用户任务和生产接入not_run。详见[M5结果](implementation/m5-investigation-evaluation-results-20261115.md)与[ADR-0039](adr/0039-investigation-value-evaluation-gate.md)。

2026-11-15 M4离线调查原型：定向18/18，覆盖补查绑定/二次补查、假引用、数字/URL/因果/归属、计划目录、reject/revise、5次上限、文档注入、回复/块篡改、真实空检索、未标记模型零调用和回放。最终五例合成演示均通过Schema并在排序JSON写盘重读后逐字段相等，证据 `artifacts/validation/m4-investigation-20261115T022753Z`。旧014305工件曾被M5实测发现磁盘REPLAY_HASH_MISMATCH，已通过规范化请求JSON修复，旧件保留。最新Python837项913.997秒，836通过、1既有依赖skip、exit0；Go test/build/vet通过。首轮823项有1失败：旧r8 approval包因 `sec_retrieval_v4.py` pin变化正确报FROZEN_PACK_INPUT_CHANGED；未修改旧包或放宽校验，分测后相关30/30通过。外部模型0、新研究0、生产dispatch=false；真实语义质量与用户价值仍not_run。详见[M4记录](implementation/m4-investigation-results-20261115.md)与[ADR-0038](adr/0038-bounded-offline-investigation.md)。

2026-11-15 M3工作台：实际浏览器完成研究首页→报告→证据抽屉→返回、报告信息和运行记录恢复；旧警告可见、预算4/7、登录控件0。最终首页/报告在1440/768/390均0 FAIL/0 WARN，所有最终截图查看。Python全量805项1skip其余通过；Go全量test/build/vet与JS通过。证据 `artifacts/validation/m3-workbench-20261115`。新Runtime/Agent部署8080，无新研究或真实模型；调查Agent尚未开始。详见[M3记录](implementation/m3-workbench-20261114.md)与[ADR-0037](adr/0037-workbench-routes-evidence-drawer.md)。

2026-11-14 M2（reading5）：定向9/9通过；最终Python805项，1个既有依赖skip，其余通过；Go全量test/build/vet通过。覆盖主旨/摘要含义、KPI绑定、正文去重账本、历史比较附录、6类图、point/source篡改、旧4.0不变和Go/Python Mock Markdown/ZIP。桌面/移动/生产阅读器整页已实际查看，证据见 `artifacts/validation/m2-reader5-preview-20261114T144505Z`。新镜像部署8080；旧报告200、历史警告可见、登录控件0。未提交研究或真实模型调用；reading5 live=not_run。详见[M2记录](implementation/m2-report-charts-20261114.md)与[ADR-0036](adr/0036-argument-led-reading-charts.md)。

2026-11-14 M1（reading4）：定向7/7、相关Python56/56通过；全量Python796项，1个既有依赖skip，其余通过；Go全量test/build/vet通过。覆盖source_registry生成/冲突拒绝、claim类型与fact绑定、complete/incomplete/not_applicable、manifest及source篡改、旧3.0不变、Go/Python Mock Markdown/ZIP一致。当前Runtime/Agent镜像已部署；旧3.1/reading3列表/详情200、历史警告可见、登录控件0。未提交新研究或真实模型调用；reading4 live=not_run。详见[M1记录](implementation/m1-claim-evidence-20261114.md)与[ADR-0035](adr/0035-typed-claims-source-evidence.md)。

2026-11-14 M0（era 3.2）：Interpreter定向12/12、相关Python50/50通过；全量Python789项，1个既有依赖skip，其余通过；Go全量test/build/vet通过。新增实际Tencent TTM/YTD自由文本不可表达、未知/重复relation、编译绑定/observation/hypothesis篡改、Decimal方向、旧`.1`回放等覆盖。部署首轮旧详情400，回归确认根因为当前prompt替代run pin；修复后新Runtime旧3.1列表/详情200，历史警告实际可见，登录控件0。Runtime/Agent新镜像已部署8080；标准Agent构建因空wheel缓存失败并保留证据，最终使用已验证基座的源码overlay，禁网容器确认3.2/.2。未提交新研究或调用真实模型，3.2 live链标记not_run。详见[M0记录](implementation/m0-interpreter-numeric-safety-20261114.md)与[ADR-0034](adr/0034-program-owned-interpretation-relations.md)。

2026-11-08 解读层（era 3.1）：新增 test_research28_interpretation 9 项全过（单引用/未知引用/断言因果措辞/重复组合拒收，hypothesis 因果允许，dispatch 篡改=基础设施错误，mock 报告渲染含"非结论"标签+证据锚点+notes 声明）；reading workflow 8 项按四角色发送数（4/5/6）更新后全过；reader_v3 11 项（schema 3.2/五节）全过。**最终全量：Python 786 项全绿、Go 9 包全过（真实 PG）**。**live 全链（CN·600519，4 次真实发送）succeeded**：报告 research-nodes.3.1 / reading-policy.3.2，五节结构，6 条解读（每条引用 4-6 条获准结论、hypothesis 前缀唯一）；live 调试暴露 Go 侧五处分散的 reviewer 钉扎点（绑定/步名白名单×2/accept 工具回执/propose 角色表）——单测均绿但 live 逐层撞墙，已全部泛化修复并记录教训。v13 迁移在本地库经版本回拨重放验证幂等；旧纪元报告经回放降级路径兼容。详见[实施记录](implementation/interpretation-layer-20261108.md)与 [ADR-0033](adr/0033-interpretation-layer.md)。

2026-11-08 对照层与栈修复：新增 test_reading_positions 6 项全过（排名与 Decimal 序列一致、可比家族纪律、短序列静默、三市场 validate round-trip+markdown 含新节、篡改任一期序列值即拒）；reader_v3 11 项、reading 5+17 项、workflow 8 项、回放 3 项复跑全过；Go Reader3/Bundle 归档兼容测试过。研究链本地栈：CN·600519 全程 succeeded（3 次真实发送、prompt=3.0、27 结论/12 期），失败根因（旧数据镜像 kind 白名单＋restart 不重建 data 容器）以 124 字节 admission 工件定位并修复。样例两期报告自动无对照节（≥3 期阈值）。详见[实施记录](implementation/position-layer-20261108.md)与 [ADR-0032](adr/0032-position-layer.md)。

2026-11-08 公平性审查（附J 方向 1）：新增 11 项测试全过（合同形状/accept 与 add_option 编译路径/未知问题·非可加选项·缺失·重复四类无效判定/dispatch 篡改两例/修订闭环 verify_revision_changed/请求 <40KB）；live 回放 3 项在 3.0 纪元全过（跨纪元机械翻译：旧 add_option 异议 → 公平性判定，含全链路报告构建）；Go build/vet/全量（真实 PG）通过。live 探针公平性语法 3 发送：3/3 flagged_and_fixed（每市场 187 completion tokens 精确加回被删选项），对照旧语法同日 3/3 false_pass（~2280 tokens 全 accept）——证据 `artifacts/validation/agent-selection-bias-live-20261108T063337Z/`（公平性）与 `...T034026Z/`（旧语法）。边界：缺陷类层面单例×3 测量。详见[实施记录](implementation/fairness-review-20261108.md)与 [ADR-0031](adr/0031-fairness-review-contract.md)。

2026-11-08 Agent 增强（附J后续）：数据接入工具 14 项测试全过（正确提议 24 检查全对、错误映射精确到样本/侧/字段的 diff、篡改样本行的身份/币种/重复/浮点四例全部拒绝、mock 模型 1/2/失败三路、confirm 拒绝未验证提议）；selection_bias live 探针 3 发送（每市场恰好 1 次、无重试、deepseek-flash）全部 false_pass——每市场约 2280 completion tokens 的完整决定均为全 accept 零异议，与消融（纠错贡献 0）、附H 校准（objection_rate=0.00）互证。边界：缺陷类层面单例单模型测量，非审查合同总体 false_pass_rate。证据 `artifacts/validation/agent-selection-bias-live-20261108T034026Z/summary.json`。详见[实施记录](implementation/agent-onboarding-20261108.md)与 [ADR-0030](adr/0030-agent-onboarding-proposal-and-bias-probe.md)。

2026-11-07 Agent 价值定位（附J）：消融实验双变体×三市场 12 个 subTest 全过、经真实编译器零合同绕过；实测 V2 规则复现全部 27 条结论（逐字段），核实理由码差异 CN 0 / HK 1/3 / US 6/10（封闭集合内合法选择、范围语义不变）；决策自由度 n/n、纠错贡献 0。本轮零产品代码改动（仅新增测试资产）。四个增强方向（公平性审查、提议槽位、数据接入、异常→核实）按文档门控待产品决策。详见[实施记录](implementation/agent-value-ablation-20261107.md)与 [ADR-0029](adr/0029-agent-value-ablation-baseline.md)。

2026-11-07 阅读投影（附I）：Markdown 哈希绑定三态测试（有效/篡改/旧回退）与跨语言一致性测试（默认执行、三市场归档产物）通过；canonical 向量三端 12/12（Python 2 项、Go 1 项、node cjs）；Python 构建时无浮点断言落地；端到端验证报告写出的 `markdown_sha256` 与 Markdown 字节一致。附I 文档一处前提修正：`html()` 为测试甲骨文非死代码。详见[实施记录](implementation/reading-projection-20261107.md)与 [ADR-0028](adr/0028-reading-projection-hash-binding.md)。

2026-11-06 Agent 链审查（附H）：新增 reviewer 分档 3 项、注入探针 1 项、review_blocked PG 1 项测试全过；v28 相关 11 项复跑通过；Go build/vet 通过。校准工具实测导出 140 目标/4 运行、objection_rate=0.00/run 复现全过倾向；注入探针三市场各一例证明缺陷类可表达。人工标注（false_pass_rate 的判断输入）按用户指示暂缓；live 注入判定需批准与预算。详见[实施记录](implementation/agent-review-chain-20261106.md)与 [ADR-0027](adr/0027-review-chain-counters-calibration-tier.md)。

2026-11-06 Agent 链中段（附G）：报告 versions 新增 metrics 引擎版本并以首个非 Docker 全链路报告构建测试覆盖；质量信号实测复现附G（US blocked 37%、谓词 CN 8/US 6 种、同头句 96–100%）；按节点请求字节 p95 与附G 表一致；instant 时点公式文本随 research-nodes.2.9/presentation.2.9 版本升级落地（Go research28Prompt 同步），附F 回放资产纪元化（同纪元字节钉住、跨纪元降级＋选择重绑重建，2.9 纪元下 3 项回放测试全过）。v28 相关 11 项测试、Go build/vet 与 research28 PG 测试通过。详见[实施记录](implementation/agent-mid-chain-20261106.md)与 [ADR-0026](adr/0026-agent-mid-chain-quality-signals.md)。

2026-11-06 Agent 链（附F）：新增 live 回放 2 项、容量 1 项、图同步 1 项、profile 注册表 3 项测试全部通过；回放将 2026-10-26 三市场 live 证据（编译文档、钉住哈希、planner/analyst 请求 gate 哈希）固化为 CI 资产——planner（CN/US 首次尝试）与 analyst（三市场）请求重建与线上字节逐一致；实测发送 p95=125,369 B（24.8% 上限）、MAX_STATEMENTS=192 最坏外推 49.8% 上限。profile 注册表重构经请求哈希钉住证明零漂移。Go 零改动（build/vet 复核）；Python 全量回归通过；无真实模型调用。详见[实施记录](implementation/agent-chain-followup-20261106.md)与 [ADR-0025](adr/0025-agent-chain-live-replay-and-observation.md)。

2026-11-05 隔离层加固（附E）：Go build/vet 通过；artifacts 全套（新增主仓配额 4 项）与 runtimeapp 网关 3 项测试通过；全量 `test ./... -count=1`（真实 PostgreSQL 16 临时容器）通过；Python 新增 `test_model_gateway` 5 项通过、全量 730 项通过；JS `node --check` 通过。网关转发以 stub 上游受控验证，真实 DeepSeek 零新增外发；默认关闭下 bootstrap 字节不变。BitLocker 状态确认需管理员权限，作为运维待办记录（附E P0 运维项）。详见[实施记录](implementation/isolation-hardening-20261105.md)与 [ADR-0024](adr/0024-isolation-hardening-quota-gateway.md)。

2026-11-04 Runtime 五项代价修复（附D）：Go build/vet 与全量 `test ./... -count=1`（真实 PostgreSQL 16 临时容器，迁移 v12 含 btree_gist）通过，新增 blocked-interrupted 双链重试、账本一致/重叠/漂移、模型预算对账、预算 profile 落库、healthz 降态、Ping、强制停止守卫/幂等/终态测试；Python 725 项通过（本轮无 Python 改动）；JS `node --check` 通过。既有迁移保真测试更新为减除新列；发现并记录 runtimeapp 两个既有测试固定 physical_id 的同库重跑隔离缺陷（非本次回归）。未运行 Docker 镜像、浏览器端到端与真实容器强杀演练。详见[实施记录](implementation/runtime-hardening-20261104.md)与 [ADR-0023](adr/0023-runtime-hardening-budget-ledger-degradation.md)。

2026-11-04 Runtime 状态机（附C）：Go build/vet 通过；taskstore 全套真实 PostgreSQL 通过（含新增转换矩阵、legacy 冻结、能力矩阵、状态图一致性测试），taskapi/runtimeapp 套件通过，现有 S4–S7 与 Rapid 回归作为 characterization 基线原样通过；JS `node --check` 通过。状态图 `docs/design/run-state-machine.md` 由表生成并测试锁定。未运行真实浏览器端到端与 Docker 镜像；checkpoint_ready Phase 3/4 迁移待拍板（盘点脚本 `scripts/audit_run_states.py` 就绪）。详见[实施记录](implementation/runtime-state-machine-20261104.md)与 [ADR-0022](adr/0022-run-state-machine-and-capabilities.md)。

2026-11-04 数据层优化（附B）：Go build/vet/test ./... 全过（真实 PostgreSQL 16 临时容器，含新增 GC、双指纹判重与 legacy 回填、Decide 矩阵、Rapid 100 随机序列、MONITOR_STALE、编解码与黄金样例测试）；Python 全量 725 项通过、1 项缺 `langgraph-checkpoint-postgres` 跳过。三个市场受控封套 fixture 已带验证过的 `signal_hash`，黄金文件 `history-rule-golden.json` 由脚本再生成并被双语言测试锁定。未运行 Docker 镜像、浏览器端到端、真实来源与真实模型；旧对象/回执零迁移。详见[实施记录](implementation/data-layer-evolution-20261104.md)与 [ADR-0021](adr/0021-signal-fingerprint-dual-hash.md)。

2026-11-04 后续：Go 全量测试、build 和 vet 通过；Python 数据来源 82 项、历史相关 55 项、9 项共享 schema 定向测试与 11 项阅读工件测试分别通过。全量重跑 716 项，1 项因主机缺少 `langgraph-checkpoint-postgres` 跳过，其余通过；前次 713 项、11 error、1 skip 的失败结果保留。Go/Python 共享黄金样本、历史查询投影、JavaScript 语法及受控模拟 DOM 验证通过；没有真实浏览器、Docker、数据库或在线来源端到端验证。详见[后续实施记录](implementation/data-layer-followup-20261104.md)。

2026-11-04 数据层 P0：Go build、vet、沙箱外全量 test 通过；沙箱内 runtime 回环 socket 访问被系统拒绝，沙箱外同测试通过。Python 受控 `test_data_*.py` 82 项、`test_history*.py` 53 项、新 CN 行业与勾稽定向 7 项通过。全量 Python 执行 713 项，11 项 error、1 项 skip，未通过；多个错误由已有四个 financial-evidence schema 缺少 `$id` 触发共享注册失败，另有 Windows 临时目录清理权限错误。单独重跑 `test_contract_schema` 3 项仍因缺失 `$id` 错误；这四个历史 schema 本轮没有改动。没有真实来源、生产 PostgreSQL/Docker、网页或模型验证；独立 CLI 质量工件尚未接入运行时。详见 [实施记录](implementation/data-layer-p0-results-20261104.md)。

2026-10-20历史接入 I0：静态源码核查已执行，范围 C 及三市场非金融报告/金融股只展示已获用户确认；指标与兼容等设计待确认。源码依据与工具读取异常见 [I0核查](implementation/history-integration-audit.md)，独立 hash 见 [I0索引](evidence/history-integration-i0-20261020.json)。本轮 host/mock/PG/Docker/来源/模型/浏览器测试均 not_run，未改产品源码，不以 D1 或 S2～S7 计数作为新验收。

状态约定：pass已执行通过，fail已执行失败，blocked外部依赖阻塞，not_run尚未执行。部分断言通过不把整项AC标pass。

2026-10-16当前：S0～S7项目基线已完成。18项AC按下表限定的本机受控/真实来源证据范围通过；未实现扩展、生产强隔离与性能基准不在完成声明内。S4/S5/S6各自原始索引/raw均保全，当前源码使用独立S7索引。

2026-10-20 D0数据组件审查：当前主机Python3.14.3运行`python -m unittest discover -s tests/python -p 'test_data_*.py'`，81项通过；`test_source_contract.py`1项通过，均为受控来源/本地ASGI。受限环境先在异步首项等待并40秒超时，同一命令主机权限下完成，不修改产品代码；不作为产品失败或实时网站连通性证明。新增历史三表、候选字段和19期依赖尚未现场验收，见[数据审查与D1门槛](refactor/DATA_PIPELINE_REVIEW.md)。本次不改历史证据索引和原raw。

2026-10-20后续数据层交付：用户将本轮限定为独立数据获取/标准化/缓存/验证，并确认扩展沪深金融、港股、美股、SDK优先及24小时缓存。已完成7直接SDK案例、8证券20期三表/财务事实（展示12期、17字段）、全部最终封套原始响应重放/JSON schema、3实际本地TCP缓存案例及一份银行正式PDF8金额核对。新19项金融语义/缓存/API/进程退出检查通过；最终全量Python192项中191通过、1缺langgraph-checkpoint-postgres依赖跳过。证据：[d1-history](evidence/d1-history-20261020.json)；详细范围：[数据层使用与验证](implementation/history-data.md)。新增Docker/Go/PG/真实模型及网页接入本轮未运行，不沿用旧证据充作新验收。D0的19期估算已修正为累计报表最多20期依赖。

## 开工验证

| ID | 内容 | 当前状态 | 验证入口 / 证据 | 下一动作 |
| --- | --- | --- | --- | --- |
| V-ENV | Go/Python/Docker/WSL环境 | pass | `artifacts/validation/environment-docker-ready.json`，Engine29.8.2/API1.56；实际工具Python3.12.13 | 完整服务依赖在S2/S4另验 |
| V-SDK-COMPILE | Moby版本编译/本地边界 | pass | `artifacts/validation/stage1-offline-20261015T021312Z.json`：10项Go顶层检查 | 后续修改相应复测 |
| V-SDK-CONTAINER | API协商/真实Go→工具输入输出 | pass | `artifacts/validation/tool-container-20261015T021319Z.json`，结果与主机参考一致，退出/清理确认 | 不代表完整Agent/持久任务完成 |
| V-FIN | Decimal六指标/四规则/期间与缺失 | pass（固定工具范围） | 最新offline证据28项Python检查；实际容器结果一致 | 真实来源口径S2另验；不将合成样例计入AC-01 |
| V-ISO | 实际禁网/只读/资源/超时/输出与清理 | pass（本机受控范围） | 七项实测`artifacts/validation/container-isolation-20261015T021330Z.json`；[汇总](evidence/s1-20261015.json) | 换后端或改变工具策略需相应复测 |
| V-SOURCE | 三公司真实来源与口径 | pass（S2三公司范围） | [S2验收](implementation/s2-validation.md)：33请求、45对象hash、三份完整数据快照及实际Docker工具；[精简证据](evidence/s2-20261015.json) | S4继续真实模型/报告，不扩大为所有公司逐份审计 |
| V-SOURCE-CONNECTIVITY | 三公司有限公开端点/两期三表 | pass（探针范围） | [source-probe记录](implementation/source-probe.md)：22次请求、22份hash一致 | S2完整验证已另记录，保留探针边界 |
| V-SOURCE-FIELDS-600519 | 一份官方H1原文与四字段/两期间 | pass（早期8项金额） | `artifacts/validation/source-probe-600519-field-audit.json`，原文与渲染核对见模块记录 | 已由下行三公司三表审计补齐，保留历史证据 |
| V-SOURCE-FIELDS-3 | 三公司三表原文、两期六字段 | pass（48项比较） | [六份PDF审计](implementation/s2-source-audit.md)，最新/同期各期末及表头/单位核对 | 非金融字段映射需版本管理，未知口径仍停止 |
| V-DATA-OP | 幂等/代际/取消/退出/ACK/有界容量 | pass | S2控制基础＋S3完整103 Python回归；[operation记录](implementation/s2-operations.md)，新增交易所提示HTTP到provider验证、Go持久ACK outbox | S5继续指定故障窗口与恢复 |
| V-DATA-ARTIFACTS | 双hash/原响应/证据/不可变发布 | pass | S2三公司原响应/快照与ACK；S3补数据库owner/run归属、下载及重启持久性 | S4报告新增归属另验 |
| V-DATA-LINUX | 锁定依赖在Python3.12兼容 | pass | S2镜像64项历史基线；S3更新镜像67项控制测试，无跳过，非root/禁网/RO/退出清理确认 | 模型/LangGraph依赖留S4独立安装 |
| V-S3-STORE | 持久run/attempt/operation/预算/队列 | pass | 11项账本测试（10项真实DB），[S3验收](implementation/s3-validation.md)，并发准入/FIFO/未知退出与重复迁移争锁回归 | 未独立跑满1 active＋20 queued；S5恢复另验 |
| V-S3-API | 两用户/CSRF/同源/工件归属/持久会话 | pass（S3对象范围） | 10 HTTP＋1 PG会话；实际Docker下载隔离及进程重启保留 | S4报告、S6订阅新增对象继续扩展 |
| V-S3-RUNTIME | 真实动态Worker/任务重启/中断对账 | pass | `s3-runtime-20261015T065326Z/manifest.json`34项，最终镜像；4项Runtime真实DB控制回归 | 不等于S5公开resume/pause/cancel |
| V-S3-COMPOSE | 完整三服务拓扑/实际Worker策略/在线任务 | pass | `s3-compose-20261015T065206Z/manifest.json`28项；两任务checkpoint_ready、实际退出/清理确认，卷保留 | S4接模型、正式发布与网页 |
| V-S3-REGRESSION | 当前完整源码回归与修复镜像 | pass | 103 Python/60 Go/vet；更新生产Linux数据镜像67项无skip；[精简证据](evidence/s3-20261015.json) | 核心实现变更再运行适当验证 |
| V-MODEL | DeepSeek可用模型与真实工具调用 | pass（S4） | 两真实模型样例分别选择现金流/负债工具，三公司在线模型报告成功；[S4验收](implementation/s4-validation.md) | 每run六次发送许可上限；不当成供应商费用统计 |
| V-S4-GATE | 同步checkpoint/固定gate/当前许可 | pass | 真PG/Linux门槛8项、最终Agent镜像17项禁网工作流测试 | 用户控制及跨attempt故障验收S5继续 |
| V-S4-REPORT | 严格claims/隔离复核/原子正式发布 | pass（S4范围） | 19项taskstore：并发唯一发布、事件异常整事务回滚、预算边界；真实五正式报告 | 进程级精确崩溃窗口S5另验 |
| V-S4-LIVE | 三公司/两工具/无效Key | pass | 四suite95检查，六run五正式/一认证失败，17发送预留；[精简证据](evidence/s4-20261015.json) | 显式样例不计真实财报；保留早期失败记录 |
| V-S4-WEB | 页面、导出、身份与展示 | pass | 14受控DOM＋18实际浏览器检查；网页另提交300750成功正式报告，3发送预留 | 监测对象待S6新增 |
| V-S4-REGRESSION | S4历史主机/数据库与镜像 | pass | 141 Python/72 Go/vet，23实际PG；Linux17，无Python skip、Go独立Docker探针1skip | 历史源码/镜像/hash见S4索引，不要求旧source匹配S5 |
| V-S4-SECRET | 本机配置/共享记录/检查点 | pass | 示例Key清空，实际检查点1743426字节及服务配置无模型Key；共享文件扫描见s4-delivery-check | 密钥仅由本机程序读取，不在工具输出中展示 |
| V-S5-STORE | 持久控制/恢复/版本与预算/候选 | pass | `s5-taskstore-20261015T090832Z/manifest.json`：28顶层、26真实PG、0skip、vet；当前步骤暂停收尾、24并发Resume/FIFO、六发送重用、未知模型、取消/发布竞态 | 受控事务断言与Docker案例分列 |
| V-S5-AGENT | 持久gate暂停/新许可/只读摘要 | pass | `s5-agent-workflow-20261015T092345Z/manifest.json`：正式Linux镜像24项实际执行、0skip、network none | 不计为真实模型调用 |
| V-S5-WORKER | 七键paused/helper/真实资源核查 | pass | `s5-worker-controlled-20261015T091707Z/manifest.json`：13顶层及vet；固定受限inspect、未知创建/清理失败拒绝、含exited资源查询 | SDK替身测试由下行真实Docker证据补充 |
| V-S5-REGRESSION | 当前源码完整主机/真实PG | pass | `s5-regression-20261015T092517Z/manifest.json`：147/148 Python通过、1精确依赖skip；Go90通过、1 opt-in Docker skip；33真实PG、vet，源码起止hash一致 | Python缺saver单项在正式Linux24项中实际执行通过；skip不计pass |
| V-S5-LIVE | 生产镜像控制/同快照恢复/唯一发布 | pass（所列2 case） | `s5-runtime-live-20261015T092601Z/manifest.json`：20断言；在线600519在metrics gate暂停后恢复为1份partial报告，3真实发送预留；sample活动取消为0发送 | 2个live配置case只有1个实际模型任务，不声称供应商推理中暂停/取消 |
| V-S5-FAULTS | 真实Go中断重启/3保存间隙/未知模型 | pass（本机受控） | `s5-runtime-faults-20261015T092813Z/manifest.json`：5case/58断言；三发布前间隙恢复、queued取消、unknown模型拒恢复且不退款、资源清理 | 全部mock/外部模型调用0；没有正式发布后精确kill案例 |
| V-S5-CANCEL-EFFECTS | 实际模型未决Worker/执行中工具取消 | pass（受控执行） | `s5-cancel-effects-20261015T093530Z/manifest.json`：2case/28检查；运行标记与独立退出/移除证明、操作结算、无发布、执行位释放 | 模型替身与固定测试工具，外部调用0；093436采样失败原记录保留 |
| V-S5-WEB | 控制状态/重复点击/摘要/权限 | pass（所列场景） | 19受控DOM、14原流程兼容、28实际浏览器分别通过；`s5-web-browser-20261015.json`含fetch前sample暂停、刷新同run恢复、实际取消、A/B控制/检查点/报告拒绝、409/403及两截图 | 浏览器3＋4＝7真实发送预留均保留；第一次取消点击未发控制，不能计取消成功；不计真实公司财报 |
| V-S5-SECRET | 最终检查点/服务配置/示例/资源 | pass | `s5-secret-boundary-20261015.json`：6项、1,470,072字节检查点不含模型Key；正式Agent/live配置恢复、无动态资源/未完任务 | 扫描晚于全部选定运行与浏览器，不输出密钥或其摘要 |
| V-S5-CLEANUP | 常驻服务退出与卷归属 | pass | `s5-cleanup-20261015T094427Z.json`：3服务退出确认并移除；数据库/工件两个命名卷保留 | 容器清理不代表数据删除；再次start建立另一组独立环境 |
| V-S5-DELIVERY | 当前交付hash/历史证据保全 | pass | `artifacts/validation/s5-delivery-check.json`：125source/16delivery/45raw/4历史失败hash，84Python AST、19文档122本地链接、669共享文件秘密扫描通过 | S4原始45份raw、索引和DOM保持一致，不比对历史source与当前S5源码、不重写旧证据 |

| V-S6-REGRESSION | 当前源码/真实PG | pass | `s6-regression-20261015T112312Z/manifest.json`：172/173 Python通过、1主机PG saver依赖skip；Go117通过/1opt-in Docker skip、49真实PG、vet；源码起止hash一致 | 主机skip由正式Linux33项实际执行补充 |
| V-S6-COMPONENTS | 数据/Agent/迁移/API/DOM | pass | Linux数据81/Agent33零skip；独立账本41含38真实PG/v4→v5；API5顶层/vet；监测DOM28/S5兼容19 | 组件与实际Docker分列 |
| V-S6-DOCKER | 版本/基准/重启/在线模型 | pass（10案例45检查） | `s6-runtime-controlled-20261015T112503Z/manifest.json`：9case37断言，mock12发送预留/外部模型0；`s6-runtime-live-20261015T112602Z/manifest.json`：1case8断言、在线600519/真实模型3次预留、1份partial；相同数据不新增模型/研究 | 受控时钟、人工财务版本与真实市场披露分列 |
| V-S6-WEB | 实际网页/partial水位/权限 | pass（24检查） | `s6-web-browser-20261015.json`：创建、完整报告seed、启停、冷却、历史、刷新、报告/重用监测、A/B404、1440/390视口；浏览器前后8run/15发送预留不变 | 未新增模型/分析；截图原始hash可核查 |
| V-S6-SECRET-CLEANUP | 秘密/资源/证据 | pass | 6项秘密边界、937727字节检查点；正式Agent/live恢复；3服务退出移除、两个卷保留；S4/S5各45份raw保全 | [S6证据](evidence/s6-20261015.json)，最终交付检查另留证 |

| V-S7-RETRY | 关联新run冻结重试/预算/权限 | pass | schema6、owner/幂等/并发/满队列真实PG，S7实际Docker与浏览器冻结重试成功；无快照仅查询最新 | 新身份hash与原金融值区别，独立预算显式可见 |
| V-S7-REGRESSION | 当前代码/PG/依赖复用 | pass | `s7-regression-20261016T064632Z/manifest.json`：121 Go/52真实PG/vet、172 Python通过/1精确主机依赖skip，独立Docker探针1skip | 正式Python源和镜像未变，Linux33/81原实际证据按hash复用 |
| V-S7-MIGRATION | v5→v6/旧行与预算/重复迁移 | pass | `s7-migration-20261016T064434Z.json`：独立临时PG先真实v5再升级，旧paused/2模型预算/123456微秒保留 | 临时容器退出删除 |
| V-S7-FAST | 执行中pause/冻结恢复/发布后kill | pass（4案例27检查） | `s7-runtime-fast-20261016T064438Z/manifest.json`：冻结新run、模型替身/固定工具运行中pause、来源配置变化后旧snapshot恢复、正式提交后实际kill/重启唯一报告 | mock/外部模型0，人工来源变化不计市场实际新公告 |
| V-S7-LONG | 实际队列容量/十分钟超时 | pass（1案例6检查） | `s7-runtime-long-20261016T064615Z/manifest.json`：1active+20queued/溢出429、排队取消无attempt、墙钟602.05秒/active601.08秒后failed与退出/释放 | 没有修改数据库时钟或预算；包含启动/停止收尾，不计复杂推理十分钟 |
| V-S7-WEB | 冻结/非冻结失败与实际重试/权限 | pass（14实际检查） | `s7-web-browser-20261016.json`：两重试入口/新预算、关联新run、排队取消、刷新、无快照无冻结重试、CSRF/字段/owner拒绝、桌面移动 | 浏览器child实际attempt0/模型0；另外28监测DOM和19 S5兼容通过 |
| V-S7-SECRET-CLEANUP | 正式配置/秘密/退出与保全 | pass | 最终6秘密检查、966929字节checkpoint/配置无模型Key；3服务确认退出删除、两个卷保留；S4/S5各45与S6的148份raw保全 | [最终索引](evidence/s7-20261016.json)，交付检查另留证 |

## PRD验收台账

| AC | 验收主题 | 阶段 | 状态 / 证据 |
| --- | --- | --- | --- |
| AC-01 | 三公司真实联网/模型报告 | S4/S7 | pass（S4三公司）：600519/000858/300750在线、来源确认最新、真实模型、正式报告/下载/归属/图结束均通过；S7保留历史真实来源范围，不计重新发送 |
| AC-02 | 范围/格式/来源错误区分 | S2/S3/S4 | pass（当前研究入口）：S2来源边界、S3格式/交易所提示，S4网页真实错误提示及输入拒绝通过；S6格式/状态/来源失败和等待已另验 |
| AC-03 | 最新定期报告与更正筛选 | S2 | pass：12项公告选择控制案例、三公司全类别实际来源验证；明确/未知期修订边界见S2验收 |
| AC-04 | 最新数据待收录/公告失败 | S2/S6 | pass（所列受控监测情景）：S2稳定来源错误/诊断与不回退旧期；S6实际Docker waiting_data/revision_unconfirmed/来源失败无伪造分析、基准保持通过；不声称真实市场刚发布且未入库时已现场复现 |
| AC-05 | 同期间累计/单位/归属/零负基数 | S1/S2/S4 | pass（当前计算/研究范围）：固定负例、三公司原文48项及实际快照；页面区分累计/单季/unknown、六指标和证据展示通过 |
| AC-06 | 两补充工具真实模型轨迹 | S4 | pass：显式现金流/负债样例由真实模型自主选工具、沙箱执行、严格解释、正式发布；未强制tool_choice |
| AC-07 | 错工具/证据/数字/原因/Key | S4 | pass（当前工具协议）：受控负例拒绝未知工具/越权参数/数值方向引用/无证据原因；早期真实错误claims失败不发布；真实无效Key认证失败释放执行位 |
| AC-08 | 安全边界暂停 | S5/S7 | pass（本机受控/已有真实来源范围）：S5 gate/许可/在线metrics暂停；S7实际Docker模型替身和固定工具running持续窗口提交pause，当前步骤结果保存/执行退出后才paused，恢复保持累计预算，无外部请求撤回承诺 |
| AC-09 | 并发恢复唯一attempt | S5 | pass（当前恢复协议）：真实PG24并发Resume只排队一次、FIFO/预算保持；实际Docker重复恢复同run、epoch1→2且只一份报告，见V-S5-STORE/LIVE |
| AC-10 | 旧执行确认与旧快照恢复 | S5/S7 | pass（受控来源变化）：S7实际Docker在paused后改变可信样例来源配置，再恢复同run/epoch2，原snapshot/hash与模型累计预算保持；新run冻结重试也验证两期财务值相同且无新来源operation。不声称真实市场现场发布新财报已复现 |
| AC-11 | 取消/成功竞态与资源清理 | S5 | pass（组合证据范围）：真实Docker queued/active/模型未决Worker/运行中固定工具取消无发布并清理；暂停态取消和取消/发布互斥、迟到回包不能改终态由真实PG及受控DOM验证，见V-S5-CANCEL-EFFECTS/STORE |
| AC-12 | 发布崩溃窗口/重复提交 | S4/S5/S7 | pass（所列窗口）：真实PG并发唯一/事务回滚，S5三发布前保存间隙；S7正式报告已提交并读取后实际kill Runtime、同卷重启，原报告/预算/epoch不变、正式行和发布事件各一份 |
| AC-13 | A/B服务端权限 | S3/S4/S5/S6 | pass（已有对象）：任务/列表/事件/工件/正式报告/下载与S5控制/检查点均检查owner；S5实际浏览器三控制/检查点/报告均跨owner404、列表为空，实际Docker及真实PG拒绝通过；S6监测列表/详情/事件/检查/启停/移除及关联报告真实浏览器404、Docker与真实PG拒绝通过 |
| AC-14 | 实际工具隔离/资源限制 | S1/S5 | pass（所列本机实验）：S1七项隔离实测；S5实际运行中固定工具取消、独立退出/删除及操作结算通过；未增加生产隔离等级或性能基准声明 |
| AC-15 | 监测版本乱序/partial/去重 | S6 | pass（人工版本/本机实测）：真实PG事务与Docker V1/V2/V3、partial不推进/不解除、旧版本迟到不倒退、冻结生成基准与发布时基准分开、相同hash无重复研究/模型、规则新增和不可比较；原子失败回滚另由真实PG验证 |
| AC-16 | 监测等待/失败/重启 | S6 | pass（所列情景）：实际Docker等待/修订/失败明确、重启仅当前检查/不重复分析；60秒立即429真实API、后续步骤私有时钟推进；9点调度按嵌入时区受控测试，未等待跨日真实新公告；未知退出保持占位由真实PG/HTTP源实验验证 |
| AC-17 | 状态/队列/预算/资源重启 | S3/S5/S7 | pass（本机实验范围）：原PG FIFO/六发送/累计时间水位/恢复，实际Docker重启；S7实际1active+20queued、溢出429、排队取消无Worker，真实墙钟602.05秒/active601.08秒后failed、资源退出/释放，未修改数据库时钟或预算。不计吞吐基准或十分钟复杂金融推理 |
| AC-18 | 显式样例/在线隔离 | S1～S7 | pass（当前各层）：工具/来源/任务/报告/网页/导出/监测/重试区分sample与online、不自动回退；S5/S6/S7 mock案例外部模型0，S4/S6真实调用按原证据保留；S7新run重试继承来源证据，独立manual研究不推进监测基准 |

## S5证据保全与未交付范围

主机回归、正式Linux Agent、真实PostgreSQL、DOM、实际浏览器、实际Docker与真实模型各自计数，不相加成唯一测试总数。模型发送预留不等于供应商计费。最终报告partial仍是通过严格校验的正式报告，但不能称complete。

`scripts/check_stage5_delivery.py` 在最终索引pass后核对当前生产源码、额外交付脚本/fixture和原始附件hash，遍历全部Python（含tests/fixtures）AST及全局/S5/ADR0007文档链接/围栏；Key只留内存扫描，不输出值或摘要。S4精简索引固定SHA-256 `8ec3f033eeb606dafdf2477b89abb2076abdfa5d28106f7cff04d604cd1b1435`，其全部原始raw附件继续复核，DOM原件固定`190411c13ee99dd00c9d80d748b78cb26465031ccebe5178f8a75dab56be0358`，不要求历史source与S5源码相等。历史失败manifest与原始附件保留，后续成功不覆盖失败。

S7已交付failed且有冻结输入的新run关联重试；Resume仍只恢复paused/interrupted并保留预算，冻结前失败只重新查询最新。18项AC按上表证据范围通过；部分成功报告的同版本公开重试、Kubernetes/MicroVM、生产吞吐和强隔离仍未实现，不扩大为全部PRD扩展已完成。

## 单次记录模板

```text
验证ID/阶段：
时间、环境、代码/依赖版本：
执行入口与条件（不含秘密）：
预期：
实际：
结果：pass / fail / blocked
证据文件：
失败原因、修复/复测或下一动作：
```


## 2026-10-20 数据产品接入交接文档

本次仅核查源码并新增交接/启动提示词，同步状态及过程记录。校验新文档UTF-8与本地链接；未改运行代码，未重跑历史192项测试，未运行Docker或模型。I0～I5是待确认方案，不代表接入已通过验收。


2026-10-20 I0离线可行性：8份D1封套与原索引SHA256一致；新增12展示期依赖非空统计，证据[独立feasibility索引](evidence/history-integration-feasibility-20261020T120841Z-0071ea.json)。只证明历史工件一致及依赖存在，不验证公式/期间/行业资格；host回归/PG/Docker/浏览器/实时来源/模型均not_run。指标和兼容候选尚未批准。


## 2026-10-20 用户确认 M2、TTM、K1

- 用户原文：M2，加入 TTM，K1。已确认十项M2指标、加入TTM，以及旧功能/旧合同继续可用、新流程独立版本且不迁移旧数据。
- 新增docs/implementation/history-integration-design.md待确认草案；TTM字段/同比、逐期计算范围、异常政策等尚未确认。未将候选方案整体追认为批准。
- 本次只更新设计和决策记录，无产品源码/数据库/服务变更，无新增测试、联网来源或模型调用。


## 2026-10-20 TTM与严格计算政策确认

- 用户原文：五项加同比、逐期计算、同意严格政策。确认五项TTM及各自同比，对12展示期逐期计算，最多20期依赖；采用已提议累计法、实际财年核对及非正分母/不可比处理。
- 已更新当前设计状态；新增docs/implementation/history-integration-monitor-options.md，F1刷新/V1触发/S1调度均为待确认候选，规则/基准及部署等后续确认。
- 此次仅源码静态核查与文档记录，无产品改动，host/PG/Docker/浏览器/来源/模型测试均未运行；未覆盖旧证据。


## 2026-10-20 刷新与监测行为确认

- 用户对上一轮三项答复“同意三项”，确认F1有效缓存作为普通查看/新研究输入、强制最新/监测强刷；V1首次订阅及新报告期/12展示期17字段/实际依赖有效变化自动研究；S1启动/每天北京时间09:00检查、手动60秒冷却。
- 已同步设计与候选文档；规则阈值和partial基准尚未确认。源码确认旧publishMonitor在整体partial时提前返回，不推进基准；新流程提供逐规则B1与整份B2的可评审取舍，不自动变更旧语义。
- 此次仅静态核查、决策和设计记录，无产品源码或服务/数据库变更，无新增来源/模型或回归验证。显式猜测的测试文件不存在，不据此声称已有对应测试覆盖。


## 2026-10-20 四条规则与B1确认

- 用户原文：启用四条，B1。确认新版最新一期四条演示规则与逐规则基准，明确允许整体partial时证据完整且可比较的规则独立更新/解除；K1旧订阅保持原行为。
- 已同步设计及监测文档；新增docs/implementation/history-integration-operations-options.md，O1必要行业/财年元数据、O2部署容量、O3真实模型验收预算均待确认。
- 本次仅源码读取和设计记录，无产品/服务/数据库变更，无新增host/PG/Docker/来源/模型/浏览器测试。旧证据保留，新的候选不当成已实现。


## 2026-10-20 O1/O2/O3确认与完整设计提交

- 用户原文：同意三组。批准必要行业/财年元数据有界补充；数据容器1CPU/1GiB/128PID、临时256MiB；新缓存2GiB/新冻结3GiB、达到上限拒写不自动删；新版每owner10订阅与旧独立计数；三市场各1个live run/累计18次发送预留，失败未知计数，不自动追加。
- 已创建docs/implementation/history-integration-contract.md（review-1），统一公开API、v7增量迁移、合同路由、可信冻结/限量、严格指标证据、B1事务基准、部署和I0～I5验收。具体技术设计等待用户最终确认后实施。
- 新核查发现schema.sql到v6、Migrate仅version<6执行，runs和monitors有六位CN硬CHECK；旧工具schema锁定0.1.0，Agent/Worker/模型边界各不相同，均在主设计列明。
- 产品源码未改；本轮功能测试/PG/Docker/浏览器/实时来源/模型均not_run。只验证文档链接、设计工件hash及被检源码未变，历史证据不覆盖。


## 2026-10-20 I1核心首次实现与主机验证

- 新增internal/history跨语言canonical、三市场身份/期间/17字段和原始来源金额绑定验证；typed历史Go客户端；独立HistoryStore、owner/run收据和跨进程OS配额锁。Python缓存增加2GiB配额/不可变发布，SDK可配置可写工作目录。
- 核心主机证据artifacts/validation/i1-history-core-20261020T130650Z-f167df/manifest.json通过：三包Go测试、全项目Go构建、相关vet、22项Python历史/配额测试。D1原raw仅读取核对，受检源码检查期间稳定。
- 首轮受限环境旧工件Windows文件发布AccessDenied、Python子进程等待，主机权限重跑通过；Docker初次不可达/WSL受限，主机启动现有Desktop后Engine29.8.2可达。新增测试曾误用不存在jsonBytes，改用json.Marshal后通过，产品未因环境问题放松校验。
- Linux镜像独立准备保留两次失败索引：c70d920dde32（jsonpath无binary wheel）、8151e129aea8（源码wheel缓存尝试写只读/root/.cache）；现改为构建wheel并关闭pip缓存。57个wheel约131MB已取得，最终锁/镜像尚未验证，不声明I1完成。


## 2026-10-20 I1真实Linux/来源/PG证据

- 独立Linux SDK镜像构建通过：artifacts/validation/i1-history-image-2cbc11c8f447.json；固定镜像sha256:e943a758dcc1f05a2ec1caf4bdac2175ef03d8048e23fe3cb4a80ed75bc7fb33，Linux wheel锁单独生成。
- 正式镜像UID10001、禁网22项历史/配额测试及SDK导入通过。真实CN600519/HK00700/USAAPL各联网+命中缓存共6例，20期/展示12期、Go验证操作receipt/source绑定/冻结/ACK通过；缓存0次新请求，全部partial。证据artifacts/validation/i1-history-container-20261020T131541Z-9a79ed/manifest.json。所属容器均清理，缓存卷保留。
- 第一次容器实验因新卷初始化助手cap-drop导致CHOWN拒绝，已仅给初始化助手增加CHOWN、先chmod后chown；失败4eeba6原日志保留，正式服务不增加能力。
- v7增量schema和版本分支、三市场历史账本/幂等、旧列表隔离已加入。真实PG三包98项最终零skip通过，包括v6旧paused/2次预算/123456微秒和旧行全部字段保全、重复迁移、历史/旧同键隔离。最终证据artifacts/validation/i1-history-pg-20261020T132346Z-fb50a5/manifest.json。前次74295c仅因验证脚本漏设会话测试FINRUN_S3_TEST_DSN出现1skip，所有执行项通过；未覆盖旧记录。
- I1尚待必要行业/财年证明、新分析封套及故障/大小边界补充；I2～I5未开始，不把核心证据当整轮交付。


## 2026-10-20 I1分析证明接入与修复

- 新增history_analysis_bundle/history-analysis-envelope.1.0，独立保存行业/当前财年资料；沪深类型HTML、港股SDK公司资料、SEC SDK主submissions资料均绑定原始响应。SDK禁止完整提交分页/全文，额外元数据与原历史共享32请求/12MiB/120秒上限。当前财年末不冒充历史财年证明。
- 新增共享SEC官方444个SIC标识及恒生业务类别名称映射；只精确匹配来源标签，边界/未知保持unconfirmed；不是证券白名单。来源出处写入目录，未复制恒生分类定义或整份PDF。
- Python/Go新增元数据重放、行业伪造重算hash拒绝、共享预算等检查。28项Python历史相关测试通过，三市场Go分析fixture校验通过。新测试先暴露注入时钟未用于metadata观察时间及Windows锁空文件首开写入竞争，均已修复并保留本次过程。
- 最终真实PG证据fb50a5为98项零fail/skip，旧行保全和新增合同隔离通过；先前manifest仍保存。新Python源码需要新镜像，不将原22项Linux/六来源案例追认为新源码验收，当前正在离线重建。


## 2026-10-20 I2实测通过与I3/I4进行中

- 网页阶段主路径通过：artifacts/validation/i2-history-web-20261020T141008243Z-4a43dd/manifest.json，真实Chromium三市场查询、12期17字段、原币与缺失、JSON/CSV、显式旧版本、桌面/390px移动端、跨owner/旧入口隔离及CSRF；模型发送0。移动长hash溢出已修复，旧失败证据保留。
- 故障/持久化通过：artifacts/validation/i2-history-faults-20261020T141819Z-34f01c/manifest.json，停止所属data后强刷明确失败且不回退；离线旧版本可查看；取消终态与共享执行位释放；重启所属Runtime后原会话/原数据响应hash一致。
- 真实PG报告事务扩展后100项零fail/skip通过：artifacts/validation/i1-history-pg-20261020T143207Z-85c8e5/manifest.json。I3/I4正在变更中的源码不追认为该旧镜像功能证据。
- I3已新增source-fiscal-plan.1、M2十项与五TTM/同比、最新四规则及V1投影；7项独立手算/缺期/半年报/52-53周/币种范围/非正分母/利润变号反例通过。真实三市场冻结输入可离线生成计划，HK成本与US合并净利润缺失保持unknown，CN的analysis complete不代表17字段全齐。
- I4独立图、claims和计算重放校验、mock/live显式bootstrap、独立研究API及冻结重试正在接入，尚未完成端到端验收。旧查询研究只补充有界元数据，并从Go冻结旧金额构建，不依赖Python旧缓存存在；元数据继续扣原观察的请求/字节/可证明剩余时间。真实模型发送尚为0，I5未实现。


## 2026-10-20 I4/I5执行证据与新增营收口径决策

- I4三市场真实来源+mock完整报告与只读检查点通过：artifacts/validation/i4-history-mock-20261020T144005Z-9143ba/manifest.json。CN分析complete，HK/US partial；此证据仅证明当时映射下执行/冻结/校验/发布机制，不能替代正式报表口径核对。
- I5真实来源首次检查→mock自动研究、CN/HK各4条确定规则基准、US3条（合并净利润缺失规则unknown）、同值刷新不重建研究、冷却、跨owner、暂停占额和基准重启读回通过：artifacts/validation/i5-history-monitors-20261020T150534Z-801cb7/manifest.json。验收结束三订阅均暂停，真实模型调用0。
- 新增内部history_check固定Worker，沿用共享队列/活动位、operation和退出证明；允许固定观察工具、禁止模型。追加v8迁移支持此流水线和持久3run/18发送验收账本；旧v6/v7证据不改写。PG最新104项零fail/skip：artifacts/validation/i1-history-pg-20261020T150650Z-964729/manifest.json（不包含之后增加的live预算测试）。B1两项事务测试覆盖partial单条解除、unknown、域变化、迟到、A→B→A、故障回滚及重复发布。
- 首次I5详情因联表comparison_scope列歧义失败cdcb11，修复后增加真实PG API回归；此前Go1.24不支持WaitGroup.Go的测试编译失败c28252也已保留并修正。
- 正式报表抽查CN2025、AppleFY2025对应金额一致；TencentFY2025总收入751766百万元，而现有映射“营业额”743689百万元，差额8077百万元等于Others。原raw已有“营运收入”004001999=751766百万元，直接可绑定，不需加总。已向用户异步提出金额映射/分析口径决策；在回复前不改已批准映射，不执行依赖此决策的港股live验收。此前HK mock报告保留，不能据其宣称总营收相关指标口径正确。
- 本轮尚未完成：该新增决策后的实现和复验、最终Linux禁网/边界和全量回归、网页研究与B1最终截图、恢复/冻结重试专项、最多3run/18发送真实模型验收及完整收尾文档。严禁提前宣布整轮完成。

- 正式口径证据：docs/evidence/history-formal-spot-check-20261020T151816Z-e002dc.json。


## 2026-10-21 I1～I5 当前实现、最终 mock 验证与待决定项

- 主要链路已实施：多市场网页 12×17 原币查看/导出/版本；M2 十项＋五 TTM 金额及各同比，12 期逐期计算；新版固定 Agent、claims 重算校验及报告；B1 逐规则监测；v7/v8 与 K1 分支、暂停/恢复/冻结新 run 重试。完整说明见 docs/implementation/history-integration-implementation.md，整轮尚未最终验收。
- 最终 Runtime 镜像 6a8b9664043a、数据镜像 0b68ef44204f、Agent 镜像 f654b0314dab；本机 127.0.0.1:8080 保持 mock，所有测试订阅暂停，数据库/工件/缓存卷保留。最终状态证据 artifacts/validation/history-final-state-20261020T161335Z-54230b.json：8 次内部历史检查均零模型预算和 model 操作，活动位空闲，真实模型 run 和发送预留均 0。
- Go 全量 build/test/vet 通过，主机 155 pass/63 skip；Python 221 项/1 skip（主机缺 langgraph-checkpoint-postgres），该跳过项在固定 Linux Agent 中通过。Linux 禁网数据侧 31 项、Agent/旧工作流/控制/监测上下文 49 项全部通过，证据 i1-history-container-20261020T155535Z-7e8514。真实 PostgreSQL 三包 106 项零 fail/skip，证据 i1-history-pg-20261020T160935Z-66a0fb。主机 DB skip 不计为 DB 通过。
- 最终真实 Chromium 查询证据 i2-history-web-20261020T161154637Z-c06fce；已有报告/12×20 指标/检查点/下载/B1 比较域及报告跳转/移动截图证据 i5-history-report-web-20261020T161211925Z-44b743。HK 仅证明界面，不证明总收入口径。最终强刷失败无回退、显式旧版本离线读取、取消与重启证据 i2-history-faults-20261020T161310Z-99d6a9。
- 真实 Docker 暂停→重启→恢复发布证据 i4-history-controls-20261020T161117Z-23a9c6；强制退出本次 Worker→失败→data 离线→冻结输入新 run mock 发布及重试幂等证据 i4-history-retry-20261020T160359Z-da2606。此前 c01826 控制实验出现未定位路径的503，保留失败，未追认为通过。
- 退出实验曾误判为 Docker Wait/attach 问题，相关试验均未解决，失败证据保留。专属 Runtime 栈实际定位为：大 JSON 回写阻塞并持有执行锁。最终只加入计算后起算的10秒写期限；真实停止读取 TCP 回归和离线重试通过。未证实的 Wait/Inspect 修改与测试已撤回。
- 新共享 calculation/tool schema 和受控 fixture 已加入；32请求、12MiB raw、24MiB封套、32MiB外层含边界/超限反例通过。schema 经三市场原冻结计划校验，未证实港股期间的空 basis 允许存在，verified 不允许空。配额单元验证不等于已完成3GiB满卷后Runtime全链路恢复；未持久化终态证据时继续禁止ACK，不自动删证据。
- 待用户两项决定：①腾讯原“营业额”743689百万元与正式总收入751766百万元不一致，raw直接包含“营运收入”004001999；是否本轮修正并版本化（原映射尚未改）；②自动审批审查拒绝 live 切换/向外部模型发送，要求明确批准具体 payload 和目的地。无外部模型发送，未绕过；本机审阅样例 docs/evidence/history-live-payload-review-20261020T160714Z-b474a3.json，目的地 api.deepseek.com/chat/completions、模型 deepseek-flash，仍受原3run/18发送预留上限约束。HK样例须在口径决定后补充。
- 旧 S2～S7/D1 工件、原始响应和失败实验均保留；以上新增条目不覆盖旧阶段状态。最终新口径/真实模型部分尚未完成，不宣称整轮完成。


### 最终证据索引（追加）

最终共享 schema 校正后的主机验证为 artifacts/validation/i1-history-core-20261020T161558Z-0d27e9/manifest.json；全量检查通过，源码 hash 与当前文件逐项一致。统一索引 docs/evidence/history-integration-progress-20261020T161828Z-a9336a.json，包含证据文件 SHA256、最终镜像/部署状态及两项待决定内容；状态仍为 pending_user_decisions_not_final_acceptance。自动审批拒绝记录 docs/evidence/history-live-approval-rejection-20261020T161828Z-a9336a.json，live 命令未执行，未外发模型数据。


## 2026-10-21 后续决定与实施继续

用户对较新问题选择“本轮修正映射并版本化”，优先于同批较早问题的保留旧口径选项；采用港股专用 hk-total-revenue.2，仅直接营运收入004001999，CN/US仍原映射。原HK值及报告不改，显式旧版本保留；从旧HK版本新建研究，未证实总收入的相关计算unknown。执行映射集合和财年计划另行版本化，不迁移原版财务内容/基准。受控fixture和缓存隔离回归已加入，首轮fixture遗漏摘要币种被严格校验拒绝，修正fixture后3项通过。

用户已明确批准所附CN/US JSON类别和 api.deepseek.com/chat/completions 目的地，继续原3run/18次发送预留上限。批准记录 docs/evidence/history-followup-approved-20261021T011728Z-952920.json。HK修正后的发送样例另补，在得到具体批准前不派发HK live。此前自动审批拒绝记录不改写；本阶段真实模型尚未发送。


## 2026-10-21 I1～I5 最终交付与有界验收完成

- 本轮网页、M2/逐期五TTM及同比、三市场非金融Agent报告、B1监测及K1已实施；金融/行业未确认只展示。最新说明 docs/implementation/history-integration-delivery.md。
- 港股依用户较新决定采用 hk-total-revenue.2，仅直接“营运收入”004001999；旧版本金额不改、旧报告JSON逐字段相等；原sdk-native-seventeen.1港股数据显式保留，新研究相关总收入分析unknown。CN/US映射不变；财年计划source-fiscal-plan.2。
- 用户分别批准CN/US和修正HK具体样例发送到api.deepseek.com/chat/completions，仍共用原3run/18次发送预留；批准 docs/evidence/history-live-approved-20261021T012604Z-7f684c.json。此前自动审批拒绝保留，补充明确授权后执行，未绕过。
- 真实模型三市场全部成功：CN h_b8a3e4e7773fc0ce00d96620ccef4c8d、HK h_90f73e2448e76be88ff604b5936c7db5、US h_c169e221887c19c0ed8bea2fa865f873，各2次预留，合计3run/6发送；分析质量CN complete、HK/US partial，来源均partial。完整claims/数值引用校验通过。证据 i4-history-live-20261021T012721Z-53f367。未追加第4run，未补预算。
- 最终Go build/test/vet通过，主机156 pass/64 skip；Python224项、1依赖skip，Linux数据侧34项及Agent/旧图/控制49项全通过。真实PG107项零fail/skip，包含旧监测政策/基准保全；主机skip不冒充真实DB通过。主机 i1-history-core-20261021T013035Z-cebcc6，PG i1-history-pg-20261021T012038Z-0d13d3，Linux i1-history-container-20261021T012025Z-5ffbe9。
- 新映射真实浏览器查询 i2-history-web-20261021T012219093Z-eb21b8；三市场mock i4-history-mock-20261021T012247Z-88c764；新政策强刷/B1/冷却/同值/重启 i5-history-monitors-20261021T012504Z-70fb8f；真实报告和B1桌面/移动读回 i5-history-report-web-20261021T013034238Z-1ebe23。港股真实跨版本保全 docs/evidence/history-hk-upgrade-20261021T012941Z-b7b642.json。
- 本机127.0.0.1:8080已恢复mock演示；三份live报告保留，测试订阅全暂停，活动位空闲，ACK无待送。13次内部检查的模型预算和操作均0。最终状态 history-delivery-state-20261021T013150Z-ed46de.json；数据/Agent/Runtime镜像前缀7b9dcdbb2208、2aaa05294c87、68d43e3ac4ba，三类持久卷保留，旧S7镜像不覆盖。
- 验证边界如实保留：每市场仅一个非金融live样本，不保证任意证券均可得；缺失/不可比不填数；未宣称做生产规模3GiB满卷后Runtime全链路压力恢复。容量拒写/保留/并发及12/24/32MiB边界已有有界回归。所有旧阶段/失败实验/原始响应不重写。

统一交付索引 docs/evidence/history-integration-delivered-20261021T013801Z-9ea45d.json：20份证据SHA256、最终源码hash核对、固定镜像、预算和限制。当前无待决业务项；前文待答/未完成状态均为对应时间的历史记录。


## 2026-10-21 默认主流程统一验收

| 层次 | 实际结果与依据 |
| --- | --- |
| 最终主机 | Go build/test/vet 全通过；Python 224 项/1 依赖 skip；`i1-history-core-20261021T070813Z-79be28/manifest.json` |
| 独立真实 PG | 110 项，零 fail/skip；主入口、归属、暂停基准重建、幂等、超额迁移及普通限额；`i1-history-pg-20261021T065438Z-6ba9e9/manifest.json` |
| Docker / Chromium | 默认主表单 CN/HK/US 正式 mock 报告、12×20、导出、检查点、暂停恢复、owner/CSRF、桌面及移动；`history-primary-web-20261021T070420351Z-f307e8/manifest.json` |
| 状态与保全 | 默认 API 读回三份原 live 报告与前轮 JSON 逐字段一致；原真实预算 3run/6发送，新增真实调用 0；现有 6 个订阅仍暂停，ACK/排队/活动/动态容器均无遗留；`history-primary-state-20261021T071101Z-214333.json` |

路径均相对于 `artifacts/validation/`。实际两个部署旧订阅均 0，没有把受控 PG 数据冒充实际迁移；原 S7 三任务/一报告仍在原卷，未跨库迁移。生产 Agent/数据镜像未变，本轮验证默认路由、迁移状态和全链路 mock；不算新增 live 来源/模型验收。

首次网页验收发现旧详情残留，失败保留在 `history-primary-web-20261021T070042430Z-5f1ccf`；修复后验证页面报告任务 ID。旧 S5 固定输出脚本误覆盖的证据已恢复，完整 SHA256 与原索引一致；新执行结果另存 `primary-legacy-dom-20261021T065818Z-2b968e.json`，恢复记录 `primary-evidence-recovery-20261021T065818Z-2b968e.json`。

交付索引 [history-primary-delivered-20261021T071320Z-d4dd5c.json](evidence/history-primary-delivered-20261021T071320Z-d4dd5c.json)；详见 [实施记录](implementation/history-primary-integration.md)。


## 2026-10-21 本机附加登录口令

用户明确要求新增一个本机口令，并确认沿用身份 A。已增加可配置口令哈希别名，原 A/B 长口令、随机会话和 CSRF 格式及身份隔离保持。指定口令仅以哈希保存于忽略的私有配置，不在源码、公开证据或文档记录明文/哈希值。

`go test ./internal/taskapi`、`go test ./internal/runtimeapp ./cmd/runtime`、Runtime build 和启动脚本编译检查通过。实际登录 API 验证：新增口令登录 A、原 A/B 口令仍有效、A 记录一致、已有正式报告可读、B 跨身份访问 404。无新增研究或模型调用，模型模式未改。证据 `artifacts/validation/history-access-alias-20261021T081637Z-1203cf.json`；镜像 `history-runtime-image-20261021T081512Z.json`，当前 Runtime 镜像 `sha256:1cbb069ce882ef0427e3ce88f4ea80fb3a435bb6d3e8876d38819ce5ca6138de`。旧交付索引及其源码哈希保持为各自时间的历史证据，不覆盖。


## 2026-10-21 工作台三个页面完成

按用户确认拆分为财报研究、历史数据、财报监测，默认研究，旧归档为次级菜单。hash 地址支持刷新及前进后退；三个主页面切换保留输入/选择，只轮询可见页面。历史→研究/监测、监测→报告跳转通过。Runtime 回归、JS 语法、Linux 镜像构建和真实 Chromium 9 组检查通过，六份桌面/移动截图保留。

浏览器两个跨页 POST 回执为受控导航验证，没有新建研究/监测或调用模型；其余使用实际本机 API 只读。6 个原订阅仍暂停，真实账本仍 3run/6 发送预留，口令别名配置和模型模式不变。实施 docs/implementation/workspace-three-pages.md；网页 artifacts/validation/workspace-pages-20261021T083612275Z-c7620d/manifest.json；最终状态 workspace-pages-state-20261021T083727Z-5fbe3d.json。

交付索引 docs/evidence/workspace-pages-20261021T083823Z-c5e233.json。


## 2026-10-21 Agent 架构调研与方案
用户确认优先 Agent 规划/工具/协作/可观测性，只用现有财务数据，优先既有6次模型/10分钟预算。已核对当前源码、官方框架文档、候选仓库许可证/提交和关键提示词源码。建议保留Go+LangGraph，先单Agent工程改进，再以最多两个专业子图做同预算实验。方案 docs/implementation/agent-engineering-design-20261021.md；所有新增合同/工具/假设政策尚未批准实施。本轮无代码实现、服务修改、框架安装或模型调用。原始仓库证据 artifacts/validation/agent-design-project-research-20261021T091354Z-6e0ce1.json 和 -source.json。


## 2026-10-21 Agent 设计决定确认（未启动实施）

用户确认先完成单 Agent 规划/工具/审查/追踪，再在相同预算下试验最多两个专业子 Agent，证明收益才默认启用。报告仅含事实、有证据支持的解释及待核实问题，不输出假设；此前方案中允许单列假设的备选建议未采纳。只用现有财务数据、6 次模型发送/10 分钟活动预算继续有效。确认设计顺序不自动授权实施。本轮仅追加设计/进度/验证记录和决定证据，无代码、依赖、服务或模型变更；旧证据不覆盖。详见 docs/implementation/agent-engineering-design-20261021.md 的用户决定追加条目。


## 2026-10-22 Agent 工程步骤 1 / A0 完成

用户已授权制定逐步执行计划并从第一步执行。本次完成源码基线、四类候选研究合同/四份明确合成样例、38 场景矩阵、可重跑离线脚本及现版接受/拒绝证据。计划 docs/implementation/agent-engineering-execution-plan-20261022.md；交付说明 docs/implementation/agent-engineering-a0-contracts-and-evaluation.md。

最终 artifacts/validation/agent-a0-20261022T081745Z-000b2b/manifest.json：64 项通过，0 fail/error/skip（合同/矩阵11、财务及既有合同14、历史数据36、受控图3）。38 场景中29关联检查passed、4 Go/数据库not_run、5新能力not_implemented，不能称全部新能力通过；候选 schema 不验证引用上下文/语义支持，A1 仍须实现。主机 LangGraph/OpenAI 与 Agent 锁不同，未据此宣称固定 Linux 验收。首轮无界全量检查在 Windows asyncio socketpair 阶段中止；有界组保留堆栈，允许本地回环后验证通过。所有尝试日志保留。

当前实现有两项需统一：工具描述中的部分跨期承诺超过最新期返回范围；hypotheses_max=3 反馈与实际禁止假设不一致。已有数据范围、6发送/600秒和报告无假设决定有效。生产流程、服务、依赖、数据库、报告/监测基准未改，无真实数据源请求或模型调用。下一步 A1a 为可执行节点合同和提示词，未把候选草案当成已实现功能。


## 2026-10-22 Agent 工程第 2 步 / A1a 完成

已实现四类可执行 v2 节点合同、上下文/引用配对/审查/报告组织校验、plan/findings/review 完整哈希绑定，六份版本化提示词及纯请求构造。Writer 只组织获准引用；Review 分别处理事实、解释、待核实问题。自然语言十进制数字拒绝，但引用正确不证明语义支持或排除全部隐含假设，Reviewer/人工行为验收仍待后续图接入。

交付 docs/implementation/agent-engineering-a1a-nodes-and-prompts.md；计划 docs/implementation/agent-engineering-execution-plan-20261022.md 第2步完成、第3步待执行。源码包打包原来只复制顶层 py，已支持子包及 Agent 提示词并保留 SHA256/symlink 检查；仅临时打包导入测试，未构建/部署镜像。

最终 artifacts/validation/agent-a1a-20261022T083700Z-73906c/manifest.json：100 项通过、0失败/错误/跳过（新增36、旧草案11、财务/共享合同14、历史数据36、旧受控图3）；最终 source/artifact hash 匹配，既有 Python 和 A0 草案文件 hash 未变。早期 unknown 合成用例错误、-I 用户依赖不可见和沙箱默认 temp 权限问题均记录，失败/中间日志保留；未降低校验或升级依赖。主机版本不同于固定 Agent 锁，不称固定 Linux/真实 PG 验收。

本轮未启用新图、未切换当前服务，无数据库、正式报告、监测基准或依赖变更，无真实财务来源/模型调用。下一步 A1b：现有冻结数据的任务化工具和注册表；旧 v1 反馈不一致保留到对应迁移处理，不修改冻结任务请求。


## 2026-10-22 Agent 工程第 3 步 / A1b 完成

已实现四种标准库固定工具 financial_context/compare_period_metrics/analyze_cashflow_quality/analyze_debt_liquidity、冻结数据索引、只读注册表及参数领域/期间/指标约束；新增 research-tool.2.0 请求/响应 schema 和合成样例。指标目录为十二期、每期二十基础加六个既有补充值，最多312项；不添加公式、阈值、币种转换或来源。财务上下文按指标依赖投影，不增加任意十七字段点选接口；原始数据仍保留。

Agent 侧新增 ResearchToolSession，整份 Plan 通过后才准备请求，结果按实际会话重算验证，伪造后再重哈希不能通过。Planner 可接收真实注册表；Analyst/Reviewer 只接受同一会话的完整已核对回执，Writer 不接原始工具结果。现金流差额沿用已有公式与220位 Decimal 精度，避免大金额截断；原始金额长度不变，派生值容纳至224字符。

最终 artifacts/validation/agent-a1b-20261022T090131Z-e0cd86/manifest.json：135项通过，0失败/错误/跳过（工具35、节点36、旧草案11、财务/共享合同14、历史数据36、旧受控图3）。标准库 CLI 合成样例以 Python -S 实际运行。源码/工件 hash 核对一致；旧 v1 Python、原计算模块和A0草案 hash 保持，A1a已记录文件中仅上下文边界、请求构造和验证脚本发生本步预期调整。两份较早针对性通过证据保留，本步无失败测试。

说明 docs/implementation/agent-engineering-a1b-fixed-tools.md；计划第3步完成、第4步待执行。本轮没有 Go 新入口或许可/预算/恢复接入，没有真实来源/模型请求、真实PG/Docker验收、镜像构建/部署、依赖/服务/数据库/正式报告/监测基准变更。工具 hash 不代表来源/owner真实性或自然语言支持；仍由后续Go受控链和语义审查保证相应边界。

## 2026-10-23 Agent 工程第 4 步 / A1c 完成（追加）

已实现独立 finrun-research-agent.2.0 的规划→固定工具→分析→审查→布局→候选链，四基础发送和两次全局修正余量共用既有 Go 6次/600秒账本。Reviewer revise 需重做分析和审查；stop/额度不足不产生候选。模型先入账，固定校验器从同run完成且退出的工件重建；Go核对父节点/工具/模型回执后StageReport，正式发布仍要求Worker退出清理。数值和四规则沿用原计算器；无假设政策继续有效，引用结构通过不证明全部自然语言语义正确。

新增 research-effect.2.0、protocol6及独立19字段安全检查点；固定工具禁网/只读策略和旧v1恢复保留。FINRUN_RESEARCH_V2_ENABLED默认关闭，尚未设置当前服务；监测自动准入仍显式固定旧Agent，最终默认切换在第8步。新版基础候选JSON/Markdown已实现，丰富报告/trace/UI为第5步；真实固定镜像与PG检查点端到端在第6步。

交付 docs/implementation/agent-engineering-a1c-controlled-workflow.md；汇总 docs/evidence/agent-engineering-a1c-20261023T021935Z-fcb8cc.json。Python artifacts/validation/agent-a1c-20261023T021524Z-bc34be/manifest.json：152通过、0失败/错误/跳过，含12个新图测试（暂停项遍历12边界）及5个固定效应协议测试。Go全包build/vet/test exit0；artifacts/validation/agent-a1c-go-20261023T021606Z-0c5892 日志164 pass事件、67依赖skip事件，包含子测试，不能与Python计数直接相加。独立真实PG artifacts/validation/i1-history-pg-20261023T021509Z-a5157f/manifest.json：115通过、0失败/跳过，自建容器已删除；实际验证v2许可、六次预留、已完成结果复用及未知结果不重发。不是模型或真实禁网Worker端到端验收。

早期证据保留：agent-a1c-20261022T092828Z-523bb1整组图25秒保护超时；-093024Z-f6ba43预算/恢复通过、暂停组仍超时；-093329Z-f80595较早全组147通过。后续补齐5个真实CLI/协议测试得到最终152通过。图组改45秒堆栈保护/55秒子进程上限，不改变600秒业务预算。Go沙箱本机socket权限导致早期httptest失败，允许本机回环后通过；新增测试testBootstrap拼写和工具timeout误填0已修正。真实PG -20261022T093404Z-4da518因Engine未运行失败；后台启动Docker Desktop后，-093544Z-987493暴露测试退出证明漏Worker身份，-093728Z-1088d2暴露HistoryStore夹具未初始化，修正后最终通过。读取不存在路径/Windows glob错误已改用rg实际路径；所有历史日志和证据不覆盖。

最终Python测试后仅修正models/research.py与finrun_tools/research.py两处过时说明文字，汇总单独列出hash差异；未改计算公式、旧v1 Python或A0草案。未重建/部署Agent镜像，未升级依赖，未改正式数据库、报告、监测基准或网页服务，无真实财务来源和模型调用。下一步第5步 A1d：本地trace、步骤展示和新版报告适配。

## 2026-10-23 Agent 工程第5步 / A1d 完成（追加）

已实现data.trace本地账本摘要、操作历史/修正/用量/审查代码与工件引用展示；同deployment/owner/run过滤，固定字段白名单，不返回原始模型消息/提示词/隐藏推理/凭证，不接云追踪。运行中/失败/未知结果无报告也可查看；128项截断明确提示。v2报告读取核对run/快照/版本并兼容旧版，读取副本叠加发布信息，旧工件不改。新版Markdown补齐研究范围、工具选择、审查、获准内容、原币证据、逐期M2/TTM、四规则与版本追溯；网页展示事实/解释/待核实问题，折叠证据与工具范围，全部DOM textContent，旧观察列表保留。

交付 docs/implementation/agent-engineering-a1d-local-trace-and-reports.md；汇总 docs/evidence/agent-engineering-a1d-20261023T025106Z-f5f1c2.json。Python artifacts/validation/agent-a1d-20261023T024204Z-e0b8b2/manifest.json：152通过、0失败/错误/跳过；Go最终 artifacts/validation/agent-a1d-go-20261023T024922Z-e60d22/result.json：build/vet/test exit0，166 pass与68依赖skip事件（含子测试，不与Python直接相加）。独立真实临时PG artifacts/validation/i1-history-pg-20261023T024836Z-daace1/manifest.json：118通过、0失败/跳过，自建容器已删除。离线浏览器 artifacts/validation/agent-a1d-browser-20261023T024829454Z-f3fda1/manifest.json：6场景通过，外部请求0，控制台错误0，保留4张截图并实际检查桌面/手机图。浏览器报告由本地mock图生成且标记合成，追踪行是显式合成fixture，不冒充真实API/部署验收。最终源码与日志/截图hash均核对匹配。

中间失败保留：PG -20261023T024235Z-f816c3 的夹具遗漏source_mode=online，被既有约束拒绝，修正后 -024612Z-70a790 117通过；新增报告绑定测试后的最终118通过。浏览器 -024450877Z-1d6fe3 / -024606180Z-169c3f 因重复点击已展开details而测试误关，期间一次脚本修正遗漏UTF-8导致GBK解码失败，文件未改；明确设open后 -024653008Z-e12ef1 通过，补齐报告质量显示后最终 -024829454Z-f3fda1 通过。不存在脚本读取/Windows rg路径glob错误改实际cjs文件，无业务影响。所有旧证据和中间通过记录保留。

没有构建/部署新镜像、修改运行服务开关、升级依赖、写正式业务数据库、报告或监测基准，无真实模型/财务来源调用。新图仍默认关闭；本轮完成报告与UI源码适配和离线验收，不是当前网页已部署新版。下一步第6步：固定Linux镜像、真实PG LangGraph检查点与禁网Worker/工具完整mock验收，再准备具体真实模型载荷/目的地/总预算另行确认。第8步才最终默认接入研究与监测。引用结构通过不证明全部自然语言语义正确。

## 2026-10-23 Agent 工程第6步 / A1 隔离验收与样例完成（真实模型待批准）

固定Agent离线镜像 sha256:b32f00d26ed0e02663f30275fe51e223fbdf94ac8c4707f0e3d50c5f5b8eb83c，构建 artifacts/validation/history-agent-image-20261023T032726Z.json；依赖锁hash与此前一致，未升级生产依赖。新增 scripts/check_research_acceptance.py / Go显式opt-in真实容器测试，100项固定Linux运行测试、5场景真实Go/Worker/工具/PG检查点mock验收通过；完整证据 artifacts/validation/agent-a1-acceptance-20261023T033023Z-aa8950/manifest.json。三市场正式合成v2报告各4次预留，CN暂停后新attempt/context从PG恢复同一快照；模型结果未知和取消各计1次且无报告。cp_worker拒绝app schema访问；正常任务最终done检查点兼容且资源quiescent；隔离PG/容器/网络清理完成。Worker使用桥接网络连接Go/PG，工具与Linux测试network none，不混称Worker禁网。来源在测试层显式合成注入，不冒充来源获取验收；未做新版Go控制器进程重启场景。

真实容器发现并修复 research_effects 读newline后等待EOF导致30秒工具超时：Go attach保持stdin打开，工具现在按单行协议立即返回，多JSON对象由Go sandbox预先拒绝。新增保持stdin打开仍返回的测试。主机 artifacts/validation/agent-a1-20261023T032858Z-1534d0/manifest.json：153通过、0失败/错误/跳过。生产镜像无开发jsonschema，6项开发schema检查明确host-only，固定Linux100项无跳过；实际LangGraph1.2.15/Pydantic2.14.1/OpenAI3.31.0。最终Go全包build/vet/test在 artifacts/validation/agent-a1-go-20261023T033232Z-da46f6/result.json 均exit0，普通依赖跳过与真实opt-in证据分开。

所有失败保留：首镜像 -031641Z；验收 -032130Z-f5deb1 缺开发jsonschema/测试临时目录失败；-032317Z-ec82db 的99项Linux测试通过但三市场工具链EOF超时，未知/取消通过；-032850Z-b646d5临时资源初始化命令失败、根因未分类，尚未执行检查，后续增加脱敏诊断并最终通过。早期Go测试RequestPause/Cancel返回数量用错已修正；不存在路径/单行JSON过量输出等读取问题不影响业务。主机8080只读登录尝试被拒绝，因为当前服务未运行；没有为此启动服务。

新增 scripts/prepare_research_live_review.py 从既有 i4-history-mock-20261021T012247Z-88c764 报告证据和只读冻结卷生成27份具体新版样例。SHA256验证冻结输入，HK只取hk-total-revenue.2；贵州茅台/腾讯/Apple的4角色正常/校验修正/审查重做样例写入 artifacts/validation/agent-a1-live-review-20261023T032817Z-287517，审阅清单 docs/evidence/agent-a1-live-payload-review-20261023T032817Z-287517.json。后续示例由本地MockModel生成并明确标记，实际后续载荷由经过验证的模型输出决定。没有新财务来源请求或真实模型调用。

拟申请同一DeepSeek目的地/模型deepseek-flash的新本轮预算：三市场各1run，共最多3run/18次发送预留，每run仍6次/600秒，失败不退款。旧history-live-20261020授权/账本不可复用；真实调用需用户明确批准，并先建立独立新scope持久账本/批准证据绑定，当前live runner未启用。交付 docs/implementation/agent-engineering-a1-fixed-image-acceptance.md；汇总 docs/evidence/agent-engineering-a1-acceptance-20261023T033418Z-20d976.json，镜像/源码/日志/样例hash已核对。正式服务、数据库、旧报告、订阅基准未改，新图默认关闭。第6步工程验收与准备完成，真实模型语义验收待批准；第7/8步尚未执行。

## 2026-10-23 A1 真实验收结束：整体未通过（追加）

用户批准3run/18预留已执行，独立scope agent-a1-live-20261023，批准 docs/evidence/agent-a1-live-approved-20261023.json。Go持久账本最终3run、11次发送预留；3个run名额全部用完，余7次发送上限不授权第4个run。保留PG账本卷和私有配置，PG停止/网络与临时容器清理完成，旧history scope未复用。没有再取来源或修改正式服务、报告/监测基准。

执行证据 artifacts/validation/agent-a1-live-20261023T042649Z-3455ef/manifest.json 保持result=fail/Go exit1原文。CN贵州茅台程序succeeded、4次预留、48.35秒，隔离验收库发布v2报告；HK腾讯失败、4次/51.12秒；US Apple失败、3次/32.69秒。供应商返回token合计260860（prompt241712/completion19148），不是金额。CN程序通过不等于语义通过：i_cash_relation把现金流利润覆盖/差额的累计YTD公式解释成TTM，Reviewer返回pass未发现。语义证据 docs/evidence/agent-a1-live-semantic-review-20261023.json，原报告及其hash保留，不作为获语义认可的产品报告。

HK首轮Planner工具指标越出绑定问题集合、修正后通过；Analyst通过后Reviewer提出5项修正，但先前Planner修正已占1额度，无法在6次上限内再完成Analyst/Reviewer/Writer，按政策停止不发布。US先period mismatch、后两次unplanned metric，三次Planner均拒绝，停止不发布。离线诊断另存原目录 offline-node-diagnostics.json，不改原manifest。汇总 docs/evidence/agent-a1-live-outcomes-20261023.json。人工式离线复核仅确认上述语义缺陷，不声称逐句完整审计；Reviewer提出的问题也不能自动当作正确。

发现校验器和图将具体错误统一成RESEARCH_NODE_REJECTED导致修正缺少原因；已修为有限白名单程序错误码传入原修正请求，其余异常继续通用拒绝，不返回原始Pydantic/模型文本，不放宽引用/期间/预算。主机 artifacts/validation/agent-a1-20261023T043439Z-96998f：154通过；新固定镜像 sha256:3f2854aa252284397e8556f0e7abfffa703c5a4ef5a3ab3cf6eac52d76c9dc20 的mock验收 artifacts/validation/agent-a1-acceptance-20261023T043950Z-2faaf8：101项Linux与5容器场景通过。没有额外真实发送，不能用此mock结果声称语义已修复或新镜像真实验收通过。最终Go全包build/vet/test日志 artifacts/validation/agent-a1-live-go-20261023T043833Z-d4f6f4 三项exit0；独立PG新批准绑定119通过、2个需单独启用的测试skip明确列出。

回归中 artifacts/validation/agent-a1-acceptance-20261023T043823Z-2a626c 复现PG临时初始化服务器socket就绪后shutdown竞态，脱敏日志确认原因；PG就绪检查改TCP127.0.0.1，最终通过。早期PG脚本把两个opt-in skip视失败，Go测试本身无fail，已改为明确列出独立opt-in skip。初次离线诊断误把stdout对象当base64，修正读取真实JSON后得到证据；失败输出不覆盖。所有运行历史保留。

交付 docs/implementation/agent-engineering-a1-live-results.md；总汇总 docs/evidence/agent-engineering-a1-live-delivery-20261023T044230Z-450170.json，源码/工件hash核对。第6步真实运行已执行但整体质量未通过，仍需解释与公式/期间依赖绑定、Planner约束修正定位和Reviewer语义覆盖整改，再准备新版本和新的独立真实验收额度；本轮不新增run。第7步双专业Agent收益实验和第8步默认切换尚未执行，新图仍默认关闭。


## 2026-10-23 A1 2.1 整改完成（离线/隔离验收，真实模型待批准）

用户批准的R1–R5已完成源码、离线与隔离验证，详见 docs/implementation/agent-remediation-results-20261023.md / agent-remediation-plan-20261023.md / docs/adr/0010-evidence-bound-research-interpretations.md。独立protocol7、finrun-research-agent.2.1：公式/期间解释绑定、程序说明、问题到工具参数编译、逐条五项审查、三次常规发送及程序排版。六次/600秒、失败计数和Go权限/退出/发布边界保持。HK类计划修正后再分析/复审的合成序列六次完成。旧2.0核心与计算等21份源码hash与上一轮最终证据一致。

最终主机 artifacts/validation/agent-a21-20261023T052203Z-5f84ff/manifest.json：173通过、零fail/error/skip；固定镜像 sha256:b1296d1003319b713dbbf1b55e33cdefa79f8c8260ca5c93c628332c0221b020，构建history-agent-image-20261023T052201Z.json，固定验收agent-a1-acceptance-20261023T052313Z-eb9b51：120项Linux、五个真实Go/Worker/工具/PG mock场景通过，容器/网络清理完成。依赖锁不变。Worker桥接Go/PG，固定工具禁网，不混称全部Worker禁网。

独立PG i1-history-pg-20261023T051624Z-f7d30e：124 pass、零fail、3个明确opt-in skip（旧容器、新容器、旧live）；含新版六次预留、未知不重发及未批准新版live零操作/零旧scope预留。临时PG删除。Go全包build/vet/test均exit0，agent-a21-go-20261023T051915Z-9cf65e/result.json。浏览器agent-a1d-browser-20261023T051908514Z-bf7102：6场景、4截图、网络/页面错误零，已检查桌面/手机截图；夹具明确合成，非部署。

首轮172主机/119Linux/五容器成功记录保留；发现Literal整数会隐式接受布尔后改严格int预算并增加回归，最终重建/复验。沙箱asyncio初始化停住的直接检查已中止，有界允许本机socket检查通过；cache大范围搜索中止后改明确路径。开发jsonschema为host-only，独立effect2.1 schema检查通过。没有新来源/真实模型请求，不改正式服务、数据库、旧报告或监测基准；新准入默认关闭。原2.0真实验收继续为未通过，不把mock称真实语义修复。

新具体样例21份 docs/evidence/agent-a21-live-payload-review-20261023T052328Z-d87f3c.json，已有沪深/港股/美股冻结输入hash复核，含新公式依赖与解释/逐项审查示例。拟新scope agent-a21-live-20261023，DeepSeek原目的地deepseek-flash，最多3run/18预留，每run6次/600秒，失败计数；当前未获新批准，旧两个scope不可复用。字节测量 agent-a21-request-sizes-20261023T052657Z-34aee0.json：同四指标范围Planner请求从约71–73KB降到35–37KB；Reviewer因新增检查略增，三次正常示例合计约74–75KB，旧四次约117–118KB。不是token/费用测量。第7步双Agent和第8步默认切换未执行。


交付索引：docs/evidence/agent-a21-remediation-delivery-20261023T053039Z-4adeac.json。最终镜像源码、规范LF依赖锁、日志/工件、21份发送样例及旧核心21文件hash均核对通过。已向用户提交新一轮最多3run/18预留的真实验收申请，审阅绑定 docs/evidence/agent-a21-live-payload-review-20261023T052328Z-d87f3c.json；当前仍待批准，没有真实发送。


## 2026-10-23 2.1 真实验收完成：未通过

用户新批准3run/18预留已按固定镜像执行，独立scope agent-a21-live-20261023；三个run均失败、无报告、未进入Reviewer。CN h_ea0cdeca8f6a1849ca3c239c39dc7351：2预留/23.967956活动秒，第二计划通过45指标，但Analyst请求131073字节超过131072上限1字节；HK h_28b0a7c31d5db27f481987037210ef9d：2/18.834120秒，两次工具意图问题指标并集超12；US h_9f1994ce1f12e2dadd9b02d9ed381818：5/70.532835秒，第二计划通过38指标，三次Analyst finish_reason=length且completion均4096，不完整JSON被拒。底层shape错误被反馈白名单变为通用NODE_REJECTED，不能帮助模型识别截断。原四指标mock/审阅样例不足以覆盖这类真实广范围计划，不能据其证明大计划输入/输出容量闭合。

账本最终3run/9发送预留，剩9次上限不授权第四run，无退款/重置/替换失败任务。供应商返回prompt173563/completion21096/total194659 tokens，不是金额。原artifacts/validation/agent-a21-live-20261023T053616Z-f171dd/manifest.json保留fail/Go exit1，所有原工件hash核对。只读离线诊断 offline-diagnostics-20261023T054214Z.json：CN依赖上下文去重实验120329字节，完整还原相等；仅实验，未改2.1程序或实际载荷。

执行前新批准绑定Go全包build/vet/test通过 agent-a21-live-go-20261023T053539Z-35fb84/result.json；独立PG i1-history-pg-20261023T053449Z-073d91：125pass/0fail/4明确opt-in skip，新scope幂等持久与旧批准冲突实际验证。临时Worker/工具/setup和网络清理完成，PG停止并保留账本卷与忽略私有配置；只读Docker复核零剩余Worker/工具。没有新增财务来源请求或正式服务/数据库/报告/监测基准变更。原2.0失败证据与账本未动。

交付 docs/implementation/agent-remediation-live-results-20261023.md；结果 docs/evidence/agent-a21-live-outcomes-20261023T054823Z-80c182.json；总索引 docs/evidence/agent-a21-live-delivery-20261023T054823Z-80c182.json。实际Python固定源码、批准及21样例、原执行工件hash均核对。后续建议先补大计划下游体积准入、精确意图并集反馈、依赖去重和输出短引用合同、截断分类；未自动增加4096输出上限、未改受验版本/正式入口。没有可评估的最终解释或报告，本轮不能宣称真实语义质量通过；第7/8步仍未执行。


## 2026-10-23 2.2 容量整改完成（真实验收待新批准）

用户授权提高token上限后，独立2.2已打通SDK/模型JSON/Go控制面/固定效应容量：输出393216tokens、请求512KiB/响应2MiB；Go认证后请求8MiB/模型工件16MiB、控制回复32MiB、效应16/32MiB。旧版本默认限制保留，新准入默认关闭，正式服务未切换。每run六次预留/600秒、不重发未知结果、原币/严格unknown/禁止假设不变。程序保留工具完整指标并集，每12项确定性分批、最多32批，检查点/Go/追踪同步扩展；依赖上下文完整去重可还原；计划准入与逐节点请求容量检查；length终止同容量重试。

最终主机195pass/零fail-error-skip：artifacts/validation/agent-a22-20261023T064519Z-0d9e45/manifest.json。最终镜像sha256:4c6c28a4a7467f859c8cfd0824c0d28682923293e4c31adeba8dc597b0b34ebd，history-agent-image-20261023T064544Z.json；固定Linux141pass及真实Go/Worker/工具/PG mock五场景通过：agent-a1-acceptance-20261023T064634Z-91526d/manifest.json，临时容器/网络已清理。最终独立PG i1-history-pg-20261023T064851Z-969490/manifest.json：130pass、零fail、5明确opt-in skip（含已由独立容器验收覆盖的2.2场景及未重跑旧live）；临时PG删除。Go全包build/vet/test和四项旧SDK回归通过：agent-a22-go-sdk-20261023T064710Z/result.json。

三市场真实冻结输入/六份原Planner指标范围结构回归、96项及最长合同文本均覆盖，完整请求最大408543字节，低于524288；测量docs/evidence/agent-a22-capacity-sizes-20261023T064816Z-71d201.json。原CN首计划/HK第二计划另有数字正文问题，原文仍拒绝；结构测试明确仅归一合法正文，不冒称原始模型全部通过。首轮旧Anaconda/Pydantic schema enum差异失败、初次Docker未就绪记录均保留；最终项目主机及锁定Linux分别验收通过，依赖锁未变。

交付docs/implementation/agent-capacity-results-20261023.md、ADR0011。21份最终具体发送样例docs/evidence/agent-a22-live-payload-review-20261023T064648Z-43a240.json，三市场每例48指标/4批工具，非真实模型输出。此前2.1三个run均用完，本轮零真实模型/新来源请求；新scope及最多3run/18预留需新批准后绑定并验证。新版真实质量/默认切换/双Agent仍未验收。未重置旧账本或改写旧失败结论；正式网页、报告和监测基准未改。网页仅扩展2.2合同兼容，未新增浏览器视觉验收。


2.2最终交付索引：docs/evidence/agent-a22-capacity-delivery-20261023T065111Z-56f331.json。最终镜像/主机/容器/PG/Go源码、规范LF依赖锁、21份具体载荷hash及旧2.1失败manifest均核对通过。旧Python变化仅model.py/history.py/research_validation.py三个显式可选容量参数，默认行为由旧SDK/图/合同回归覆盖；旧research_v21/提示词/财务工具hash不变。新真实模型验收待独立新批准，未调用。


## 2026-10-23 2.2 真实验收批准与准备

用户明确批准新一轮3run/18次发送预留。绑定docs/evidence/agent-a22-live-approved-20261023.json与最终21样例审阅-20261023T064648Z-43a240，固定镜像4c6c28a4…、DeepSeek指定目的地/模型、输出上限393216。新增独立agent-a22-live-20261023账本scope、稳定请求键和保留卷；旧scope不复用。先验证新批准绑定与预算保护，再真实执行；不请求新财务来源、不切换正式服务。


2.2新批准派发保护验证通过：Go全包build/vet/test artifacts/validation/agent-a22-live-go-20261023T065436Z-1380b4/result.json；独立PG artifacts/validation/i1-history-pg-20261023T065359Z-2d9254/manifest.json，含新增scope持久/幂等、拒绝旧批准及未绑定配置零派发；临时PG已删除。原沙箱回环权限失败的直接检查由允许本地socket的有界检查替代通过。现在按已批准scope执行，稳定请求键、不退款、不重置。


## 2026-10-23 2.2 真实验收完成：未通过

已按用户新批准执行独立scope agent-a22-live-20261023，固定镜像4c6c28a4…与21样例hash匹配。最终三个run、12次发送预留，无报告，未进入Reviewer；失败不退款，剩六次发送上限不授权第四run。CN h_00cf33a5e291983022951c78e320b42b：92指标/8工具批、4预留/139.109245活动秒；HK h_69df7077ef8cdb5c009e5b6170878355：84/8、4/154.278554；US h_84e7e799435ea1844615070bde3e7db5：39/6、4/94.130680。三Planner首次通过，22批工具完成，12模型响应均stop；Analyst6763–13113 completion tokens完整，三个请求分别223305/187289/92938字节，无旧容量/并集/4096截断失败。

失败均为Analyst合同：CN数字正文、解释11/9条超8；HK禁止词正文、数字正文、解释9条超8；US数字正文、unknown非局限解释、数字正文。每run1Planner+3Analyst，先触发节点最多三次限制而非六发送总额耗尽，终态RESEARCH_CORRECTION_EXHAUSTED。逐项只读离线审计还发现绑定并集不一致、多指标可比组混用、unknown混入比较，首错会掩盖其它错误；US底层RESEARCH_INTERPRETATION_UNKNOWN_DATA被白名单折成NODE_REJECTED。不能仅消除数字/条数错误就声称语义修复。下一轮优先日期/标签/绑定的程序编译与逐项具体反馈，不自动放宽合同。

供应商prompt567374/completion96535/total663909 tokens，不是金额；累计387.518479活动秒。原运行artifacts/validation/agent-a22-live-20261023T065504Z-ab2b68/manifest.json保留fail/Go exit1；诊断offline-diagnostics-20261023T070524Z.json，前两版诊断保留。所有原工件与受验Python/Go hash核对。执行前Go全包build/vet/test通过agent-a22-live-go-20261023T065436Z-1380b4/result.json；隔离PG i1-history-pg-20261023T065359Z-2d9254：131pass、零fail、6明确opt-in skip。本轮live由独立批准执行覆盖，临时PG删除。

setup/Worker/工具及网络清理完成；独立账本PG停止，保留卷和忽略私有配置；只读Docker复核PG=false、零本部署Worker/工具。没有新财务来源请求、正式网页/数据库/报告/监测基准变更或旧scope重置。未进行第四run、自动重跑或新2.3合同修改。默认切换、双Agent及真实完整质量仍待验收。

交付docs/implementation/agent-capacity-live-results-20261023.md；结果docs/evidence/agent-a22-live-outcomes-20261023T070703Z-b4b3f6.json；最终索引docs/evidence/agent-a22-live-delivery-20261023T070703Z-b4b3f6.json。旧2.0/2.1失败与2.2离线成功证据继续保留，不能混称本次真实成功。


## 2026-10-23 2.3 结构化整改 D0–D5 完成（真实模型待新批准）

已按用户批准完成独立 research_v23、protocol 9、封闭选择与确定性编译、精确证据/覆盖账本、逐项 Reviewer、多错误安全反馈及 Go/网页适配。八个展示主题与内部原子结论分离；13 场景实测固化96事实/192结论/200目标，最大完整请求355608字节，原512KiB/2MiB、393216tokens、六发送/600秒及财务政策不增不改。保留原始选择和编译工件，完整逐期M2/TTM附表不缩减；原九份真实失败继续拒绝，旧66项镜像Python/提示词源码未改。

最终主机220 tests零fail/error/skip：artifacts/validation/agent-a23-20261023T075701Z-cfa1c0/manifest.json。最终镜像sha256:313d58c1d5c2d389211e8bd159664f158203b5258ed8adb722b577940c24834b，构建history-agent-image-20261023T075732Z.json；固定Linux165 tests及真实Go/Worker/工具/PG mock五场景通过：agent-a1-acceptance-20261023T075805Z-6b14f2/manifest.json，临时容器/网络清理通过。独立PG i1-history-pg-20261023T074839Z-b504d3：137pass/零fail/7明确opt-in skip，Go/SQL与最终源码相同，临时PG删除。Go全包build/vet/test通过agent-a23-go-20261023T080019Z-67e78a/result.json。压力docs/evidence/agent-a23-capacity-20261023T075753Z-8b3abd.json；离线浏览器六场景、零异常/请求及桌面/手机截图：agent-a23-browser-20261023T0800/manifest.json。

首轮旧2.2图整组看门狗超时、Go已有Windows并发工件文件占用失败及浏览器函数包装语法错误均保留原证据；最终分组回归、并发用例连续20次及Go全包、正确浏览器函数均通过。未宣称旧文件占用问题根治，未扩大生产时限。比较编译复用同一Engine，原计划各候选范围与既有可比函数逐项一致。

实施结果docs/implementation/agent-structured-remediation-results-20261023.md、ADR0012。最终21份发送样例docs/evidence/agent-a23-live-payload-review-20261023T075815Z-600d74.json，包含既有三市场冻结数据和五类目标的合成选择/审查。本轮零真实模型/新财务来源请求，正式入口/报告/监测基准未切换；2.3默认关闭且live派发明确拒绝。D6需新的3run/18预留批准与独立scope，旧额度不可复用；D7及双Agent继续后置。受控通过不是模型语义质量证明。



## 2026-10-23 2.3 真实验收完成：未通过

按用户新批准执行独立scope agent-a23-live-20261023、固定镜像313d58c1…及21份审阅样例。最终3run/6次发送预留，无报告、零分析工具、未进入Analyst/Reviewer。CN h_2102046350c4b004aee6019836f64525：2次/11.467719活动秒；HK h_13ef8d88a400f4968d61e0c9f41c30d9：2次/12.227645秒；US h_d20aa6b3ffd0cf76db7c81b91bd32654：2次/12.207915秒。全部RESEARCH_NODE_ATTEMPT_LIMIT，六次Planner节点拒绝RESEARCH_METRIC_UNKNOWN。失败计数；剩12次上限不授权第四run，未退款/重置/替换。

六响应均stop、JSON形状和绑定正确；143个指标引用位置全部使用无期间指标名，目录要求完整YYYY-MM-DD:metric_id。通用Reference形状允许bare name，Planner无完整引用正反例；2.3适配器统一改写旧错误为/tool_choices并丢弃合法选项，导致错误路径及修正引导失真。这是本轮接口/提示/反馈缺口，不是token不足或供应商网络失败。未通过自动补期/扩范围制造成功。离线诊断offline-diagnostics-20261023T081519Z.json复现全部原始拒绝；本轮Analyst/Reviewer真实质量仍未验证。

供应商prompt68536/completion3976/total72512tokens，不是金额；累计35.903279活动秒。原artifacts/validation/agent-a23-live-20261023T081242Z-f22e8f/manifest.json保留fail/Go exit1。执行前Go全包通过agent-a23-go-20261023T081146Z-46ada1；独立PG i1-history-pg-20261023T081146Z-2d6e31为138pass/8明确opt-in skip并清理。实际Python/提示词/镜像、执行Go、全部原工件及21样例hash再次核对。

setup/Worker/工具与网络清理，独立账本PG停止并保留卷和忽略私有配置；只读复核零剩余部署容器。零新财务来源请求，正式入口/报告/监测基准未切换，未操作旧scope。后续先修完整引用约束/示例、逐位置目录预检及可信合法选项反馈，并用本轮六份原回复做回归；本轮未自动修改受验版本或发起新调用。D7与双Agent后置。

交付docs/implementation/agent-structured-live-results-20261023.md；结果docs/evidence/agent-a23-live-outcomes-20261023T081805Z-b61c0c.json；总索引docs/evidence/agent-a23-live-delivery-20261023T081805Z-b61c0c.json。保留旧2.0/2.1/2.2失败与2.3离线通过，不能混称本轮真实成功。


## 2026-10-23 Planner 详细根因与修正方案（仅分析）

用户请求详细分析和具体方案。已对三市场六份首轮/返修请求进行重建，哈希与原trace逐项一致；保留六份原回复与143个无期间引用。独立审计另外发现4/6计划的7个工具主题冲突，以及2/6计划的2个专业工具指标范围冲突（归母利润同比交现金流工具）；首错遮蔽，不自动补期或替换归母/合并语义。返修只有错误码/反馈，缺乏上一稿安全结构视图。原mock直接复制目录键，未覆盖这种交互缺口。

推荐保留完整引用，增加专用格式/当前快照enum、显式工具主题和指标能力、原生逐字段多错误预检、可信合法选项与截断计数、安全上稿返修视图及反馈驱动测试；维持六发送/600秒和现有金融政策。三市场312项enum内存实验请求49850/49067/48433字节，小于512KiB；仅初始Planner的canonical JSON测量，不冒称完整新实现容量或实际token。

方案docs/implementation/agent-planner-remediation-analysis-20261023.md；最终审计docs/evidence/agent-a23-planner-design-audit-20261023T082747Z-e783d5.json，前版082248Z保留。新增只读分析脚本运行通过，未修改应用源码/schema/提示词、未重跑完整测试套件、未联网或调用模型、未改变旧失败/额度/正式入口。工具脚本一次补丁上下文匹配失败，原子未应用，拆小补丁后脚本执行通过；不是产品测试失败。


## 2026-10-23 Planner修正版2.4 P0–P4完成（真实调用待新批准）

用户批准按详细方案实施，已完成独立research_v24/提示词/schema、protocol10、新准入默认关闭且live派发拒绝。专用FinancialMetricRef＋当前312引用enum；原生计划预检精确收集143引用格式、7主题、2工具范围、6既有停止条件错误；工具候选指向tool字段并标related_path，不伪装成指标候选。完整诊断、按类型计数、32项/16KiB反馈、安全上稿/来源模型工件、快照专门化schema hash和未解决链接均已接通。原币/unknown/公式/禁止假设、六发送600秒和节点次数不改。

最终主机artifacts/validation/agent-a24-20261023T090553Z-57fcff/manifest.json为256pass/零fail-error-skip；固定Linux200pass，真实Go/Worker/工具/PG mock五场景及清理通过：agent-a1-acceptance-20261023T090856Z-b97078/manifest.json。最终镜像sha256:ceb63eef5c80b5a97718c3f9f40cdc69002cd7908a43c4ee5bc2778bb119ce02，history-agent-image-20261023T090603Z.json。Go全包build/vet/test通过agent-a24-go-20261023T085624Z-d5d965；独立PG i1-history-pg-20261023T085624Z-63236c为144pass/零fail/9明确opt-in skip，临时PG删除。

反馈驱动完整图正确反馈四发送完成，丢失反馈两发送失败；修正上稿暂停恢复/原快照保留。初期schema缺文件、Go注册/版本读漏接、测试独立导入路径问题及停止的冗余中间主机验证记录均保留；最终重新冻结并验收，未扩大生产限额/测试看门狗。

容量13场景docs/evidence/agent-a24-capacity-20261023T090610Z-d02f89.json：Planner50214B、返修70731B，最大完整请求356354B，192结论/200目标边界及完整报告输出818499B均通过。六个离线浏览器场景和截图agent-a24-browser-20261023T0900通过，最终编译fixture与受浏览器检查fixture字节相同。上稿/诊断schema还独立核验六原回复的18个完整/页/上稿对象。受控结果不是供应商输出或质量/费用证明。

交付docs/implementation/agent-planner-remediation-results-20261023.md及ADR0013；最终21份样例docs/evidence/agent-a24-live-payload-review-20261023T090856Z-307f2c.json。交付审计匹配419文件，旧2.3镜像86项Python/提示词全部不变，旧六原回复/原请求hash一致，旧fail和账本不改。本轮零真实模型/新来源请求，正式默认入口、报告和监测基准未切换。此前三个run已用完，旧余12发送不可用于第四run；新真实3run/18预留需另行批准及独立scope绑定，默认切换/双Agent后置。


## 2026-10-24 2.4真实验收完成：未通过，默认切换未执行

用户本轮已明确授权默认切换及真实流程验证；独立批准agent-a24-live-20261024绑定最终ceb63eef…镜像及此前21样例。实际3run/12预留，CN h_8a5ab925fba91243681a0687ecea0aa3、HK h_d2f4bac7ea1fe4b1f4df83cff481d04c、US h_a1ba6c603738c18637584db24b8e77a7，各1Planner+3Analyst；3Planner均首次通过，12批工具完成，三Analyst第三次后RESEARCH_NODE_ATTEMPT_LIMIT，0Reviewer/0最终报告。CN/HK/US分别24/20/40个不同指标引用、4/3/5工具批、67.972738/43.943074/66.700361活动秒。失败计数，不退款；余6发送上限不授权第四run，旧scope未复用。

十二请求按最终源码重建均与trace哈希相同；九Analyst原回复重放，拒绝码及完整诊断完全复现。三计划24问题所需事实均有合法覆盖选择，不是计划无解。九回复共有154处目标/断言不匹配：value_state用value_positive，cross_period_order混单期value_available，accounting_definition用value_available/value_negative，data_availability用跨期关系等。部分为范围自身合法但不回答目标的事实，不能笼统称财务值算错。逐问题目录未直接给合法范围/断言组合；覆盖错误缺具体目标合法候选；六Analyst返修无上稿，仅node/error_code/feedback。建议先补逐问题合法选项、精确覆盖反馈与Analyst安全上稿，状态可推导部分程序计算，保持严格覆盖与unknown，原受验合同本轮未改。

十二回复均stop，无截断；完整请求最大65405B。供应商prompt190048/completion30488/total220536tokens，不是费用；合计178.616173活动秒。真实运行artifacts/validation/agent-a24-live-20261024T070711Z-0dfd29/manifest.json保持fail/Go exit1；最终只读诊断offline-audit-20261024T071506Z-6e6d73.json，前两版诊断保留。Go全包build/vet/test agent-a24-go-20261024T065833Z-b7925d通过；独立PG首轮120秒超时零测试i1-history-pg-20261024T065833Z-f5b65f保留，重跑i1-history-pg-20261024T070449Z-c13f4b为145pass/10明确opt-in skip，临时PG删除。固定106源码和21样例哈希不变。

原服务三容器开始为停止，已恢复同容器/原镜像/原卷；网页健康、lzj可登录，三份旧真实报告与原证据完全相同，原库零排队/未完成检查/启用订阅。release-gate docs/evidence/agent-a24-release-gate-20261024T071328Z-2757f9为未达到切换门槛，保留检查通过；当前仍原默认及mock，不能称新完整Agent默认已启用。默认切换已获授权，无需重复询问；暂不切换原因是完整质量失败。独立账本PG已停止保留卷/忽略私有配置，setup/Worker/工具/网络清理，零新财务来源请求，未修改订阅基准/正式报告/旧预算。双Agent继续后置。

详细结果及具体修正建议：docs/implementation/agent-planner-live-results-20261024.md。本轮没有自行扩大额度、第四run、修改冻结Python或把失败报告发布。


## 2026-10-24 Analyst修正版2.5 P0–P4完成（真实模型待新额度批准）

按用户批准完成独立research_v25、program-owned逐题合法option_id与动态enum、严格逐题覆盖证明、程序导出重复关联及状态、精确反馈/覆盖账本、Analyst安全上稿/源工件和protocol11。最多8主题/96事实/192结论/200审查、原数据/公式/币种/unknown/禁止假设、Go6发送/600秒及节点次数不变。旧2.4的106项Python/提示词源码、原9失败及3run/12预留保留，不复用余6发送创建第四run。2.5默认关闭且live缺新绑定明确拒绝；已取得的默认切换授权继续有效，仍以完整质量通过为门槛。

主机agent-a25-20261024T075156Z-4864b2为282pass/零fail-error-skip（旧256+新26）；最后补充登记analysis_compilation/draft_view_capacity两个schema阻断枚举及合同断言后，受影响54项tools/effects/Analyst回归通过：agent-a25-contract-followup-20261024T080158Z-5bb131。54为重复项，不与282累加；最终审计明确仅这两个文件差异，运行Python/镜像代码不变。首轮缺schema $id失败agent-a25-20261024T074251Z-f355ce保留。

最终镜像sha256:b1563d5c059194a31a24c47eebcbc4abf08863f1cb137e609bbf1f8892245e84，history-agent-image-20261024T075019Z。锁定Linux224pass/零fail-error-skip，真实Go/Worker/工具/PG受控五场景及清理通过：agent-a1-acceptance-20261024T075137Z-cdbffb；主机开发jsonschema检查明确在Linux排除、在主机执行。Go全包build/vet/test agent-a25-go-20261024T074251Z-b49d68通过；独立PG i1-history-pg-20261024T074455Z-2ff2a4为151pass/零fail、11明确opt-in skip，临时PG删除。

原9回复在2.4继续拒绝；154处错误目标组合均不在2.5合法选项目录内。正确反馈+安全上稿四发送完成报告，故障反馈四发送失败；返修暂停恢复、错绑定/未知选项/额外指令/状态及正文篡改、遗漏与真实数据限制区别均覆盖。全局超限不截掉原回复，完整诊断/原工件保留；合法192项与64待核实问题安全上稿用question_index完整表示在24KiB内。首轮局部变量遮蔽、schema枚举/测试前缀和长ID上稿边界问题均记录，早期镜像074707Z保留为中间产物，未加大限额或隐瞒失败。

容量17场景docs/evidence/agent-a25-capacity-20261024T075224Z-a47ffa：Planner50243B/返修71339B、Analyst163918B/返修188840B、Reviewer358007B、审查后分析返修208306B、完整候选828439B；上稿22157B、反馈16161B，均低于既有上限。六个离线浏览器场景agent-a25-browser-20261024T075238Z通过，桌面/手机截图目检、零请求/异常，受验fixture与最终a0927503字节同一。以上均为受控结果，不是供应商质量/费用证明。

最终21发送样例docs/evidence/agent-a25-live-payload-review-20261024T075225Z-91c35b，绑定最终镜像及既有三市场冻结财务数据，新增逐题选项/精确覆盖/Analyst上稿。交付结果docs/implementation/agent-analyst-remediation-results-20261024.md、ADR0014。最终审计脚本audit_research25_delivery.py核对461文件（含旧原失败、最终源码与样例）；初次审计080456Z-3d31ed保留，最终更新状态文档后追加新索引。无真实模型/新财务来源调用，未切默认/覆盖正式报告/更新订阅基准。新真实3run/18预留必须另批并用新scope，双Agent后置。


## 2026-10-24 2.5真实验收完成：一市场报告通过，完整切换门槛未通过

用户批准新scope agent-a25-live-20261024最多3run/18次发送预留，固定b1563d5c…镜像及21份已审阅载荷。实际3run/16预留（CN6/HK6/US4），失败计数，余2发送不授权第四run，无新来源请求。Go全包build/vet/test agent-a25-go-20261024T080850Z-567de8通过；新批准独立PG i1-history-pg-20261024T080850Z-8c6ed3为152pass/12明确opt-in skip并清理。

3Planner首稿通过，13批工具；七Analyst回复中五份接受、两份首稿拒绝后通过返修，六Reviewer中四份合同接受（其中三份revise、一份pass）、两份合同拒绝。16请求逐一重建匹配trace，七Analyst/六Reviewer原回复接受状态及完整诊断精确重放；24题均存在合法覆盖选择。全部finish_reason=stop，无截断，最大请求218732B；prompt505165/completion34504/total539669tokens，196.404254活动秒，不代表费用金额。

CN两份Analyst编译稿完全同hash 8f825a18…；Reviewer首次要求债务可用性返修，后两次把sign_summary问题cashflow_gap_sign的comparability标fail而合同要求not_applicable，/decisions/41/comparability两次RESEARCH_REVIEW_CONTRADICTION，最终RESEARCH_NODE_ATTEMPT_LIMIT。HK首稿一处覆盖遗漏和一处missing_evidence错误，经精确反馈后通过；Reviewer要求现金流跨期修正，Analyst两份接受稿完全同hash 6fbae0d2…；第二次Reviewer又要求三题修正，最终RESEARCH_CORRECTION_EXHAUSTED。US首稿两处missing_evidence错误经反馈恢复，Reviewer pass并发布隔离报告：12期/240指标单元/3主题/58原子结论/51事实（7unknown），6answered/2partially_answered；JSON与Markdown精确重建通过。

原真实manifest保持fail/Go exit1：artifacts/validation/agent-a25-live-20261024T081128Z-7b6345/manifest.json；最终只读offline-audit-20261024T081756Z-a77230.json，先版081700Z-e602ae保留。详细原因与建议docs/implementation/agent-analyst-live-results-20261024.md：逐目标审查适用合同与精确枚举、安全Reviewer上稿、可验证异议定位、语义同稿返修阻断、逐范围合法待核实理由及完整图回归。未自行修改冻结2.5合同/提示词或宽松化审查，未启动新版本真实调用。

原服务保留检查docs/evidence/agent-a25-release-gate-20261024T082035Z-852cea：同三容器/镜像/卷和mock配置，健康及身份A登录通过，三旧报告与2026-10-21原始report对象全量相等，零启用订阅/未完成检查/排队任务。验收PG已停止，独立持久账本卷/私有配置保留，子容器与网络清理。默认未切换，既有切换授权仍有效，阻断为完整质量未通过；双Agent继续后置。


## 2026-10-24 Reviewer修正版2.6最终代码与主机/PG/容量验证

按用户批准，独立research_v26/protocol12已实现逐目标适用合同、可定位异议与可执行补选、Reviewer安全上稿/来源绑定、精确反馈/目录合法待核实理由、复审前语义无变化/未执行动作终止；默认开关关闭且live无新批准零派发。用户已确认无变化直接停止、不自动通过或新仲裁。旧2.5 Python/提示词、失败/三run16预留与现有报告保留。

最终主机310pass/零fail-error-skip：artifacts/validation/agent-a26-20261024T113849Z-b06c61/manifest.json。此前309版本为容量优化前结果保留。新边界覆盖80字符结论编号+192结论+64待核实请求；共享检查规则并去除重复表示，完整事实/结论/局限及原稿hash保留，不加限额。21容量场景docs/evidence/agent-a26-capacity-20261024T113843Z-25af30：完整请求最大494764B，候选902053B，Reviewer上稿9396B、Analyst上稿22170B；确实不存在合法补选的场景明确标无可执行追加返修，不伪造revise。

Go全包最终build/vet/test通过agent-a26-go-20261024T113849Z-7212c0（包含Web来源）；独立PG158pass/13明确opt-in skip、容器删除：i1-history-pg-20261024T113113Z-114941。两次冷Docker探针超时零测试的fail保留；仅隔离启动探针5→15秒，Go/Agent预算未动。镜像冷文件传输30秒超时history-agent-image-20261024T113950Z保持fail；仅本机构建复制设90秒并记录包字节/耗时，生产及测试预算不变。构建脚本后续10重复检查通过agent-a26-build-followup-20261024T114612Z-279286，不与310累计。

最终镜像sha256:b96db8a7d71ad95fa46a488d5161a4359aeeafc6144d7fed30ea097911e2b714，history-agent-image-20261024T114413Z；98741a54…为容量优化前中间镜像。七场景离线Web验证及桌面/手机截图目检通过：agent-a26-browser-20261024T114438Z，最终fixture f1503262，零请求/错误，含旧2.2兼容/未审查文本过滤/惰性文本/终止中文原因。原服务preservation_checks=pass、未切换：docs/evidence/agent-a26-release-gate-20261024T114638Z-4f477a。

最终21份待批准样例docs/evidence/agent-a26-live-payload-review-20261024T114506Z-bcdb03，固定既有CN/HK/US数据及b96镜像；首次113449Z-a54a15保留为中间样例，不用于最终批准。无新真实模型/来源调用。Go/实际Worker/PG容器验证进行中；旧合并Linux300秒超时的agent-a1-acceptance-20261024T113435Z-6d2c96保留fail。最终验证按旧基线224项（原300秒）及Reviewer新增专项（150秒）分批，均保留超时部分日志，不减少模块或提高原看门狗。

最后公共合同审计发现共享effect-request-2.6误保留research25_前缀；运行镜像原本已使用research26_。只修JSON Schema和现有合同测试实际请求断言，单项通过，受影响补充回归单独记录；不改受验运行Python/提示词。完整310源码差异将与构建脚本/公共合同两类后续证据明确对照，不覆盖历史hash。


## 2026-10-24 2.6 P0–P4完成，等待独立真实额度批准

最终Go/Worker/工具/PG受控验收agent-a1-acceptance-20261024T114456Z-ae9c92通过：固定Linux既有224项＋Reviewer26项，均零fail/error/skip；CN暂停恢复/HK/US/CN未知结果/CN取消五实际容器场景通过，所有本轮容器与网络已清理。310主机完整结果与29项公共合同、10项构建后续重复检查严格区分；不与310累计。最终21容量场景最大494764B，所有约定限额保持。

最终交付审计scripts/audit_research26_delivery.py匹配517文件，首版docs/evidence/agent-a26-reviewer-delivery-20261024T115346Z-799925.json，追加本条后另生成最终索引，原索引保留。旧2.5完整Python/提示词、原13回复/16请求与失败3run16预留工件均不变；当前310源码的三个后续差异明确绑定两份补充验证，未覆盖历史hash。详细结果docs/implementation/agent-reviewer-remediation-results-20261024.md，ADR0015及实施计划同目录已完成。

已向用户提交最终b96镜像对应21样例114506Z-bcdb03及新3run/18预留请求，目的地DeepSeek及6发送/600秒/393216输出上限明确；尚未收到本版批准，无实际模型/新来源请求。P5真实验收待批准；P6默认切换授权保留，以完整真实质量为门槛，双Agent后置。默认入口/原报告/订阅基准未变。


## 2026-10-24 2.6真实验收完成：hash字段混淆阻断，默认未切换

用户新批准agent-a26-live-20261024绑定最终b96镜像及21样例114506Z-bcdb03。唯一runner证据artifacts/validation/agent-a26-live-20261024T121434Z-736c53/manifest.json保持fail/Go exit1；实际3run/15预留（CN/HK/US各5），失败计数，余3发送不授权第四run，零新增财务来源请求。固定Python/提示词及21样例哈希未变。

三个Planner与三个Analyst均首稿通过，12工具批、24题所需事实均存在合法选择；九Reviewer均RESEARCH_REVIEW_CONTRACT_MISMATCH，三run最终RESEARCH_NODE_ATTEMPT_LIMIT，零最终报告。15发送请求按源码/当时父状态重建均匹配trace；三个Analyst及九Reviewer原回复接受状态与完整诊断精确重放。7份Reviewer误抄contract.schema_hash，港股后2份误抄contract.effective_schema_hash；正确review_contract.catalog_hash与受信provenance和校验端一致。返修仅报字段路径，没有可信期望值；准入早停使六次返修无previous_draft_view。

只读诊断仅替换九回复的review_contract_hash，其余合同检查均无剩余错误，明确diagnostic_only、不具发布资格，未更改原回复/账本或发布报告。不能将诊断衍生对象当作真实通过。完整请求最大247054B，15回复均stop无截断；供应商prompt688035/completion40027/total728062 tokens，活动180.265793秒，不代表金额。

最终Go全包build/vet/test agent-a26-go-20261024T121025Z-529fda通过；独立真实PG i1-history-pg-20261024T121025Z-960a1e为159pass/14明确opt-in skip，临时PG删除。首轮SHA256误替换为SHA266的编译失败证据120843Z-c0a050/2923ac保留，发生在模型前，已纠正复验。只读审计offline-audit-20261024T121827Z-528e32；原服务检查docs/evidence/agent-a26-release-gate-20261024T121840Z-c4e41d通过：同容器/镜像/卷/mock配置，网页与lzj身份A正常，三旧真实报告与原report全量相等，零启用订阅/未完成检查/排队。验收PG停止、独立持久账本保留，子容器及网络清理。

详细结果与具体建议docs/implementation/agent-reviewer-live-results-20261024.md：建议程序生成绑定信封，模型仅选择审查决定；operation/父稿/目录绑定及语义校验保留，基础设施身份错误停止，内容错误才有限返修；补本轮原回复与反馈驱动回归。此为后续建议，尚未改新协议或提示词、未增加真实额度。默认切换授权保留，但完整质量未通过，本轮不切换；双Agent后置。


## 2026-10-24 2.7程序绑定审查信封完成（离线/隔离通过）

用户明确批准采用程序生成身份/hash、模型仅输出审查决定，已完成独立research_v27/protocol13及共享Go/Worker/工具/报告/trace/UI支持。ReviewSelection只有decisions，额外身份/status/source字段拒绝；程序生成绑定/父稿hash/合同hash/status/source。Go派发前持久化snapshot+完整request+父/工具refs，再沿用原预算预留；接受时仅按精确已完成operation及原attempt关联原上下文，错身份/父稿直接RESEARCH_MODEL_CONTEXT_MISMATCH停止，内容错误才有限返修。旧无变化/未执行动作停止、unknown、原币、财务公式/期间和6发送/600秒等政策不变。

完整主机artifacts/validation/agent-a27-20261024T125112Z-e88a07/manifest.json为330项、零fail/error/skip，全部source_hashes未变（旧310+新12合同/8图）。早期9/12合同和8图重复开发检查不累加。最终Go build/vet/test agent-a27-go-20261024T125310Z-e0d37a通过；真实独立PG i1-history-pg-20261024T125000Z-7d40eb为167pass/15明确opt-in skip、临时PG删除。首轮漏ModelName失败124149Z-64ff82和清理挂起timeout124453Z-11fd8a保留；先删新上下文、先Rollback再Close，并加Go110秒内部看门狗（外层仍120秒）及未来超时部分日志，不提高预算。

最终镜像sha256:bcf6d732feb4b0b29c44caac700a484e56809df9ef8aeb08e9ea87c096c21033，history-agent-image-20261024T125129Z。固定Linux224+26+18共268项，零fail/error/skip；实际Go/Worker/工具/PG受控CN暂停恢复/HK/US/CN未知/CN取消五场景全部通过，agent-a1-acceptance-20261024T125310Z-bde028，容器及网络已清理。三份正式受控JSON通过精确确定性重建及来源metadata核对，report-rebuild-20261024T130009Z-3907c3；Markdown导出可用由Go检查，另存重建稿，不冒称导出字节比较。

24容量场景docs/evidence/agent-a27-capacity-20261024T125202Z-4d7abb最大492122B、候选902936B，原限额不变；早期21场景124530Z-ccac6e仅中间范围。七离线网页场景agent-a27-browser-20261024T125311Z通过，桌面/手机截图目检、零请求/异常，fixture e8b5cdfb。2.6便携原失败fixture2055426B/7613d143...保留15请求hash和九原Reviewer拒绝；新版只取decisions的离线兼容不是旧真实run成功。

最终21份可审阅样例docs/evidence/agent-a27-live-payload-review-20261024T125311Z-3fe8e3绑定最终镜像，全部仅既有CN/HK/US冻结数据及新版程序信封/安全返修内容。样例源操作是明确受控占位，不是实际供应商/Go来源。本轮零真实模型/新财务来源调用，未新增/重置live账本或复用2.6余3发送。默认切换授权保留，2.7真实质量尚未执行，未切默认或改订阅基准。

原服务检查docs/evidence/agent-a27-release-gate-20261024T125525Z-b0040b通过：原三容器/镜像/卷/mock配置、健康、lzj身份A及三旧真实report全量对象不变；零启用订阅/未完成检查/排队。详细计划/结果agent-envelope-remediation-plan/results-20261024.md，ADR0016。交付索引audit_research27_delivery.py核对旧2.6源码/原失败未变及最终全部证据；之后申请新真实3run/18预留须独立批准，不能将本轮受控结果作为默认发布门槛通过。


2.7现有库升级补丁验证通过：Go全包agent-a27-go-20261025T072310Z-57e5ba；真实PG i1-history-pg-20261025T072310Z-a9c797为170pass/16明确opt-in skip，包含独立数据库真实version9→10、旧run整行保持、重复迁移幂等，并沿用重复迁移不阻塞活跃任务检查；临时数据库全部清理。新增research_model_context_schema.sql独立version10，仅在旧版本执行，不重放base schema。切换器已将表/版本/非秘密运行旗标纳入成功条件。固定Agent镜像与真实三报告/11发送不变，重建Runtime后重新切换，不追加模型调用。


## 2026-10-25 2.7真实三市场通过，默认完整流程已切换

用户批准独立agent-a27-live-20261025（最多3run/18预留）及默认切换。固定Agent bcf6d732...、既有三市场冻结数据和21样例070243Z-811e4a；唯一实际runner agent-a27-live-20261025T071316Z-b61cf3/manifest.json为pass/Go exit0，实际3run11预留（CN4/HK3/US4），无新来源、无第四run、余7发送不复用。CN h_7979381686d9368ccb266e42b29714ee，HK h_5fd6f1a3edb8860317e18462f7f4faf9，US h_04af29fed243f1639db335f416275c1e均正式报告；各12期240指标单元，分别64/37/47原子结论。CN Analyst一次重复option、US Planner一次工具主题不匹配按原反馈恢复，HK首稿完成；三Reviewer原回复仅decisions且全部首稿pass，程序绑定真实operation/父稿/目录。

只读offline-audit-20261025T071700Z-f3446e核对11请求tracehash、原Analyst/Reviewer回复诊断及完整编译稿hash、派发上下文/原attempt/model_ref/父/工具refs；三正式JSON/Markdown精确重建通过。全部finish_reason=stop无截断，最大请求281255B，prompt426303/completion24114/total450417tokens，活动146.430979秒，不代表金额。验收库/账本已停止保留，子容器及网络清理；3验收报告在独立证据目录，不覆盖主库身份A旧报告。

首次切换071751Z-a80e34的健康/旧报告检查通过，但后验发现schema9跳过基础version6 SQL，生产缺research_model_contexts；072108Z-c3e94f已回滚原服务。该过程与旧记录保留，不宣称首次切换完整通过。修正为独立version10迁移，新增真实隔离version9缺表→10、旧run整行不变/幂等回归。最终Go全包agent-a27-go-20261025T072310Z-57e5ba通过，真实PG i1-history-pg-20261025T072310Z-a9c797为170pass/16明确opt-in skip、升级项pass、临时DB删除。Agent/Python/提示词和三真实报告保持不变，无追加模型调用。

最终Runtime镜像sha256:b9b3782edeac5a644f9aebc58274bf1cf26558ba1239d79a06e05cd5e64dbca2（history-runtime-image-20261025T072503Z）已部署；最终切换docs/evidence/agent-a27-cutover-20261025T072617Z-1afa83及独立后验agent-a27-post-cutover-20261025T072723Z-6fe1df均pass。网页127.0.0.1:8080新任务默认finrun-research-agent.2.7/research-nodes.2.7/protocol13、deepseek-flash真实模式；生产schema10/新表/真实模型和生产开关/非验收模式均验证。lzj仍身份A、三旧真实report对象全量一致、原卷保留，零队列/启用订阅/未完成检查。旧Runtime容器、私有配置备份及pg_dump保留供回滚；切换和后验均零模型/新来源调用。

今日Docker最初关闭、首个PG镜像检查失败零测试070619Z-1d269c；后台Hidden启动后恢复同三原容器，primary-restore-071250Z-68498f。首个Go build240秒超时070619Z-a88226保留fail补充记录，未提高限额；后续保护Go071208Z-0abae1和PG071007Z-cf62f1（169pass/16skip）通过。错误、回滚、复验分别记录，不覆盖历史证据。详细结果docs/implementation/agent-envelope-live-results-20261025.md；最终证据索引audit_research27_live_delivery.py。所有旧财务语义、unknown/原币/期间、无假设、金融股仅展示、四规则和每run6发送/600秒不变。双Agent实验仍后置。


## 2026-10-25 报告生成设计交接完成

已新增docs/implementation/report-generation-handoff-20261025.md和report-generation-prompt-20261025.md，面向新对话先澄清目标/出设计，不自动实施、部署或调用模型。交接涵盖实际2.7主流程/源码导航、三真实样例、严格财务/程序信封/覆盖/预算已定边界、待决报告读者与长度/输出范围、候选问题与设计交付清单、旧报告/索引保留和schema10升级教训。候选方向明确不是用户批准；本轮3run11预留的余7不能用于新设计验收。

基线docs/evidence/report-design-handoff-20261025T092829Z-6a3cea.json记录20个关键源码/样例hash及只读服务白名单观察；18个关键引用路径、三样例和20hash已核对，UTF8/Markdown文件链接检查通过。实际样例417/358/379行、64/37/47结论、待核实文字重复和比较缺两端数值等观察有源码与样例依据。应用代码、配置、报告和生产预算未改，零真实模型/新财务来源调用。历史交付索引保持原状；本轮追加日志造成文档hash不同是预期。


## 2026-10-25 报告生成设计第一阶段：源码/真实报告/开源参考核对

本轮按用户要求仅核对与澄清目标，未实施、部署、提交研究任务或调用真实模型/新财务来源。已读完整提示词/交接/最新STATUS/真实验收结果/ADR0012、0015、0016及相关源码；三市场验收报告JSON/Markdown重新统计，交接20项源码/样例SHA256全部匹配。确认HK五组、US三组完全相同显示句来自不同question-bound选项，展示合并不能丢覆盖；CN现有计划偏数值/符号/定义，表格可用值不自动成为已审查摘要。

公开GitHub核对FinRobot共享展示投影/快照、Template-Based Financial Report Generation问题模板、FinRpt评测入口；仅设计借鉴，未克隆/安装/执行或上传本地内容。FinRpt README声称MIT，但根LICENSE请求404，未完成许可证文件核验。细节docs/implementation/report-generation-discovery-20261025.md；本阶段证据docs/evidence/report-design-discovery-20261025T093923Z.json及report-design-github-20261025T093923Z.json。

已发三组目标澄清，等待优先价值、阅读/输出形式、现有重组与新增可验证组合表达的范围答复；未回答不等于批准。确认目标后再交正式设计、示意和执行计划。未复验当前生产状态；未运行构建/单元/PG/Docker/供应商测试，本轮统计与hash检查不冒充功能或真实模型验收。已发布报告、旧索引和预算保持；阶段文档/根日志只追加。


## 2026-10-25 报告生成设计第二阶段：目标确认与方案提交（待批准）

用户已确认：关键发现/财务变化优先，明确逻辑顺序、展示省略及图表；网页与Markdown同步，3–5分钟主体加完整分析/附录；比较既有重组与可验证跨指标组合。已交付docs/implementation/report-generation-design-proposal-20261025.md，比较A与B，建议A展示底座后做B最小范围（五必需槽位及R1收入/归母TTM同比方向、R2同期现金流/合并利润关系）；不增节点/数据源/财务公式/预算，正式版本与合同需独立路由。方案尚未获实施、上线或真实模型额度批准。

离线茅台A/B示意及PNG/SVG/逐点JSON在docs/design/report-generation-20261025/。A图表14点及五个正文证据均对应原accepted结论；B四个数值取同一冻结数据，组合未获原模型审查。校对发现初稿误扩大待核实范围，已将原8请求与12缺失事实分开，并取消将已知不可比改为新待核实；历史初稿单独保留并标明不可作为推荐。原报告原文作为对照附录保留。

证据docs/evidence/report-design-proposal-20261025T104203Z.json：交接20项源/报告hash仍全部匹配；逐点Decimal格式化与引用、五个证据、八个待核实成员、四个B基础值、原稿文本和本地链接检查通过；PNG已解码和目检。三市场代表性八槽位均28个不同引用、每题≤12且目录存在，仅引用数量核对，不是新Compiler/容量通过。未运行应用测试、PG/Docker、实际网页、真实模型或新来源；3–5分钟阅读目标未实测。应用代码/配置/生产服务未操作；保留历史证据并等待用户选择方案及授权。


## 2026-10-25 报告生成B最小范围离线实现获批（D0）

用户回复“是”，批准按提交的推荐B最小范围进入离线实现：A展示底座、五类必需研究槽位、R1/R2两类有限组合及每份0–2图。真实模型额度及上线未批准，不改现行生产配置。实现采用独立research_v28/research-nodes.2.8、Worker protocol14、history-report.2.8及research-reading.1.0；冻结2.7源码/提示词/共享合同及三真实样例保留。基线artifacts/validation/report-b28-offline-20261025T104531Z/baseline.json保存冻结hash及共享Go/UI变更前副本。D1展示与D3有限语义先独立模块实现，D2接图/导出，D4离线/受控检查；逐阶段追加证据。


### D4首轮隔离PG检查及修正

隔离PG i1-history-pg-20261025T112200Z-0e509d 保留fail：197个事件中只有TestResearch28ErrorRegistryAndProjection失败，原因是新JSON错误注册表漏列基础设施RESEARCH_MODEL_CONTEXT_MISMATCH；Go映射含该码。已将其补入公开注册表，不加入可付费返修CODES，完整性错误仍直接停止。新增绑定持久不可变/原operation父稿/缺上下文零预算、live零派发等PG项已通过，17项真实模型/固定容器opt-in明确跳过，临时PG已清理。待完整复验，不追认首轮成功。


### D4首轮固定Linux检查及边界修正

固定镜像0aa2b47f...的受控验收agent-a1-acceptance-20261025T112419Z-b2090b保留fail：旧基线242项和Reviewer26项通过；新阅读组23项中22通过，唯一失败为主机Pydantic2.10生成的单值enum+const与固定2.14仅const的字面差异。改为仅规范化冗余enum/title/默认additionalProperties=true后比较约束，仍检验Reviewer闭合decisions合同，不跳过有效约束。该轮未进入真实Go/Worker/PG场景；自有容器/网络均清理。

同时补充R2边界：只有已确认起点和阶段的year_to_date累计期间可生成“累计”关系，单季/缺起点/未确认阶段明确阻断，即使两个原指标各自可用；不改原数值或原工具状态。增加负例并重建镜像，旧镜像保留，不将旧轮视为最终通过。


## 2026-10-25 报告生成B最小范围离线实现完成（D1–D4）

五必需研究槽位、R1/R2有限关系、新独立2.8节点/程序Review绑定、同源阅读树/0–2SVG/精确格式化/证据与完整覆盖/Markdown及ZIP、Go/Worker/API/UI版本集成已完成；默认不开启2.8，live硬拒绝，生产配置/容器未替换。最终打包镜像7c770a64bc8e2b0769b5643d4460d11356692f2ccae488520c3e728d771b80c4；无真实模型、新财务来源或旧额度消费，无新DDL。

最终主机25通过；Go build/vet/test通过（207 pass事件/114 opt-in skip）；独立PG180通过/17 opt-in skip；完整固定Linux292通过、零skip；最后仅Markdown段落空行补正后，195个其余打包源文件hash相同，最终镜像24项阅读/工作流及完整五场景Go/真实Worker/工具/隔离PG复验通过，临时容器/网络均清理。9项离线网页检查、三市场Markdown实际渲染/图像/说明段落、本地九下载链接均通过。容量6场景最大请求200303B/安全上稿12175B/效应输出857452B/ZIP1167183B；真实可达28事实/33结论/41目标，不冒充满96/192/200实测。原2.7冻结34文件hash及变更前共享副本保持；旧CN64结论、12unknown、原8待核实成员分别保留。

首轮PG错误注册表、Linux schema生成差异、Markdown实际排版问题及修复证据均保留；完整阶段账本docs/implementation/report-generation-b28-execution-20261025.md。交付docs/implementation/report-generation-b28-offline-results-20261025.md，汇总证据docs/evidence/report-b28-delivery-20261025T115422Z.json（含44工件hash）。三市场可切换网页和本地下载在artifacts/validation/report-b28-offline-20261025T104531Z/preview-site-final/index.html；最终JSON/Markdown/ZIP/具体请求载荷在reports-final-format目录。真实供应商质量/返修/预算成功率与3–5分钟阅读时长仍未验证；新真实额度及部署未获批，D5/D6不执行。


## 2026-10-25 读者报告结构重设计（按用户最新反馈）

用户认为内容过多、代码参数与技术资料影响阅读，明确要求文字和图表、分节总结、参考其他成品并做取舍。已核对现有三市场Markdown约9.8–10.1万字符/2216–2312行，包含大量JSON与附表，不将其误称分析文字字数。查阅微软2025年报、CFA2025获奖报告实际PDF并目检、FinRobot已定位提交中的MSFT成品HTML；借鉴摘要/主题/图文就近，拒绝照搬长目录、密集版式、预测评级等内容。参考不作为本地财务结论来源。

新方案为开篇结论＋收入与利润/现金流/负债与流动性三主题，每主题少量已获准事实及必要缺口，0–2图就近放置；取消读者页面/Markdown默认包中的技术参数、逐期全表、逐条原子稿、完整unknown和运行/规则/审计区，后台原证据与完整覆盖保持。三市场可阅读示意Markdown698/724/682字符；网页实际可见592/618/576字符，分别两图，窄屏独立图形布局。数据、原币、期间、R1/R2及未知边界不扩展。此为人工设计编排，不冒充新Reviewer或真实模型结果。

设计docs/implementation/report-reader-structure-redesign-20261025.md；新示意docs/design/report-reader-redesign-20261025/reader-preview/index.html。三市场桌面/390px窄屏六项、零技术块/表格、图像和无横向溢出/HTTP/页面异常核对通过，CN桌面/US窄屏已目检；原初稿preview及对应证据保留。应用Python196打包源文件和原Go/UI哈希全部保持，旧交付44工件未变；只新增设计、样例、公开参考及追加记录，不上线、不调用真实模型/新财务来源。3–5分钟阅读目标尚未计时。阶段证据：docs/evidence/report-reader-redesign-20261025T121933Z.json。


## 2026-10-26 读者投影2.0实施启动
保留1.0精确重建，新2.0只在读者展示段落与图；后台全量证据和旧报告不改。仅离线mock/构建，禁止live与部署。基线：artifacts/validation/report-reader-20261026-015311Z/baseline.json。


## 2026-10-26 读者投影2.0离线实施与主机验收完成

新增research-reading.2.0及独立reader对象，旧reading1.0构建/Markdown/ZIP保留；正文为开篇与三个财务主题/就近图/极简说明，完整来源和coverage后台保留，账本区分开篇/文本/图点/图边。网页新分流不预建技术DOM，运行记录点击才创建；默认新ZIP仅Markdown+必要SVG，父稿/owner-run/hash保护保留，财务定义/R1/R2/模型节点/额度不变。

最终40项Python阅读/实际mock工作流通过，Go build/vet/test通过（216 pass测试事件/115明确skip，其中新跨语言检查另显式对三市场实际Python工件通过），Runtime独立Windows二进制构建通过。final-r2c三市场网页1280/390六项、三份实际Markdown渲染、篡改拒绝、MD/ZIP逐文件一致通过；604/641/643字符包含Markdown语法与路径，不是纯中文词数。旧1.0三市场MD文本及ZIP字节精确重建，旧2.7冻结34文件/旧44工件hash保持；主代理独立复核财务对象与旧44hash及手机截图。

Docker初次镜像构建因daemon关闭失败，证据保留；因unless-stopped潜在自动恢复生产服务，主代理决定不启动引擎。本轮未完成新镜像/固定Linux/隔离PG，不拿旧通过替代。源码包明确source-only，二进制未运行。主代理额外Playwright context检查因Browser already in use在执行前阻断，不计通过。原生产配置/服务、2.7默认、2.8 live硬禁默认false未改，零真实模型/新来源/额度消费；未部署，阅读时长未实测。

结果：docs/implementation/report-reader-results-20261026.md；执行/返修/失败：report-reader-execution-20261026.md；ADR0018；索引docs/evidence/report-reader-delivery-20261026.json。最终样例artifacts/validation/report-reader-20261026-015311Z/final-r2c/；基线/初轮/CRLF失败样例保留。


收尾：仅按本轮唯一目录和18928/18929命令行核实并停止两个自有静态预览Python进程，剩余0；未动其他浏览器/服务。清理证据artifacts/validation/report-reader-20261026-015311Z/preview-cleanup.json。最终HTML为离线文件，重新预览可显式启动本地静态服务器，不需要生产服务。


### 2026-10-26 收尾：Linux无jsonschema依赖的测试分组修正

主代理最终发现新增schema+核心重建复合测试无条件导入jsonschema，而固定Agent依赖锁未安装它。已拆为test_reader2_schema_matches_actual_tree与test_rebuild_binds_full_parent，仅前者按既有host_only_development_checks排除；核心父稿/篡改拒绝测试继续留在Linux reading组，未整体跳过安全测试。只修改tests/python/test_research_reader_v2.py和scripts/check_research_acceptance.py，无Go/财务生产代码变更。

新增专项schema-test-final/result.json及reader2-host.log：reader2主机16项通过，AST静态核对schema为host-only、核心重建仍在Linux组且其余15项没有jsonschema导入。阅读相关库存从40拆分为41项；本次只重跑16项，未变的旧25项沿用checks-final/result.json已记录结果，不声称本次重跑41项。未启动Docker、未重跑Go、未增加依赖或改变Linux验证未完成的状态。

原40项记录、原3e820c索引、原source-only包及其hash保持；源包只含应用Python/提示词/合同，不含本次改动的测试和验收脚本，所以不重打。新的最终补充索引为docs/evidence/report-reader-delivery-20261026-final.json，引用原索引并记录两个文件最新hash及追加文档hash。此前旧44报告/工件与财务源码保护不变。


## 2026-10-26 读者报告2.8真实验收/上线准备（进行中）
用户授权上线及真实模型试跑，主代理固定新scope agent-a28-reader-live-20261026、3run18预留/单run6发送600活动秒。已恢复原2.7 live并验证身份/旧报告/原卷/schema10。新Go/Worker/Python14验收与生产批准分离、独立持久scope保护已实施，最终Go/隔离PG通过，新Agent和Runtime镜像构建成功；固定Linux/E2E与主审门仍待完成。尚未真实调用/新增财务来源/默认切换，旧scope余额与旧证据不复用。详情见implementation/report-reader-live-release-execution-20261026.md。


### 2026-10-26 真实调用前离线门准备完成
最终Go build/vet/test通过222pass/116明确skip，显式三市场Python→Go MD/ZIP成员一致验证已执行；隔离PG195pass/18独立opt-in skip。固定Linux完整轮242基线+26Reviewer+42阅读/门控零skip，Planner提示词补齐原批准两goal后新Agent e1d2cdb6…复验42阅读/门控及全部五Go/Worker/工具/PG场景通过；旧轮保留。Runtime12457ca0…固定。21真实结构载荷含合法语义返修，400最终源hash绑定；旧34/44hash保持。第一门索引docs/evidence/report-reader-pre-live-review-20261026.json，等待主代理调度，零真实模型/新来源调用、生产仍原2.7 live。首轮PG fixture未打开判fail、两次载荷准备失败保留，不算通过。


### 2026-10-26 第一真实尝试失败，恢复审查已准备
原scope三个run在Planner model_begin均被遗漏的无条件live拒绝阻断，3run/0发送/0tokens/无报告；原账本停止保留，原批准/失败证据未改，未上线。已修agent.go单处条件复用批准门控；原mock E2E未覆盖获批live路径的漏检已记录。新增真实Worker live bootstrap+真实DeepSeek SDK本地MockTransport全链路，原验收/闭合恢复/生产三获批case各3受控预留并正式测试报告，未批准0预留；4case及资源清理通过，零供应商网络请求。测试wrapper资源接口失败另轮保留后修复。
最终恢复Agent5887ad4e…、Runtime263a6eec…，Go223pass119skip、隔离PG197pass20opt-in skip、最终Linux阅读/门控42零skip及完整五E2E通过。新scope agent-a28-reader-recovery-live-20261026仅为本次授权内故障恢复准备，最多另3run/合计真实发送仍≤18，未执行真实恢复；原scope0发送不复用余额或重跑。审批和403实施hash/新21载荷/原失败精确hash均绑定，索引docs/evidence/report-reader-recovery-pre-live-review-20261026.json。当前原2.7 live服务保持，等待主代理gate1-recovery，后续上线仍需gate2。


### 2026-10-26 最终：仅CN真实报告成功，未上线
恢复scope CN4/HK2/US2，总8真实发送，169426prompt/9497completion/178923total tokens（非金额），CN正式reading2.0报告606 Markdown字符/2图，HK/US Planner工具不兼容后返修5组>4失败，三市场未通过。gate2不放行，未第三批、未生产新任务或来源，原2.7 live服务/身份A/旧报告/卷/schema10保持；032842Z-5eaf53独立后验通过。两个真实账本均停止保留，原3run0send不重跑。
冻结host audit受Pydantic字面schema差异阻断，改在同5887固定Linux镜像network=none运行同auditor成功，8原回复/程序信封/请求hash核清，CN JSON/MD/ZIP成员精确重建，all_three_reports_verified=false。CN同JS预览18930/PID29620按要求保留，桌面/390截图和下载核对通过。
仅离线补planner提示最多4工具组/兼容合并，原HK/US两稿仍拒绝；人工纠正+完整Mock合同可达但绝非真实成功，新prompt81bc8074…未打包上线/重试，原真实镜像/审批/失败产物保留。最终摘要implementation/report-reader-live-release-summary-20261026.md，最终补充索引docs/evidence/report-reader-live-release-final-20261026.json。


## 2026-10-26 阅读3离线完整展示完成

新增独立 `python/finrun_agent/reading_v3.py` 与 `scripts/prepare_reading3_preview.py`；不修改旧reader2、原真实CN JSON/Markdown/ZIP、财务源码、提示词、共享合同或生产candidate。新目录 `artifacts/validation/report-reading3-20261026/final-r5/` 是同一真实CN报告的离线重排，不是重新调用模型生成的报告。前四稿与其检查保留。

摘要3条给具体获准数值和R2关系；三主题自然段恢复6项被省略信息，4个相邻历史比较进入主题，2个非相邻比较放附录。27块均有精确claim/block/sid位置，3个重复R2支持映射同一关系句；16个展示claim、22事实、8问题和2待核实成员保留。正文“依据”点击自动展开附录，列出并高亮本段全部支持指标；Markdown对应同一引用集合。精确原值附单位，倍数和比例值分开，币种写“底层财务数据币种”；TTM起点不猜，累计起止仅沿用可确认语义。验收/模型/市场失败说明移至独立报告信息页。

独立工作流HTML展示10步主线、输入输出、模型与程序职责及可定位源码；生产手动2.7、独立试跑2.8、阅读3分开。监测明确沿用 `finrun-history-agent.1.0` 固定pins，不误称自动进入三角色新链。

主机专项5项最终通过（内容不丢失、精确值/期间/单位、claim唯一及全部实际展示、全部支持集合/导出一致、父稿/篡改拒绝、旧Markdown精确重建）；旧reader2的16项此前独立通过，最终单位展示补丁后只重跑专项5项。1280/390报告/流程/信息/实际Markdown渲染无横向溢出，依据组6项全部打开并高亮，3附录默认折叠；无页面错误/外网请求。MD/ZIP/信息/流程返回200，71个本地链接及源码行锚点通过；新ZIP Markdown与图成员逐项一致。原四个保护工件相对首轮基线字节相同。

截图已保留并目检CN窄屏、桌面/依据、流程窄屏。预览只绑定127.0.0.1:18931，最终自有PID13184，记录server-r5.json；旧18930未动。正文3–5分钟仍为未计时目标；未运行Go/PG/Docker/供应商验收，未部署、零新模型/财务来源请求。结果索引 `artifacts/validation/report-reading3-20261026/delivery.json`，浏览器 `browser-final.json`，逐块映射 `docs/implementation/report-reader-depth-content-map-20261026.md`。历史失败和索引不覆写。

## 2026-10-26 reading3正式阅读离线检查（阶段记录）

- 主机 `artifacts/validation/reading3-host-20261026T080902Z-576c3e/result.json`：52阅读、5独立旧sidecar通过；Go build/vet/test 221pass/123明确opt-in skip；新三市场Python→Go MD/ZIP成员一致；旧34源码/44工件保护通过。此后有test-only/验收runner增量，最终专项另列，不冒称此前Go测试覆盖所有后续测试源码。
- PG `i1-history-pg-20261026T080902Z-2e0d09`：Go exit0但旧reader2未显式提供fixture导致总判fail；保留。`i1-history-pg-20261026T081108Z-babb9d`：200pass/22独立opt-in skip、临时PG清理。
- 固定Linux原轮 `agent-a1-acceptance-20261026T080957Z-b2dd9c`：242/26/51各批日志零failure/error/skip；五mock Go/Worker/PG场景通过，但finally Docker清理超时→整体失败且缺最终manifest。独立post-failure-resource-audit核对日志hash、三个Exited0容器及清理、原PG/setup notfound、network移除。不能将原轮称整体通过。
- 新验收runner保留progress和最终manifest、逐资源unknown/退出/removed状态。`agent-a1-acceptance-20261026T082040Z-8b114e`因新test-only provider括号语法错0预留失败，原失败保留；cleanup实际已移除但小写notfound识别问题另审计补证。修正后 `082349Z-b8be64`及补detail的`082742Z-9f0548`九live-mode本地SDK stub场景通过、cleanup_complete；后者真实记录两Planner负例终态RESEARCH_NODE_ATTEMPT_LIMIT，拒绝分别TOPIC→SCHEMA和TOPIC→TOPIC，无报告、各2预留。终态/节点码断言及readingfocus最终复验待追加。
- Browser `reading3-integration-20261026/preview-r2/browser-r2.json`：三市场1280/390全部claim与精确依据集合、报告信息、MD/ZIP返回200、篡改拒绝、0API/页面异常/外部请求；`browser-default.json`另核三附录均折叠、无溢出。Connector最初Browser already in use在执行前失败；改用独立headless上下文。原browser.json因检查折叠附录里的不可见链接超时判fail，修复测试先打开其父details，不改产品行为；全部失败文件保留。

本阶段零真实供应商/新财务来源请求，未部署。真实3市场小样本/阅读时长尚待独立验证。

## 2026-10-26 Reading3真实与生产发布最终验证

- 最终九live-mode本地SDK专项083054Z-c6d626与reading focus083320Z-2191fb（51项+完整五mock E2E）均pass/cleanup_complete。最终两Go测试源增量在专项中编译，应用镜像输入无变化。
- 唯一真实scope3run10预留/10确认，三市场reading3正式报告；267000供应商tokens，99.1911活动秒，HK一次TOPIC拒绝后恢复。固定镜像禁网offline-audit-084130Z-833c11三市场原回复/程序信封/JSON/MD/ZIP精确重建通过。audit-linux-084056Z首轮因cmd挂载缺失失败，084126Z同auditor SHA/固定镜像补只读挂载通过，容器退出移除；不是实际报告失败。
- 原生产三容器停止状态有独立观察与084544Z恢复证据，未推断原因；SQL五项idle0后才恢复原调度器。084547Z preflight、085211Z cutover、085219Z postcheck均pass；身份A/三旧报告对象/卷保持，schema10和真实2.8生产flags、非验收模式核实。配置+pg_dump私有备份及旧Runtime保留，零额外模型/来源调用，未新增付费生产研究。
- actual reader-preview-r2/browser-r3.json、browser-default.json与markdown-browser.json：三市场1280/390正文、全部16/18/19 claims/精确依据、报告信息、下载/篡改拒绝及MD六尺寸通过；0API/页面异常/外网，默认三附录折叠，顶端仅切换导航。旧preview证据保留。
- evaluation-with-reading3与evaluation-reproduced实际12行4批、JSON/CSV/MD逐字节/SHA相同；篡改/缺市场/重复scope/run及用量缺键不能补0的评测回归通过。固定样本、不同合同与故障背景不构成泛化/严格AB或金融分析准确率证据；阅读时间和并发/规模性能未测。

## 2026-10-28 原文研究阶段0/1离线草案

独立SEC采集和草案合同专项7项通过、零skip；首轮系统Temp沙箱拒写失败保留在实施记录。该结果为假数据与模拟超时，不证明真实公告、慢流或研究质量。详情见 [执行记录](implementation/financial-evidence-execution-20261028.md)。

## 2026-10-28 原文研究实验补充

冻结五家公司十份真实10-K及旧SDK结构化证据；AAPL/MSFT三个字段的窄范围原文对齐和既有同比为离线实验。最新专项SEC24项、实验研究/比较13项、旧历史指标7项通过，均非全仓回归；8条来源先行片段诊断不是人工金标。阶段2表格/脚注、阶段4完整合同与硬限时、人工金标/真实模型质量门和阶段6接入均未完成。详见 [执行记录](implementation/financial-evidence-execution-20261028.md)。

## 2026-10-28 首批产物最终独立验证

上述中间轮之后，结构化Planner、逐题覆盖及offline supervisor完成实验修复：真实10秒阻塞模拟被2秒硬终止，kill/wait及发送预留/unknown保留，正常单步也累计父进程实测活跃时间；这不是Go生产权威账本。主代理最终离线/模拟及真实进程终止专项49项通过、0失败/错误/跳过，见 `artifacts/validation/financial-evidence-independent-tests-20261028-r2/result.json`，不与前轮测试计数相加。

十份原文身份核对、24条事实与70处inline/6同比独立重放、324个历史实现hash保护及35成员人工审阅ZIP逐项重读已留证。人工复核尚未返回；无真实模型、Go/PG/Docker集成、生产健康或发布验证，不能将程序数值对齐或模拟Reviewer通过称为分析质量。完整结果见 [阶段结果](implementation/financial-evidence-milestone-results-20261028.md)。

## 2026-10-28 Apple/Microsoft候选标注

20题来源先行候选的schema、原件/manifest hash、实际期、DOM及精确文本复核通过；本轮候选/DOM定位专项6项与评分入口专项3项通过。逐题人工复核未开始，候选不是金标。20题检索仅为映射/读取诊断，不是正式Recall或质量评分；详见 [候选标注记录](implementation/financial-evidence-candidate-annotations-20261028.md)。

追加最终验证：主代理对冻结r7进行独立来源重放，20题82处引用及相应单位、表头、期间和数值通过；相关专项最终59项、0失败/错误/跳过（包含既有回归，非59个独立研究案例）。真实ZIP19个载荷成员逐项重读SHA与候选逐字节一致，返回表仍pending。原件与旧索引保留，生成器重用既有r7目录被拒且原四工件hash不变。DOM诊断先验源后按同SHA/实际路径映射，82项可定位；前5展开后2/20组对应块均读到，18组未齐，0读取失败，表格/脚注语义未评。无新网络、付费模型、Go/PG/Docker集成或生产验证；正式质量评分仍not_evaluated。

追加：来源候选/定位9项及评分门3项通过；真实CLI拒绝不存在DOM，已有r7目录拒绝覆盖且四工件hash不变。原文审阅的GBK终端显示失败已记录，UTF-8来源JSON保留。r7 20题仍全部待人工复核；v3诊断2/20仅为映射块读取齐备，不是正式质量评分。

## 2026-10-29 自动化继续实施（人工环节取消）

用户取消人工评测；旧pending留作历史，不作为开发前置条件。实际旧诊断重跑与原工件逐字节相同，20题82引用重新从原件独立重放通过。新增跨公告取证、同run共享搜索/读取计数及完整章节失败保留；最终相关62项通过、0失败/错误/跳过，见 `artifacts/validation/financial-evidence-auto-20261029-r1/tests.json`。包含既有59项及新增3项，非62个金融案例，不与旧轮累加。

主代理另行检查策略/runner/hash、20题全集、实读块与冻结索引逐字节相等、操作日志及跨题累计预算，重算B机械参考覆盖4/20、C2/20。B20个容量失败保留；C20次独立诊断240工具不能当一run。同公司run各尝试2题即8搜索/12读取/20工具，其余8题未尝试清单完整。覆盖不足不判语义正确，不能据此称新方案优于旧方案或允许正式接入。

无真实模型/token、Go/PostgreSQL/Docker集成或生产验证，本轮无网络/付费模型/生产操作。600秒只验证软账本使用，当前诊断未启用硬监督；旧监督器真实杀进程回归在62项内通过，不构成本策略端到端硬时限证据。结果及复现入口见[本轮记录](implementation/financial-evidence-automated-continuation-20261029.md)。

## 2026-11-01 单任务候选最终核验

`financial-evidence-task-verification-20261101-r1/tests.json`：相关71项通过、0失败/错误/跳过，覆盖既有62项及共享取证/Planner/阅读专项，不是71个金融案例。随后只修复390宽长DOM文本撑宽；阅读3项复验通过，不与71累加。原MSFT浏览器失败和截图保留；最终两家各1280/390、全部7主张、1/2处原文引用、图表和精确文本通过，无溢出/页面错误/外部请求，主代理目检截图。

两家公司r3源码/输入执行前freeze、4次模拟请求及回复hash、实际计划参数和搜索日志、读取来源和原件DOM、各6事实/3已有计算、父稿及输入binding、阅读JSON及实际ZIP6成员逐字节一致均独立验证通过。合法替代计划改变真实搜索，非法来源拒绝且无bundle。新runner超时负例已触发kill/wait退出1，自动重试false、账本unknown；实际启动/清理耗时约3.057秒，不声称0.001秒硬截止或可恢复发送额度。

真实来源重放与模拟工作流/浏览器验证分别记录，不称金融准确率或真实模型AB。没有新来源/付费模型、Go/PG/Docker集成或生产验证；真实tokenizer、语义支持充分性、跨进程配额恢复及正式接入待完成。完整记录见[候选交付](implementation/financial-evidence-task-reports-20261029.md)。

## 2026-11-01 阶段2—4功能核验

最终 `financial-evidence-stages234-20261101-r4/tests.json`：90项相关主机测试通过，0失败/错误/跳过，不跨轮相加。覆盖表格跨度/单位候选/脚注链接、Item7/7A、缓存总额、索引/计数下界、财年解释/公告期间区分、晚披露/版本/可比性、开放问题/综合、六发送补查返修、假引用/自由数字/因果/遗漏、未知回复、旧状态/尾部回滚及已收回复不重发等风险。

真实冻结输入：10份/712张表结构检查；仅几何/source位置，不把全部表头意义宣称已确认。两报告各6事实/3已有公式及20/27实读块回到原件通过。独立事件审计确认两家公司各4不同PID、4模拟发送、14总工具、单调预算及正确请求/回复hash；JSON Schema及每包6成员ZIP精确重读、1280/390图表/引用/无溢出/无外部请求通过。

真实子进程负例含取消时已预留模型发送、超时kill/wait、并发RUN_BUSY、终止后再次step无重发，以及dispatch前取消零发送/工具。没有把unknown额度恢复成0。r3曾独立发现末端trace可变引用hash不一致，未追认为pass，原失败及r4修复重跑均保留；最初系统临时目录权限错误和授权重跑也保留。

CLI/live gate仍拒绝没有真实tokenizer/scope的实际发送，本轮0网络/付费模型/生产操作。未运行全仓Go/容器/数据库集成，没有金融分析准确率或生产级预算权限证明。见[阶段2—4完整记录](implementation/financial-evidence-stages234-20261101.md)。

## 2026-11-02 阶段5离线准备工具

`financial-evidence-stage5-preparation-20261102-r1/tests-final.json`：本轮9项主机测试（新工具6、旧比较入口3）通过，0失败/错误/跳过。未重跑或累加上轮90项；新工具验证篡改、额外文件、路径越界、假授权、源输入变化、输出独占、超限内容完整保存与未知token。新CLI build和verify实际在Apple/Microsoft冻结来源执行。独立auditor未导入构建器，重算所有物理范围/完整相交块、实际读集、原文片段与chunk hash、必要上下文、数值底座、共同任务和canonical字节，通过。

最终r7候选B为718/1694块、4,283,737/12,379,201字节，C为20/27块、64,811/64,920字节。B大载荷含表格几何/定位，纯文本另列154,296/604,164字节；不是整章方案不可能或C质量更好的证据。tokens均未知，系统/供应商封装未冻结，Microsoft重复标题的逻辑章节仍未知；没有语义准确率和付费执行准备度证明。

Terra首次问题解析失败及中间r2—r4保留；主代理r5错误bundle键、r6函数名被计数器覆盖的失败亦保留，r7修复后按冻结源码构建通过。原1392文件在修改前逐一核对全部一致，后续仅在允许追加文档中留实施记录；旧生产实现和历史工件不改。0网络/模型/生产操作，未做Go/PostgreSQL/Docker集成或生产健康检查。详见[结果与复现](implementation/financial-evidence-stage5-results-20261102.md)。


## 2026-11-02 紧凑投影与官方数据离线计数

compact2+准备6+历史比较3，共11项主机测试通过，零失败/错误/跳过，不跨轮累加。四份候选由独立解码器全对象比对原r7证据/任务相等；真实SDK仅通过内存MockTransport捕获wire，零真实模型请求。C实际wire约55/60KB，官方数据离线chat模板20,073/21,138tokens；旧Apple C为27,031。B仍超512KiB/24k上限。未证明压缩格式模型可读性、完整逻辑章节或金融准确率。公开官方文档及tokenizer联网下载成功，首次ZIP超时/默认shell网络拒绝和随后获环境审批的成功保留在结果文档；没有密钥/付费/生产调用。详见 implementation/financial-evidence-capacity-results-20261102.md。


## 2026-11-02 章节连接与三角色请求冻结

新增语义表格投影及三角色独立SDK请求合同。四原件八个章节组物理连续；显式continuation闭包逐项核查，两处范围外目标实际已在保留父块及链接原文中。独立解码14,593个保留语义格子一致，不声称全部隐含关系已确认。最终角色r6八次真实SDK本地捕获均低于512KiB/24k输入，最接近上限为Microsoft补查Analyst23,858tokens。18项相关测试通过，首次系统临时目录17个权限错误与仓库临时目录复跑均保留。

已冻结4run/24发送、576,000输入/98,304输出tokens、拟申请USD0.30的独立scope方案，未批准/未执行，也没有硬消费封顶保证。固定B全文方案仍超限，live执行入口仍关闭，故不是批准即可执行的完整付费包；不要求空白额度授权。0真实模型/生产操作，未核查即时健康；监测与旧合同不改。详见 docs/implementation/financial-evidence-role-freeze-results-20261102.md（文档内相对路径以仓库为基准）。


## 2026-11-02 可直接审阅的隔离付费验收对象（待授权）

最终批准对象 docs/implementation/financial-evidence-paid-approval-20261102-r8.md，pack SHA256 ced9a9c3deb787b8fe9b34b534929f36cf223b8ab332072c9bd7c7b7ad418b37。原B两期Item7/8仍超限；本次另名B_current_MDA/C_current_MDA，在相同最新冻结MD&A语料比较全文与按需，两期现有数值及公式相同，不冒称原B成功。新执行入口具备精确wire/token准入、独立scope共享额度、效应前fsync、真实回复封存、短引用展开、未知不退款/不重发和监督取消回收；旧SDK/live流程及生产实现未改。

四个mock run各3发送、全部reviewed；独立解码724块出现/1428语义格子出现、原件数值审计及阅读导出通过。28项主机测试零失败/错误/跳过，真实子进程取消/超时/并发/启动前取消/未批准拒绝通过。r7取消撞中日志未提交尾部的失败完整保留；r8新增独立未知终态证明，保持尾部/锚点/预留，故不承诺所有中断可恢复执行。详情见 docs/implementation/financial-evidence-executable-results-20261102.md。

拟独立4run/24发送、本地额度USD0.30；每run6发送600秒32工具8搜索12读取不变。没有真实模型调用，没有live批准回执或真实scope，未操作生产或核查健康。下一步仅等待用户对冻结对象的明确付费授权；不得复用旧scope或余额，供应商账户无硬封顶的限制已披露。


## 2026-11-03 r8获批后真实API验收受供应商繁忙阻断

用户批准冻结r8（pack ced9a9c3deb787b8fe9b34b534929f36cf223b8ab332072c9bd7c7b7ad418b37），新live scope执行。4run完整分母：Apple B Planner真实发送1次，供应商service_unavailable_error、无usage/模型结果；另3run均被共享scope未知门禁阻止、0发送。0reviewed，四worker回收，无重试。首请求wire12,406字节/离线3,594tokens；USD0.0121152预留保持pending，实际收费未知，不能将confirmed_usage=0当免费。

原始请求/错误、终态和独立审计留存，冻结版本/模板/历史不改。阶段5质量/成本未得结论，未进入Go/数据库/生产接入，生产健康未检查。再次付费必须另备新scope/额度批准对象，不能清除pending或复用旧余额。详见 implementation/financial-evidence-live-results-20261103.md（从docs/evaluation读取时为../implementation/financial-evidence-live-results-20261103.md）。


## 2026-11-03 获授权单次诊断重试成功

用户要求“再试一次，检查一下是哪出了问题”，限定为原Apple B Planner完全相同wire的一次POST，新独立scope；未续跑整批。HTTP200/4.161秒，输入3618/输出570tokens，峰价估算USD0.0017694；离线计数3594少24，服务端模板等价仍未证明。Planner合同/事实/期间/操作边界通过，未执行搜索和后续模型，0完整研究run。DeepSeek官方当日部分中断事件影响V4.1 Flash，与首次繁忙及本次同请求成功相符，支持临时供应商故障判断，不冒称内部根因。

补齐独立诊断HTTP状态码归档，3项离线MockTransport门禁/超限/请求一致检查通过；冻结执行器/旧pending和56个原执行证据文件未改，旧USD0.0121152未知预留保留。累计2真实POST/1成功Planner；研究质量和B/C完整成本仍无结论，未进入生产接入。详见docs/implementation/financial-evidence-provider-retry-results-20261103.md（路径从仓库根计）。


## 2026-11-03 四案例真实B/C验收0/4通过，修正版等待独立批准

冻结续行包13a7110dc170b376282b30b0d0ed59ebb1664a594c016ddbf4c12b8e6d194ea9，4run完整分母均终止：Apple B/C及Microsoft C为UNBOUND_NUMBER；Microsoft B下一次请求24986离线tokens在发送前被拒绝。本轮9真实发送、全部HTTP200，0Reviewer、0reviewed、0可发布报告；峰价估算USD0.0339297。累计11发送，含旧未知预留与确认usage峰价估算共USD0.0478143。旧pending及失败不改，不据此进入正式接入。

独立wire/引用展开/186块出现与372语义格子出现通过，4真实SEC HTML的128独立块DOM/hash匹配；拒绝稿还发现毛利额误译为毛利率，模型JSON合规不能代替金融语义。详见docs/implementation/financial-evidence-bc-live-results-20261103.md（路径从仓库根计）。

离线候选修复精确占位符、B重复检索和无损表格元数据共享；旧数值/期间守卫未放宽。12份角色重建最大23005tokens、独立完整投影解码一致；新4个独立子进程mock及同源阅读导出通过，真实修正版发送0。已冻结待批准对象docs/implementation/financial-evidence-bc-corrected-paid-approval-20261103-r1.md，pack358166fce7b047660688819303ef04a64945aa9a04cfed454fad627d03c9e902，新独立scope最多13发送/USD0.2521857，累计边界不增加。未签live模板拒绝和第14次新增发送拒绝均验证。阶段5质量/成本仍未通过，阶段6未启动，无生产操作或即时健康核查。


## 2026-11-03 具体问题修复完毕，最终r3对象等待批准

按用户“先修复再批准”，本轮0真实模型调用/0付费发送。程序生成并严格校验三基础数值模板，拒绝额外numeric_fact和限制/冲突中的裸数字；B所有角色校验实际完整语料并拒绝重复取证；容量按raw offline+128≤24000独立于wire门检查，失败先归档exact wire且不预留/发送；有限毛利额标签歧义触发返修门禁。

补齐此前遗漏的真实报告导出阻断：新reading.acceptance.3按每次发送前快照核对模型所见原文/数值，绑定SDK wire/aliases、最终Analyst稿和Reviewer父稿/返修链，显示中文scope和单位/期间/脚注上下文；mock改标签不能冒充live。旧V2保存reading/HTML/MD/ZIP字节重建一致；旧reading3生产未动、未重测健康。

23项host测试通过；12角色重建最高raw23231/+128=23359；最终4独立子进程mock与四格式导出通过，另4组合成live-mode journal仅验证导出绑定（非真实模型）。此前21项测试中2个fixture ledger字段缺失错误、r2完整mock构造FROZEN_INPUT_MISMATCH均保留，r3正确分开基础和候选prompt版本且不放宽冻结校验。

最终待批准hash55b92f38c2e346f4981607c0d0cfe337261312ca5af41a3f148b9431fbd6a168，scope evidence-current-mda-bc-corrected-20261103-r3，新13发送/USD0.2521857，累计24/USD0.30不增加，旧未知预留不清账。r1/r2不再是当前批准请求。详见docs/implementation/financial-evidence-specific-fixes-20261103.md及financial-evidence-bc-fixed-paid-approval-20261103-r3.md（路径从仓库根计）。真实质量仍待付费验证；阶段5未通过、阶段6/7未启动，无生产操作。


## 2026-11-03 r3已执行，四案来源scope合同失败；离线修复不改旧结果

用户批准hash55b92f38c2e346f4981607c0d0cfe337261312ca5af41a3f148b9431fbd6a168后，r3四案各Planner/Analyst两发送、全部HTTP200，但均INVALID_UNKNOWN_SCOPE，0/4reviewed、0Reviewer、0报告。本批8真实发送，usage峰价估算USD0.0320223；累计19发送，确认估算USD0.0677214，加原未知预留USD0.0121152为USD0.0798366。原累计24/USD0.30不增加，剩余5次/USD0.2201634；旧pending和失败留存，不自动重跑。

核对发现待核实程度与来源scope混用，以及问题比较窗口与原文适用期间混用。独立新编译器由程序绑定来源、数值和期间，原文和解释正文保留；一般风险和纯前瞻说明分别保存并必须进入后续复核。4原HTML/334独立DOM见证校验通过，8项主机离线回归通过，四份真实草稿生成未复核候选；这不是金融准确率或旧run通过。

初版Reviewer包的Microsoft B为31026离线tokens，超过24000，完整四案可执行对象尚未成立，容量失败保留。继续处理重复元数据并准备仅复核旧稿的独立操作；任何新版本付费执行须另有明确批准，不能冒称完整同版本B/C通过。阶段5未通过，阶段6/7未启动；无生产/Go/DB/Docker操作和即时健康检查。详见docs/implementation/financial-evidence-r3-paid-results-20261103.md（仓库根相对路径）。


## 2026-11-03 真实旧稿重编译后的四次独立复核包已冻结，未执行付费

为避免重复Planner/Analyst费用，仅复核四份已取得的真实草稿。来源/期间程序编译，原数值与保留正文不改；一般风险和未来预期完整交Reviewer。期间元数据共享后，四Reviewer精确输入17837/7404/23576/6622tokens，各另留128，最大23704<24000；独立解码368块出现/741语义格子逐字段一致。

可审阅对象docs/implementation/financial-evidence-recompiled-review-paid-approval-20261103-r1.md，pack cbcb527088c87bd7fc5ac6de081094a38a3c295ee7d277212b22130e84d8db35，独立scope evidence-recompiled-draft-review-20261103-r1，最多4新发送/USD0.12；累计最多23发送/USD0.1998366（含旧未知预留），原24/USD0.30不增加。238个文件绑定，新模板未签、无live回执/目录/真实Reviewer，执行等待新批准。

最终4独立子进程模拟Reviewer及父稿/账本/回收检查通过，重复批次5锚点未变化；未批准live拒绝。5项生命周期测试通过：返修终态、错模型不按旧价结算并保留pending、启动前取消零发送、真实睡眠子进程超时回收、scope日志损坏独立未知终态。审查前revise误记reviewed、模型身份遗漏及scope损坏无终态均修正。初次TEMP权限失败、fixture计数缺失及异常名断言失败保留为失败说明，未扩权限或弱化预算。旧r3 0/4不改；新模拟不代表真实复核、端到端B/C或金融准确率。

新增真实发送仍仅本轮r3八次、累计十九次；新包真实发送零。不套用旧完整执行链阅读合同、不发布报告，阶段5未通过、阶段6/7未启动，无生产操作。当前独立证据索引docs/evidence/financial-evidence-recompiled-review-ready-20261103.json链接前序r3结果202文件索引，历史保留。


## 2026-11-03 Reviewer-only预算已批准，但外发披露授权被自动审批阻断

用户批准 cbcb527088c87bd7fc5ac6de081094a38a3c295ee7d277212b22130e84d8db35 的4次/USD0.12，已创建原包匹配的live预算批准回执；执行前核对官方价格/模型标识前提未变。升级执行命令在CreateProcess前被自动审批拒绝，理由为可信用户内容未明确授权向具体外部目的地 https://api.deepseek.com/chat/completions 披露草稿和证据。未绕过、未重试；密钥加载器/执行器未运行，新调用0、新费用预留0，累计仍19次/USD0.0798366含旧未知预留。

独立no-dispatch-audit确认live scope不存在、238冻结文件hash匹配、四父案日志头及INVALID_UNKNOWN_SCOPE终态未改。未独立抓包，不把scope不存在单独当成网络流量证明。已备具体外发内容和目的地说明docs/implementation/financial-evidence-recompiled-review-disclosure-20261103.md，待用户补充明确披露授权；包/版本/载荷/预算不改，无生产操作。


## 2026-11-03 具体外发授权后已启动复核；TLS及网络认证拦截导致0/4完成

用户已明确授权四冻结请求发往api.deepseek.com/chat/completions，4次/USD0.12，补存披露回执后成功启动相同cbcb5270包。Apple B持久准入1次后TLS hostname mismatch，0HTTP/0模型回复；其余3案因scope pending未获准入。四worker回收，无重试。新增预留USD0.0240258保持pending，不当作退款或已确认收费；新增确认usage/费用0。累计保守准入20次，历史确认峰价估算USD0.0677214加两笔未知预留累计USD0.1038624，原24次/USD0.30不增加，保守剩余USD0.1961376。

无密钥/载荷诊断：3系统解析地址及公开DNS所得另一地址均严格TLS主机名失败；实际公开证书subject/SAN为net.szu.edu.cn。微软连通性测试被302到私有认证网关，支持当前网络认证/拦截判断，未确认具体设备配置。未关闭校验、未登录或改DNS/代理；诊断不计作模型调用。需要先在本机完成网络认证或切换可用网络，再做无密钥TLS检查；终态scope不重启、不自动备付费重试。

独立审计238冻结文件及4旧父案日志头不变。旧“零派发”审计是更早时点，保留但不冒称当前状态。具体结果docs/implementation/financial-evidence-recompiled-review-tls-results-20261103.md，证据索引docs/evidence/financial-evidence-recompiled-review-tls-results-20261103.json。研究质量仍未通过；无正式报告，无生产/Go/DB/Docker操作及即时健康检查。


## 2026-11-14 移除用户访问口令入口

- 删除网页登录/退出控件及 `POST`、`DELETE /v1/sessions`，删除 Runtime 对 `FINRUN_USER_A_TOKEN`、`FINRUN_USER_B_TOKEN`、`FINRUN_ACCESS_TOKEN_ALIASES` 的读取和现役启动配置注入。`GET /v1/me` 自动建立或恢复固定 `local-a` 会话；过期、旧身份或缺少有效 CSRF Cookie 时自动轮换。其他 API 的会话、Origin/Host、CSRF 和 owner 查询保持。
- 回归覆盖自动会话只保存摘要、Cookie 政策、处理器重启后保留、过期/旧身份轮换、缺失 CSRF 修复、写操作 CSRF、其他 owner 记录不可见，以及登录接口和登录界面不存在。
- `./scripts/go.ps1 build ./...`、`./scripts/go.ps1 test ./...`、`./scripts/go.ps1 vet ./...` 全部通过；`node --check internal/runtimeapp/web/app.js` 与 `python -m py_compile scripts/stage7_services.py scripts/history_services.py` 通过。现役网页和启动配置的口令残留扫描无匹配。
- 本轮未启动 Docker、未连接真实 PostgreSQL、未进行真实浏览器验收、未部署或重启服务，未请求财务来源或调用模型。已有运行中的旧 Runtime 需重建镜像并重启后才会使用本次改动；不将主机测试冒称部署完成。

### 2026-11-14 实际启动验收补充

- S7 Runtime 镜像构建通过：`sha256:e6d2facb9ea4ad4de010937b3a1ec35820403f0a6db881fd5e37dcc8aed556b1`。复用原数据库和工件卷重启成功，证据 `artifacts/validation/s7-restart-20261114T075641Z.json`。Runtime、Data、PostgreSQL 三容器均实际运行，`GET /healthz` 返回 `ready:true`、`stage:S7`、`execution_backend:available`。
- 全新无 Cookie 客户端请求 `GET /v1/me` 返回 200、`local-a` 和两个会话 Cookie，随后 `GET /v1/runs?limit=1` 返回 200。真实 Chrome 页面无 `login-view`、`access-token` 或退出按钮，研究主界面 `display:block`、标题为“财报研究”、顶部显示“本机工作区”。
- 独立无头 Chrome 截图已实际目检，页面直接展示研究表单、研究记录和既有虚构样例报告：`artifacts/validation/s7-no-login-20261114T0758Z.png`。CDP 截图超时不计为通过，替代截图成功；验收创建的后台 tab 已关闭。
- `start` 曾因上一轮未清理拒绝新建；首次 `restart` 因原 PG/Data 停止而失败。启动所属 PG/Data 并等待数据库就绪后，使用项目原 `restart` 流程成功，未删除卷。服务保留在 `http://127.0.0.1:8080` 供用户查看；未提交研究、未请求财务来源或调用模型。


## 2026-11-14 深度清理与history统一入口验收

- 用户明确选择深度清理、项目外归档后删除、统一 `history_services.py`。新 Runtime `630d531253e3…` 先在8081验证，再统一8080；S7容器清理且命名卷保留。`stage7_services.py` 因被history复用而保留为基础模块。
- 迁移318项：项目外归档12,949文件/2,219,680,829B，删除可再生成36,315文件/6,000,184,068B。迁移计划、逐项动作和独立核验均在 `E:\pythonproject\finrun-cleanup-archive-20261114`，核验0错误。Windows长路径、Go只读缓存及gopls占用均处理，未结束编辑器进程。
- 全量回归发现现役测试读取部分工件，共恢复24个目录；这些夹具保留在项目内并登记于 `active-test-fixtures.json`，不能按普通历史工件再次清理。恢复后Go build/test/vet全部通过。Python全量786项有1个既有依赖skip；唯一临时目录占用错误已处理，相关10项复跑通过，之前两个夹具错误的对应测试文件也已通过，无遗留业务测试失败。最终全量命令本身曾因该临时目录占用返回1，未将其冒称exit0。
- 统一8080由history三容器运行，health ready。真实CDP页面无登录控件、研究主界面display:block、显示“本机工作区”；无新研究或真实模型调用。无头Chrome未生成截图，故本次以CDP DOM而非截图作为页面证据。
- 现存数据问题：前15条history研究记录中13条因快照/报告工件缺失返回503。数据库引用在命名卷和项目外归档均找不到对应SHA256，不能无损恢复，未伪造或修改记录。该问题不属于页面免登录或构建测试通过范围，不能声称旧报告全部可读。未删除任何Docker命名卷。
- 最终项目约1.08GB，其中约796MB为现役测试夹具、247MB为Go工具链；已删除新生成Go/Python缓存，后续Go构建需联网恢复模块。规划与审计文件已移到项目外归档。


