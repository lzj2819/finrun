# 读者报告2.8真实验收及发布执行账本

2026-10-26：用户授权上线与真实模型试跑。主代理固定本轮独立scope agent-a28-reader-live-20261026，CN/HK/US各1run、最多3run/18预留，单run6发送/600活动秒；失败计数，未知不重发。旧scope余额不复用。

先备份源码及本次完整私有配置至.cache/reader-live-release-before-20261026T024256Z。Go验收/生产批准分离，Python14显式live_approval仅作受信Go配置传递标记，不当作外部身份凭据。当前未发真实请求，等待离线前置验证及主代理第一审查。原2.7冻结源不改，新28独立脚本与scope。


门控具体合同：仅protocol14新增可选live_approval，mock必须省略；live仅允许agent-a28-reader-live-20261026或research28-production。Worker按protocol/mode/标记闭合白名单，Python在创建DeepSeekModel/PG连接前拒绝缺失或不匹配；Go先按HistoryLiveValidation选择验收或生产分支，生产旗标不能绕过验收精确approval ref，验收分支在启动Worker前持久ReserveResearch28ValidationRun。此标记是受信Runtime传入的配置，不是可给外部用户使用的认证token。旧protocol1–13不允许该字段。

原服务恢复：Hidden启动Docker后原容器未自动运行。先恢复原PG、零队列/订阅/未完成检查及schema10再恢复原data/runtime；原2.7 live独立后验pass：docs/evidence/agent-a27-post-cutover-20261026T024423Z-968852.json。未改变当前默认。

离线准备失败保留：首轮prepare在Planner修复示例遇repair_context=None，次轮错误添加只有source_model_ref的不完整context；已改无受控context时仅传原反馈，最终21份含三市场合法Reviewer语义返修载荷生成通过。首轮PG Go exit0且源hash未变，但新跨语言fixture测试未显式开启被checker判fail，不能计通过；下一轮将指向本次新建实际Python产物，保持保护测试执行。

切换计划：最终audit通过且获主代理上线指令后执行cutover_research28.py，要求当前2.7 live身份/旧报告/空队列，备份完整本次original配置与pg_dump，保留旧runtime容器及卷；新runtime仅切28/default生产批准，继续保留27 flags供旧pins。失败立即停止新容器、断开网络alias、恢复本次original完整配置/旧容器并启动，其model_mode仍live。独立check_research28_post_cutover.py再次核对健康/flags/schema/身份/旧报告/卷与空队列，无付费后验run。


第一门准备完成：最终Agent e1d2cdb6…仅Planner提示词补已批准的两个goal与profile复制要求，Runtime12457ca0…不变。新21载荷最大154213B；全部400实施文件hash绑定在新scope批准记录。最终Go测试事件{'pass': 222, 'skip': 116}；隔离PG{'pass': 195, 'skip': 18}；完整旧镜像Linux242+26+42零skip，最终新镜像42阅读/门控与完整五场景E2E通过。原34冻结文件/44工件hash不变。首次PG未启用fixture导致判fail以及两次载荷准备失败均保留。docs/evidence/report-reader-pre-live-review-20261026.json为第一门索引，尚未真实调用或默认上线。


### Gate1实际尝试失败与必要离线修复
唯一执行agent-a28-reader-live-20261026后，CN/HK/US三个run均在r_planner_1的model_begin被RESEARCH_LIVE_APPROVAL_REQUIRED拒绝，3run/0供应商发送/0tokens，全部无报告；原账本停止保留，无重跑/退款/重置。原manifest：artifacts/validation/agent-a28-reader-live-20261026T030255Z-7ebe4a/manifest.json；只读audit：offline-audit-20261026T030413Z-923930.json，all_three_reports_verified=false。生产继续原2.7 live，未切换。

