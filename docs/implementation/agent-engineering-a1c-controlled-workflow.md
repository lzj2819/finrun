# A1c：标准版受控研究流程

交付日期：2026-10-23（Asia/Shanghai）。沿用 2026-10-22 执行计划第4步；没有新增业务决定或真实模型授权。

## 已实现

独立 `finrun-research-agent.2.0` / `research-nodes.2.0` 图：冻结快照→基础指标→Planner→选定固定工具→Analyst→Reviewer→Writer→候选报告。每个模型、工具、校验和候选步骤都先等待 Go permit；凭证只在临时 context，检查点不保存 permit token、模型密钥或客户端。

四角色通常消耗4次发送。任意角色无效输出共用最多2次修正额度；Reviewer revise 需同时预留 Analyst/Reviewer 重做和最后 Writer 的余量，通常共6次；审查 stop 或余量不足直接停止，不发布候选。Go 既有全局账本仍决定最多6次预留、600秒累计活动时间。未记录的模型结果不重发；已完成结果按账本复用；失败预留不退款。

新增 `research-effect.2.0` 外层固定协议和六个注册入口：四个任务工具 wrapper，以及节点校验和候选校验。外层单帧、2MiB输入/4MiB输出；内层保留 A1b `research-tool.2.0` 回执与实际冻结输入重算。工具名字、命令、镜像、network none、只读根目录和资源限制由 Go 注册，模型不能提供命令或镜像。

模型输出先保存 Go 工件，再由固定校验器解析。Go 接口只收节点/工具引用，从同一 run 的 completed/execution_exited 操作加载实际结果；核对节点角色、父节点版本、模型回执、完整工具回执和模型预留数，重新验证节点和工具后组装 `history-report.2.0` 候选。Writer 仅提供布局引用；数值由程序回填，文本经过 Markdown 转义。候选仍经既有 StageReport 与 Worker 退出/清理后的正式发布边界，Agent 不能自行标记正式报告。

报告携带计划、发现、审查、布局、证据、节点/工具/模型引用和原始逐期指标。基本 Markdown 供候选验收，第5步继续丰富报告适配与 trace/UI。四条规则、effective_hash、analysis_quality 来自原计算器；新增选中事实含 unknown 时报告 quality 为 partial，监测规则投影仍沿用原基础指标口径。

## 版本和启用边界

新增 protocol 6 Worker 启动与独立只读检查点 accessor，19个安全摘要字段保持；v2 步骤/阶段/工具引用各自白名单。protocol 4/旧图未改，旧任务按原 pins 恢复。

`FINRUN_RESEARCH_V2_ENABLED=1` 是后续隔离验收入口，默认关闭。仅影响尚未固定版本的手工研究；固定的旧/新任务都按自己的 workflow pins 选择，镜像、模型和其他 pins 仍需匹配。监测自动准入显式保留旧 Agent 版本，待第8步统一接入。当前没有设置运行服务的此变量，没有切换网页或监测默认入口。

后续启用前必须完成第6步固定 Linux 镜像、真实 PostgreSQL 检查点和真实禁网工具/Worker 的完整 mock 端到端验收；不能仅设置开关就宣称可上线。现阶段未重建/部署镜像。真实模型验收仍需提交具体载荷、目的地和总预算另行确认，不沿用此前历史数据验收额度。

## 验证依据

- Python 最终离线记录：`artifacts/validation/agent-a1c-20261023T021524Z-bc34be/manifest.json`，152项通过，0失败/错误/跳过。包含旧135项、新图12项（含12个暂停点子用例）及固定效应协议5项；运行实际 LangGraph/InMemorySaver、固定计算器和真实 Python CLI，模型与 Go port 为本地模拟。没有据此宣称真实PG检查点或真实模型语义验收。
- Go 全包：`artifacts/validation/agent-a1c-go-20261023T021606Z-0c5892/result.json`，build/vet/test exit均0；test日志164个pass事件、67个依赖skip事件（含子测试，不能与Python测试数简单相加）。真实PG另项运行，Docker探针未在此命令启用。固定入口、protocol6、检查点白名单与版本分流使用模拟 Engine 测试。
- 真实临时PostgreSQL：`artifacts/validation/i1-history-pg-20261023T021509Z-a5157f/manifest.json`，115项通过，0失败/跳过，运行 taskstore/taskapi/runtimeapp；源码检查期间不变，自建PG容器已删除。新增测试实际验证 v2 许可、已完成模型回执复用、未知结果不重发及第7次预留拒绝。没有模型或财务来源调用，也没有访问正式业务数据库。
- 原v1 Python、财务计算和A0草案 hash 对比保持。最终测试后仅修改 research models/tools 两个文件的过时说明文字；汇总证据单独列出此差异，不改旧 manifest。所有旧失败及中间通过证据保留。

## 调试记录与限制

早期图测试把整组放入旧25秒保护，触发超时；分组后暂停12边界单用例约26秒，图组采用45秒堆栈保护/55秒子进程上限。不是放宽业务600秒。Go主机httptest在沙箱报socket权限，允许本机回环后通过。

新增Go测试曾有夹具函数名拼写、工具timeout误填0，已修正；真实PG测试先遗漏旧Worker退出身份、再缺少HistoryStore初始化，分别保留失败证据后修正。Docker起初Linux Engine未运行，后台启动Docker Desktop后隔离PG验证通过；未重启/部署应用。不存在文件读取和Windows glob错误改用实际rg路径，无业务变更。

引用、哈希、数值和结构通过不能证明自然语言解释有充分证据，也不能证明不存在所有隐含假设；本轮 mock 只验证协议和控制行为。真实模型 Reviewer 与人工语义评测仍在后续验收范围。没有增加来源、公式、阈值、依赖、云追踪或模型发送。

下一步为第5步 A1d：本地 trace、步骤展示和新版报告适配；第6步完成固定镜像/真实PG检查点/禁网容器端到端，再准备真实模型审阅样例。
