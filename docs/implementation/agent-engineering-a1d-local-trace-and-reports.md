# A1d：本地执行追踪与报告适配

交付日期：2026-10-23，Asia/Shanghai。第5步完成，默认启用和固定镜像完整验收继续按原计划执行。

## 变更

`GetHistoryResearch` 在已有归属校验后，向 `data.trace` 加入 `research-trace.1.0` 摘要。只查询同一 deployment、owner、run 的操作及 `operation_history`；按开始时间排序，最多显示128项并明确 truncated。历史重试记录独立显示，数据库证据不改写。尚无报告、执行失败或结果未知的任务也可查看摘要。

摘要包含已固定版本、冻结快照引用、Go发送预留数、累计活动时间、修正发送数；逐操作显示固定步骤名称、attempt、类型、状态、退出确认、起止时间、结束耗时及输入/输出hash。模型用量只读取非负整数 prompt/completion/total tokens，缺失时显示未返回，不能当成0或账单。审查只投影 pass/revise/stop、问题数及有限code/action/target；节点校验拒绝和摘要不可读明确展示。不返回原始提示词、模型消息、隐藏推理、sandbox stdout、物理容器信息、任意provider字段或凭证；不连接云追踪。

摘要为普通只读轮询结果，任务与操作读取不是同一事务；运行中的两部分可能短暂处于相邻时点，下次刷新收敛。操作duration是该操作的墙钟耗时；累计活动时间与6次/600秒预算仍由原Go账本裁决。

报告读取兼容 `history-report.1.0` 与 `.2.0`。v2另外核对所属run、快照hash、workflow/prompt pins；只有已经发布的报告可下载。发布字段仍在读取副本上叠加，旧JSON/Markdown不可变工件不重写。

v2候选新增 `research-presentation.1.0` 展示版本及基础提示词/schema hash、工具/协议版本。Markdown完整列出研究问题、所选期间/工具理由、审查说明、获准事实/解释/待核实问题、原币证据、逐期20项 M2/TTM、四条旧规则、版本与工件引用。数值仍由固定程序填入，不让Writer重写。基础prompt manifest不冒充修正请求全文；实际请求hash在Go操作记录。

网页按新版布局展示获准内容，事实可展开证据；工具范围与执行记录折叠展示。缺失证据显示unknown，不自动补值。旧报告仍使用旧观察列表。所有报告文字用DOM textContent；未获批准的引用不呈现。轮询保留追踪的展开状态；检查点返回还核对当前所选run，防止切换记录后显示旧结果。

## 验证

- Python：`artifacts/validation/agent-a1d-20261023T024204Z-e0b8b2/manifest.json`，152项通过，0失败/错误/跳过。扩展现有完整图测试，校验展示版本、四角色提示词manifest和Markdown必要章节。A0旧Python/草案hash无变化；全部本地mock，无真实模型或来源请求。
- Go最终全包：`artifacts/validation/agent-a1d-go-20261023T024922Z-e60d22/result.json`，build/vet/test均exit0。测试日志中的真实PG/Docker依赖跳过单独统计，不能宣称此命令执行了这些集成。
- 真实临时PostgreSQL：`artifacts/validation/i1-history-pg-20261023T024836Z-daace1/manifest.json`，118项通过，0失败/跳过；自建PG容器删除，源码检查期间不变。新增追踪用例核验operation_history投影和跨owner拒绝；纯函数用例验证字段白名单、Token过滤与v2报告绑定。未执行正式业务数据库迁移或新模型派发。
- 离线浏览器：`artifacts/validation/agent-a1d-browser-20261023T024829454Z-f3fda1/manifest.json`，6个场景通过、控制台错误0、外部请求0。运行实际网页JS/CSS，使用真实本地mock图生成的明确合成报告；追踪行是显式合成fixture。覆盖v2证据/规则/12期表格、未批准内容省略、批准文字安全渲染、390px无页面横向溢出、旧报告unknown显示、失败无报告追踪。桌面/手机/旧报告/失败追踪4张截图保留，并实际查看桌面与手机截图。不是已部署网页或真实API端到端验收。

## 中间记录

初始真实PG追踪测试夹具从sample改为history时遗漏source_mode=online，被数据库约束拒绝，修正夹具后通过，未放宽约束。初始浏览器测试对已经展开且被保留的details再次点击，导致测试误关详情；改为明确设open。中间一次修改脚本遗漏UTF-8参数导致GBK解码失败，文件未改，失败运行保留。一次rg路径通配符和不存在py脚本读取改用实际cjs路径，无业务影响。所有失败/中间证据不覆盖。

没有构建/部署新镜像、修改运行服务开关、依赖、正式报告或监测基准。新图仍默认关闭；第6步需固定Linux镜像、真实PG LangGraph检查点和禁网Worker/工具的完整mock验收，再准备具体真实模型载荷及预算供确认。第8步才最终默认接入研究与监测。引用与结构验证仍不等于自然语言语义已全部验证。