根因是internal/runtimeapp/agent.go的回调门控漏同步；Runtime启动和Python bootstrap已放行，model_begin仍无条件拒绝28live。42阅读/门控及原五E2E统一mock，只覆盖负live入口，没有覆盖获批live回调，因此离线未发现。本次实施漏检由实施代理负责。最小修复该一行条件复用research28LiveAllowed，财务/模型/Review语义未改。beginOperation只走原BeginStepOperation/BeginOperation，最终发送额度按已绑定的history_live_validation_runs.scope原子增加，没有另一处分派旧scope。

新增真实Go→固定Linux Worker live bootstrap→真实DeepSeekModel/SDK→测试专用httpx.MockTransport本地回复→实际控制回调/PG/审查/报告全链路，假key和固定URL强校验，stub不建外部socket。旧漏洞先复现FAIL030820Z-05c45f；修后031024Z-855b73已完成三节点3预留但测试Engine漏暴露ContainerList导致资源检查FAIL。测试wrapper改嵌入完整Docker client后，031205Z-426ffa验证原验收/恢复验收/生产获批三case各3预留并正式测试报告，未批准0预留，全4case/资源/清理通过。所有原失败轮保持，不将stub报告冒充真实供应商报告。

主代理授权仅准备闭合的新恢复scope agent-a28-reader-recovery-live-20261026，最多额外3run、各市场1个；总真实发送仍≤18，原scope0发送不复用余额，不将该故障恢复调度冒称用户另行数量授权。原批准、原失败产物/账本不改。当前新恢复真实调用仍暂停，待最终固定镜像/新21载荷/相关复验与gate1-recovery。


### 2026-10-26 第一真实尝试失败，恢复审查已准备
原scope三个run在Planner model_begin均被遗漏的无条件live拒绝阻断，3run/0发送/0tokens/无报告；原账本停止保留，原批准/失败证据未改，未上线。已修agent.go单处条件复用批准门控；原mock E2E未覆盖获批live路径的漏检已记录。新增真实Worker live bootstrap+真实DeepSeek SDK本地MockTransport全链路，原验收/闭合恢复/生产三获批case各3受控预留并正式测试报告，未批准0预留；4case及资源清理通过，零供应商网络请求。测试wrapper资源接口失败另轮保留后修复。
最终恢复Agent5887ad4e…、Runtime263a6eec…，Go223pass119skip、隔离PG197pass20opt-in skip、最终Linux阅读/门控42零skip及完整五E2E通过。新scope agent-a28-reader-recovery-live-20261026仅为本次授权内故障恢复准备，最多另3run/合计真实发送仍≤18，未执行真实恢复；原scope0发送不复用余额或重跑。审批和403实施hash/新21载荷/原失败精确hash均绑定，索引docs/evidence/report-reader-recovery-pre-live-review-20261026.json。当前原2.7 live服务保持，等待主代理gate1-recovery，后续上线仍需gate2。


### 2026-10-26 最终：仅CN真实报告成功，未上线
恢复scope CN4/HK2/US2，总8真实发送，169426prompt/9497completion/178923total tokens（非金额），CN正式reading2.0报告606 Markdown字符/2图，HK/US Planner工具不兼容后返修5组>4失败，三市场未通过。gate2不放行，未第三批、未生产新任务或来源，原2.7 live服务/身份A/旧报告/卷/schema10保持；032842Z-5eaf53独立后验通过。两个真实账本均停止保留，原3run0send不重跑。
冻结host audit受Pydantic字面schema差异阻断，改在同5887固定Linux镜像network=none运行同auditor成功，8原回复/程序信封/请求hash核清，CN JSON/MD/ZIP成员精确重建，all_three_reports_verified=false。CN同JS预览18930/PID29620按要求保留，桌面/390截图和下载核对通过。
仅离线补planner提示最多4工具组/兼容合并，原HK/US两稿仍拒绝；人工纠正+完整Mock合同可达但绝非真实成功，新prompt81bc8074…未打包上线/重试，原真实镜像/审批/失败产物保留。最终摘要implementation/report-reader-live-release-summary-20261026.md，最终补充索引docs/evidence/report-reader-live-release-final-20261026.json。
