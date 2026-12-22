# FinRun 当前实施状态

2026-12-22，公开仓库已移除 8 个旧 Go 测试对未发布报告的强制依赖。公开样本执行实际导出和拒绝错误数据的断言，本机仍保留真实归档回归。新增主机测试依赖清单、三组镜像依赖准备和离线示例步骤。见[公开仓库测试与首次启动](VALIDATION.md#公开仓库测试与首次启动)。

五个优先级均已通过用户验收。当前版本的功能与限制见下方五项，旧阶段记录按时间保留。[整体验收及复验范围](VALIDATION.md#五个优先级整体验收)

[第五优先级 · 公告原文核查与证据质量](implementation/disclosure-quality.md)于 2026-12-22 部署到本机 8080，已通过用户验收。14 份沪深三季报共 187 页，9 份有可定位的公司说明，12 段原因原文与 12 处金额行经过独立解析复核，5 份保留未答说明。样本中没有取得与两期财务数据同时勾稽的现金流量调节表。本轮未调用付费模型，8080 仍为 104 条历史任务。[完整验证记录](VALIDATION.md)

[第四优先级 · 深度研究与模型质量](implementation/deep-research-quality.md)已于 2026-12-22 部署到本机 8080，已通过用户验收。新版手动研究可选 4、5、7 次发送上限，复用相同冻结版本的兼容研究，补充滚动现金流、近期负债、利润归属的对照与证据。隔离环境用中国建筑已有快照实测 1 份真实模型研究，4 次发送、0 次修正、39,970 Token。另用四份模拟研究测试三市场和证据不足情形。结果仅说明已验证的样本，实际计费和经营原因未独立确认。升级前后 8080 均为 104 条任务。详见[验证记录](VALIDATION.md)。

[第三优先级优化](implementation/report-analysis-depth.md)已在本机 8080 部署并通过用户验收。基础速读与支持新版阅读的深度报告共用同期对照，补充收入与利润率拆分、盈亏转换、单季变化和现金流缺口。回放第二优先级的 50 只证券，40 份速读中 37 份可做同期比较。3 份模拟深度报告的同期表与速读一致。该轮未调用付费模型。

[第二优先级优化](implementation/market-source-reliability.md)已接入本机 8080。港股跨财年期间核实、SEC 大型公司资料的有界压缩读取、沪深行业识别和三表中文缺失说明已更新。复测原 39 只证券，32 份速读、7 份金融企业仅展示、0 项来源失败。加上对照共 50 只证券，其中 40 份速读、10 份仅展示。

[第一优先级优化](implementation/local-services-and-search.md)完成本地部署。增加 Windows 一键入口、服务状态检查、公告进程管理、镜像源码比对、证券目录和中英文公司搜索。8080 升级前后保留 104 条任务记录。未开启系统登录自启。

2026-12-15　[第五阶段部署与复核](implementation/phase5-acceptance-20261215.md)已更新本机 8080 和公告处理进程。隔离环境实测三市场 39 家，28 份速读、9 份仅展示、2 项来源失败。沪深 7 份 PDF 中 5 份有可定位引文，2 份保留证据不足。真实模型、跨期监测和人工阅读效果尚未验收。

2026-12-14　[第一阶段](implementation/workspace-phase1-20261214.md)与[第二阶段](implementation/financial-brief-phase2-20261214.md)已通过。[第三阶段](implementation/company-phase3-20261214.md)完成公司页、直接关注、历史版本与监测变化摘要。前三阶段已通过。[第四阶段](implementation/quick-phase4-20261214.md)已实现独立的零模型基础速读，完成本地回放和临时数据库验证，已获准进入[第五阶段](implementation/disclosure-phase5-20261214.md)。本轮实现 A 股同期公告摘录、调节表复核、营运资金筛查及三年同期对照，当日仅完成本地验证。[验收记录](VALIDATION.md)

2026-12-03 现金流原文核查加入了程序级原句校验、可比的合并现金流方向检查、脱敏故障跟踪和离线发布回放。报告分别显示公告可检索页、实读页和引用页。启用受信队列的 A 股报告可由宿主 Worker 准备对应巨潮原文，父报告可取回已有任务。中国建筑隔离真实任务以 3 次发送正式发布，实际报告因版式误拒未回答；最终 Worker 的断网回放恢复第 4 页部分回答。真实修正版、多案例语义及人工耗时仍待验证，现役功能默认关闭。详见[验证记录](VALIDATION.md)与[操作指南](implementation/cashflow-investigation-guide.md)。

2026-12-02 报告内现金流原文核查已实现。正式 3.2 / reading5 报告中的 R-03 可发起独立调查，按公司、报告期和主快照哈希绑定已准备的公告。专项报告提供原文摘录、页码或章节、部分回答和来源覆盖，网页、JSON、Markdown 和 ZIP 使用同一冻结证据。沪深、港股、美股通过隔离 Docker/PostgreSQL 模拟运行。中国建筑 2026 年三季报的实际财务底座、官方公告及带页码的专项模拟报告已验证。真实模型重试发出 4 次请求，在修订未变化时停止，真实报告发布及语义验收尚未通过。功能默认关闭，现有部署未切换。详见[操作指南](implementation/cashflow-investigation-guide.md)及[验证记录](VALIDATION.md)。

2026-11-16 P6-C冻结证据canary：独立 `finrun-investigation-agent.1.0` / `investigation-nodes.1.0` / `investigation-reading.1.0` / protocol15已实现，5发送/900秒，默认 `FINRUN_INVESTIGATION_ENABLED=0`，公共上传与监测接入均未开放。真实Docker/PostgreSQL Mock完成正常发布、暂停恢复、unknown新run重试、默认关闭0 operation及owner隔离；最终Worker `sha256:f49287c3…3e6d`，证据 `agent-a1-acceptance-20261116T121659Z-48628b`。现役2.8完成4发送/reading5真实兼容回归，证据 `agent-a1-acceptance-20261116T115343Z-6f1b9b`。最终Python865项中864通过、1既有依赖skip（483.282秒），Go test/build/vet与7个JS文件通过。未部署、未执行真实模型canary，P6-D未开始。详见[实施与验证](implementation/investigation-canary-results-20261116.md)与[ADR-0044](adr/0044-frozen-evidence-investigation-canary.md)。

2026-11-16 最终人工与三市场门槛：达到 `candidate_for_production_review`，未部署。实质accepted支持率4/4=100%，false-pass 0/2，有效发现3、有效问题4，US正确拒答1/1；CN OCR质量说明在发布前program_reject，HK问题Claim revise/reject，保留原草案。三市场/人工标注/用户任务/三方对照均完成，未新增模型调用进行恢复或评分。最终Python852项中851通过、1既有依赖skip，Go test/build/vet通过。调查Agent只进入生产接入评审，不替换当前生产链。详见[对照](implementation/investigation-comparison-20261115.md)与[ADR-0043](adr/0043-human-and-market-gates-for-production-review.md)。

2026-11-15 人工语义评价与用户任务：用户完成5 Claim+4问题标注和CN/HK任务，实质accepted支持率3/3=100%，有效发现1、有效问题2；但3条should_flag全部accept，false-pass=100%。两组任务证据ref均有效，用户自报错误5。已将source_scope/evidence_coverage加入Reviewer并复测：CN形成3条新Claim但尚未重新人工评审，HK Planner额外question_id_note被合同拒绝，未追加run。生产接入继续hold。最终Python848项中847通过、1既有依赖skip，Go test/build/vet通过。详见[用户评价](implementation/user-evaluation-results-20261115.md)与[ADR-0042](adr/0042-human-evidence-evaluation-gate.md)。

2026-11-15 前四项剩余整改：PDF原生布局段与语义合并、OCR逐块置信隔离完成；HK块数1630→63、CN 1024→41，CN另排除4个低置信块。CN生产准入根因是同hash直接来源与sdk_metadata冲突，已仅对sdk_metadata去重并部署Runtime 77ec0925…。CN/HK/US均有真实3.2/reading5报告（HK h_b1df58ce…、US h_e1d260f9…、CN h_918ba378…），各4次发送，JSON/Markdown/ZIP完整。CN/HK语义调查均形成实质原文Claim并写盘回放，初次证据已足够、补查未触发，不宣称补查增量。最终Python847项中846通过、1既有依赖skip，Go test/build/vet通过。人工语义/用户研究和调查Agent生产接入按顺序暂缓。详见[整改结果](implementation/four-remaining-fixes-results-20261115.md)与[ADR-0041](adr/0041-semantic-evidence-and-source-deduplication.md)。

2026-11-15 后续整改：腾讯新版生产E2E通过，run `h_b1df58ce1da38d761c72efa3f9fd51e0` live4/7、3.2/reading5、6图ZIP，旧TTM/YTD错误未再出现，累计差额366.92期间正确，旧件未改；初次gate误报已修正并保留。CN/HK PDF原文实验支持页码块、中文bigram/英文BM25和OCR标记；CN真实4次settled但无补查，HK两次共6次settled，补查新增3个碎片块但终稿未使用，未证明有效增量。连续补查、英文归属和跨进程ledger hash缺陷已修复，v3零发送后停止。最终Python844项中843通过、1既有依赖skip，Go test/build/vet通过。人工语义/用户研究按用户要求暂缓，调查Agent不接生产。详见[腾讯验收](implementation/tencent-live-acceptance-20261115.md)、[方法调研](implementation/agent-method-research-20261115.md)、[CN/HK记录](implementation/bilingual-investigation-20261115.md)与[ADR-0040](adr/0040-bounded-bilingual-corrective-retrieval.md)。

2026-11-15 US Apple真实调查先导：用户批准后使用既有两期公开SEC冻结公告，deepseek-flash仅发往api.deepseek.com；实际2次settled、0 unknown、0重试，未使用剩余run。Planner提出2题，Analyst因初次证据不覆盖整体问题输出unresolved，未补查，accepted Claim=0；排序JSON写盘回放一致，live export/score仍hold。执行器曾在报告保存后因async嵌套回放报RuntimeError且误记0发送，原工件保留，修复后recovery确认真实2发送，恢复新增调用0。最终Python837项中836通过、1既有依赖skip，Go test/build/vet通过；秘密扫描无匹配。CN/HK、完整对照、人工标注、用户任务及生产接入未执行。详见[M5真实先导](implementation/m5-investigation-live-20261115.md)。

2026-11-15 M5离线对照评测门：新增M4工件写盘回放/hash/引用/预算核验、含reject/revise的人工标注表、补查新增实读证据识别、false-pass与默认hold决策。实际五例导出14个标注目标；补查演示为no_new_read_evidence，不计有效增量；空标注scorecard为hold，缺少live、人工标注、CN/HK/US、对照和用户任务等八类证据。M5定向9/9、M4+M5联合27/27；最终Python837项中836通过、1既有依赖skip，Go test/build/vet通过。真实模型、用户研究、生产切换未执行。详见[M5结果](implementation/m5-investigation-evaluation-results-20261115.md)与[ADR-0039](adr/0039-investigation-value-evaluation-gate.md)。

2026-11-15 M4调查型Agent离线垂直切片：独立 Planner→主/反证检索→Analyst一次补查→程序Claim校验→Reviewer/一次修正复审→hash回放，最多5次节点发送；复用现有解析与1–2文档检索，显式offline_mock边界。定向18/18，五例Synthetic Co演示均通过Schema并在排序JSON写盘重读后逐字段回放；最终证据 `artifacts/validation/m4-investigation-20261115T022753Z`。M5实测曾发现旧014305工件仅在内存回放、磁盘hash失败，已通过规范化请求JSON修复并保留旧件。最新Python837项中836通过、1既有依赖skip，Go test/build/vet通过。首轮旧approval包因检索源码pin变化而正确拒绝，未改旧包或放宽校验。原型未接生产；真实模型、新研究均未执行。详见[M4记录](implementation/m4-investigation-results-20261115.md)与[ADR-0038](adr/0038-bounded-offline-investigation.md)。

2026-11-15 M3工作台：研究首页 `#/research` 与全宽报告 `#/research/<run_id>` 分离；报告头部提供真实下载/信息/运行记录，证据抽屉支持关闭/Escape/焦点返回，终态停止全量轮询。采用framed-sheet与自托管IBM Plex字体，中文质量标签、对比度/手机布局完成。实际浏览器流程通过；首页/报告三宽度inspector均0 FAIL/0 WARN。Python805项1skip其余通过，Go test/build/vet/JS通过。新镜像部署8080，无新研究或真实模型。详见[M3记录](implementation/m3-workbench-20261114.md)与[ADR-0037](adr/0037-workbench-routes-evidence-drawer.md)。

2026-11-14 M2论证式报告与图表（reading5）：新增主旨、关键发现含义/边界、同源KPI表、三主题章节和omitted_claims去重账本；逐期比较进入历史附录。field_evidence连接全序列图点与source_registry，6类图均带point hash/来源状态/同源表格；柱图零基线、趋势非零轴明示、缺失不连线。定向9/9、最终Python805项1skip其余通过，Go测试/build/vet和跨语言导出通过。桌面/移动/生产阅读器整页已实际渲染查看；新镜像部署8080，旧报告200。未提交研究或调用真实模型，reading5 live未验收。详见[M2记录](implementation/m2-report-charts-20261114.md)与[ADR-0036](adr/0036-argument-led-reading-charts.md)。

2026-11-14 M1统一Claim与证据对象（reading4）：新分析快照新增按内容SHA256索引的公开source_registry，连接fact→source_ref→provider/公共URL/时间/hash，不含body或headers。reading4增加claim类型、fact绑定、来源状态及证据manifest；新任务默认4.0，旧1/2/3不变。reading4定向7/7、相关Python56/56、全量Python796项1skip其余通过，Go测试/build/vet及跨语言Markdown/ZIP通过。新Runtime/Agent已部署8080，旧报告200且历史警告保留。未提交研究或调用真实模型，reading4 live未验收。详见[M1记录](implementation/m1-claim-evidence-20261114.md)与[ADR-0035](adr/0035-typed-claims-source-evidence.md)。

2026-11-14 M0报告正确性止损（era 3.2）：实际 Tencent 3.1报告暴露 TTM/YTD 差额混用，旧合同离线复现接受该文本。新 Interpreter 使用 `research-interpret-selection.2`：模型仅选择程序 relation ID，statement绑定、observation、数值与Decimal比较方向由程序拥有；旧 `.1` 独立回放且网页显示历史复核警告，不改写旧工件。部署时发现当前prompt常量误绑旧run，已改为使用冻结pin并增加3.1/3.2回归。Python全量789项1skip其余通过，Go测试/build/vet通过；新Runtime/Agent镜像已在本机8080运行，旧报告详情200。未提交研究或调用真实模型，3.2 live未验收。详见[M0实施记录](implementation/m0-interpreter-numeric-safety-20261114.md)与[ADR-0034](adr/0034-program-owned-interpretation-relations.md)。

2026-11-08 解读层（附J 不可枚举+可验证象限，era 3.1）：新增第四工作流角色 **interpreter**（审查通过后恰好 1 次发送，上限 6→7）——每条解读必须引用 ≥2 条获准结论（程序验证）、observation 禁断言因果措辞（封闭标记表拒收）、因果解释只进 hypothesis 字段（渲染固定前缀"假设（待核实）"）；阅读树第五节"**解读（模型生成，非结论）**"（policy 3.2），解读 claim 复用事实锚点机制可跳转证据；dispatch 防篡改与公平性审查同构，编译文档可无模型重校验。基础设施：v13 迁移（预算 CHECK 与 live-validation 预算 18→21）、Go binding/accept/checkpoint/trace 泛化、旧纪元报告无解读照常重放。详见[实施记录](implementation/interpretation-layer-20261108.md)与 [ADR-0033](adr/0033-interpretation-layer.md)。

2026-11-08 对照层 + 本地栈数据修复：阅读投影新增**「对照与位置」**节（reading-policy.3.1）——时点比率与 TTM 家族的跨期位置纯程序计算（整数排名、Decimal 管线、只述位置不推断、≥3期才生成、空结论引用），三端零渲染改动，schema sections 3→4；三市场 12 期归档实测各生成 5-6 条（如"资产负债率71.95%，12个报告日中列第11高，区间71.30%–84.40%"）。**研究链本地栈修复并全程跑通**：根因是栈内 finrun-data:s6 旧镜像的 kind 白名单无 history 操作（422 准入拒绝，124 字节 history_admission_rejected 工件定位）＋restart 不重建 data 容器；用缓存 wheels 离线重建 history 数据镜像后，CN·600519 真实任务 succeeded（3 次真实模型发送，**公平性审查首次在容器栈内 live 运行**，prompt=3.0）。详见[实施记录](implementation/position-layer-20261108.md)与 [ADR-0032](adr/0032-position-layer.md)。

2026-11-08 公平性审查合同（附J 方向 1，era 3.0）：Reviewer 模型面向层整体换新——请求缩为公平性视图（每问题已选/可加合法选项＋覆盖证明，**124–129KB → 16KB，-87%**）、响应缩为封闭 `research-review-fairness.1`（每问题 accept/add_option 二值）；七项机械检查由程序合成进**零改动**的 `research-review.2.8` 编译形状（报告/修订环/Go/回放全复用），合成结果强制过旧版完整准入作安全网。**live 前后对照（同一注入缺陷、同一模型）**：旧语法 3/3 false_pass（每市场 ~2280 tokens 全 accept）→ 公平性语法 **3/3 精确加回被删选项（false_pass_rate 0.0，每市场 187 tokens）**。附带修复 checkpoint.go 的 research28 prompt 模式遗漏（附G 升 2.9 时未放宽，2.9 纪元检查点会被拒）。详见[实施记录](implementation/fairness-review-20261108.md)与 [ADR-0031](adr/0031-fairness-review-contract.md)。

2026-11-08 Agent 增强（附J后续）：方向 3（agent 进数据接入）首落地——封闭提议合同＋确定性执行器/程序裁判（`finrun_data.source_mapping`，身份/期间/币种/精度检查全部程序拥有，提议无任何关闭开关）＋有界上下文提议器（≤2 发送）＋propose/verify/confirm 三段 CLI（confirm 即人工门控，确认文档不接运行时路径）；14 项离线测试（含"提议无法削弱检查"纪律四例）。selection_bias 探针 live 判定执行（3 发送）：**三市场全部 false_pass、false_pass_rate=1.0**——方向 1"当前审查无区分度"立项门控实证已满足，公平性审查改造待评审立项。详见[实施记录](implementation/agent-onboarding-20261108.md)与 [ADR-0030](adr/0030-agent-onboarding-proposal-and-bias-probe.md)。

2026-11-07 Agent 价值定位（附J落地）：消融实验执行并固化为回归测试——"无模型规则"（最小历史窗口＋全选合法选项＋受限即核实）经真实编译器与三市场 live 结论对比：**8/8 题选项集一致、27/27 条结论语义逐字段一致**，不可替代率结论层为 0；决策自由度全部 n/n、纠错贡献 0——附J"合规选择器"诊断实测成立。价值指标进 CI（合同改动若改变可复现性即报警）；四个增强方向按文档门控不实施。详见[实施记录](implementation/agent-value-ablation-20261107.md)与 [ADR-0029](adr/0029-agent-value-ablation-baseline.md)。

2026-11-07 阅读投影（附I落地）：`reader_v3.html()` 身份澄清（文档前提修正：它是跨格式测试甲骨文而非死代码，写死"仅测试导出"）；Markdown 哈希绑定（报告记录 `markdown_sha256`，Go 下载路径改字节校验不再重渲染，旧报告保留回退，三处 parent-哈希点同步排除字段）；跨语言一致性测试默认执行（三市场归档产物）；三端 canonical 向量 12 类（Python/Go/node 全过）＋ Python 构建时无浮点断言（Go 隐式拦截显性化）；1.0/2.0 标注只读。详见[实施记录](implementation/reading-projection-20261107.md)与 [ADR-0028](adr/0028-reading-projection-hash-binding.md)。

2026-11-06 Agent 链审查（附H落地）：四个审查计数进 trace（attempts/objections/repair_rounds/grounding_rejections）；校准脚手架（`agent_review_calibration.py` 导出 140 目标工作表＋false_pass_rate 计算，人工标注按用户指示暂缓）；`selection_bias` 注入探针（三市场各一例，缺陷可表达性证明，live 判定待批准）；`reviewer_model` 审查分档（`FINRUN_REVIEWER_MODEL` 可选，打破同模型生成+审查循环，缺省零变化）；`RESEARCH_REVIEW_STOPPED` 异议投影为 `review_blocked` 事件（stop 语义与不发布不变）。详见[实施记录](implementation/agent-review-chain-20261106.md)与 [ADR-0027](adr/0027-review-chain-counters-calibration-tier.md)。

2026-11-06 Agent 链中段（附G落地）：报告 `versions` 新增 `metrics` 引擎版本（首个非 Docker 全链路报告构建测试覆盖）；质量信号工具与构建日志（每市场 blocked 占比/每主题 analysed 比例/谓词种类/同头句——实测 US 37% blocked 复现附G）；请求字节按节点分组 p95（planner 11.8%/analyst 9.5%/reviewer 24.8%）；instant 时点公式文本修复随 `research-nodes.2.9`/`research-presentation.2.9` 版本升级落地（Go 常量同步），附F 回放资产纪元化——同纪元全量字节钉住、跨纪元自动降级＋模型选择重绑重建，报告合同每纪元有覆盖。详见[实施记录](implementation/agent-mid-chain-20261106.md)与 [ADR-0026](adr/0026-agent-mid-chain-quality-signals.md)。

2026-11-06 Agent 链（附F落地）：2026-10-26 三市场 live 产物固化为 2.8 回归样例（`research-2.8-live-regressions.json` + 回放测试：编译往返一致、四类钉住哈希一致、planner/analyst 请求重建 gate 哈希与线上字节逐一致、工具结果重算）；发送字节与 accept 结算观测（工作流日志 + `agent_send_metrics.py`，实测 p95=125K/24.8% 上限）；`MAX_STATEMENTS=192` 容量回归（最坏 49.8% 上限）；2.8 图拓扑自动生成并测试锁定；profile 改版本注册表（输出逐字节不变）。Python 全量回归通过；Go 零改动。详见[实施记录](implementation/agent-chain-followup-20261106.md)与 [ADR-0025](adr/0025-agent-chain-live-replay-and-observation.md)。

2026-11-05 隔离层加固（附E落地）：主 Store 配额（共享锁/reserve 机制下沉，`FINRUN_ARTIFACTS_QUOTA_BYTES` 默认 2 GiB，`/v1/storage` 与网页警告双仓化）；本地模型网关 + per-run token（`FINRUN_MODEL_GATEWAY=1` 默认关闭：真实 Key 只留 Runtime，bootstrap 携带随结算撤销的 token 与可选网关 URL，模型名钉扎+体量上限+体不落日志；Python 双单点注入，11 个链入口零改动）；工具输出字节数与 GC 耗时测量（P2 先测量）；BitLocker 为运维待办（需管理员确认）。Go/Python 全量回归通过。详见[实施记录](implementation/isolation-hardening-20261105.md)与 [ADR-0024](adr/0024-isolation-hardening-quota-gateway.md)。

2026-11-04 Runtime 五项代价修复（附D落地）：未知模型结果阻塞的 interrupted 任务可通过冻结重试出口（`unknown_model_acknowledged` 事件+UI 知情确认）；`attempt_usage` 追加式账本（btree_gist 防重叠）+ 启动/每日对账（漂移阻断恢复）；预算按管线 profile（view 2min/check 5min/research 15min，CHECK 范围化，执行超时用实际预算）；Docker 不可达降级（HTTP 保留、后台重连、`/healthz` execution_backend）；暂停 ETA（`control_requested_at`）与显式强制停止（`forced_stop_at`→failed/USER_FORCED_STOP，模型结果留未知）。迁移 v12；Go 全量（真实 PG）与 Python 725 项通过。详见[实施记录](implementation/runtime-hardening-20261104.md)与 [ADR-0023](adr/0023-runtime-hardening-budget-ledger-degradation.md)。

2026-11-04 Runtime 状态机（附C落地）：运行生命周期收编为 18 边转换表＋`requireTransition` 纯 gate，7 个状态写入点全部过表；`checkpoint_ready` 结构性冻结（仅 legacy 合同可落，API 派生 `display_status=checkpoint_saved`）；`taskapi.Run` 新增 `allowed_actions/retryable/display_status` 能力投影，两处 UI 改为按能力渲染；状态图由表自动生成并测试锁定（`docs/design/run-state-machine.md`）。Go 全套（含真实 PG 81s）通过；Phase 3/4（迁旧行+CHECK 移除）待旧 S3 模式退役确认后另轮执行。详见[实施记录](implementation/runtime-state-machine-20261104.md)与 [ADR-0022](adr/0022-run-state-machine-and-capabilities.md)。

2026-11-04 数据层优化（附B落地）：孤儿 GC+配额指标（`/v1/storage`+网页警告）、监测版本双指纹 `signal_hash`（迁移 v11，实现细节不再触发业务版本/分析，`data_revision_no_signal` 事件）、发布判定抽 `DecideRulePublication` 纯函数+表驱动、工件 zstd 压缩（哈希仍按未压缩字节）、Rapid 状态机（100 随机序列×6 不变量）、Go/Python 共享黄金样例与跨语言一致性、`MONITOR_STALE` 对账。Go 全套（含真实 PG）与 Python 725 项全过；未运行 Docker/浏览器/真实来源/真实模型。详见[实施记录](implementation/data-layer-evolution-20261104.md)与 [ADR-0021](adr/0021-signal-fingerprint-dual-hash.md)。

2026-11-04 数据层后续：修复旧冻结回执序列化兼容和共享测试 schema 注册；A 股来源补充受控漂移测试，网页历史查询展示从已验证冻结输入重算的资产负债表核对。未写入旧回执、未接监测；官方接口试用/许可与线上验证仍待取得。详情见[后续实施记录](implementation/data-layer-followup-20261104.md)。

2026-11-04 数据层 P0：新 A 股历史取数允许未知行业，在版本化、可重放的 Python/Go 资格策略下仅展示；旧合同保持原策略。独立 CLI 新增保守的资产负债表质量检查工件。真实来源及产品全链路质量工件尚未验证或接入，官方替代源尚无可核验授权接口。详见 [实施记录](implementation/data-layer-p0-results-20261104.md)。

> 2026-10-21 最新范围调整：新多市场历史数据成为默认完整 Agent 输入；旧入口转为归档，未移除真实证券旧订阅按新数据重建基准并保留启停。此前 K1 双入口为历史决定，当前以 [主流程统一记录](implementation/history-primary-integration.md) 为准。原阶段证据保留。

2026-10-20接入轮 I0：已完成交接阅读与源码静态核查。用户确认范围 C（网页查看、指标、Agent报告、监测），三市场非金融接报告、金融股先只展示。关键设计待逐阶段确认，产品接入尚未实施；见 [源码核查与未决项](implementation/history-integration-audit.md)。本轮未运行测试或外部服务，历史验证声明保持原范围。

更新时间：2026-10-20｜当前：S0～S7项目基线已完成。18项AC按台账列明的本机/受控/真实来源范围验收；生产性能、Kubernetes/MicroVM及未纳入首版的扩展不在完成声明中。

## 当前重构工作

2026-10-20已准备下一对话的[数据接入交接文档](implementation/history-integration-handoff.md)与[启动提示词](implementation/history-integration-prompt.md)：列出旧快照与新历史合同差异、I0～I5建议顺序、待确认范围及验收方法。仅交接准备完成，产品接入尚未实施；新对话先确认数据展示/指标报告/监测的交付范围。

2026-10-16开始R0～R6逐组件重构。R0静态架构审查已完成，优先发现稳定部署/配置与文档漂移问题；R1及后续组件实现尚未开始。工程与金融业务两方面均提升，详见[审查与重构路线](refactor/ARCHITECTURE_REVIEW.md)。S0～S7为保留的验收基线，不代表生产工程成熟。

2026-10-20用户调整顺序，先处理数据组件。D0[数据链路审查](refactor/DATA_PIPELINE_REVIEW.md)完成后，用户逐项确认本轮只做数据获取/标准化/缓存/验证，并扩到沪深金融、港股、美股。独立数据层已交付：AKShare/EdgarTools直接复用、17字段、12展示期/最多20期、原币、24小时缓存、强制刷新/显式旧版本、SDK进程退出及数据服务新入口。D3指标和D4网页/Agent/监测接入按用户要求留后续；旧研究路径不冒充已支持新市场。原R1部署问题仍保留。

验证：7个直接SDK例子、8证券完整数据入口（4沪深、2港股、2美股）及原始响应重放/JSON schema通过；3例真实本地TCP缓存/鉴权/ACK通过；一份银行正式PDF8金额抽样一致。完整主机Python192项中191通过、1项缺PostgreSQL saver明确跳过；未运行新Docker镜像、未新增真实模型验证。详见[使用与范围](implementation/history-data.md)、[独立证据](evidence/d1-history-20261020.json)。

## S7最终交付

- 已实现failed任务的冻结版本关联重试：新run/图线程与独立预算，公开retry_of；原两期数值/口径不变，仅重绑定新snapshot身份，不重新联网取最新、不复制模型结果/候选/检查点。冻结前失败只提供重新查询最新。owner、CSRF/Origin、幂等、单活动child与满队列、旧执行确认均由服务端处理。
- [设计](implementation/s7-design.md)、[ADR-0009](adr/0009-frozen-retry-new-run.md)、[部署](implementation/s7-deploy.md)、[验收](implementation/s7-validation.md)、[独立证据](evidence/s7-20261016.json)可查；演示与求职材料见[演示说明](DEMO.md)、[简历](RESUME.md)、[复盘](RETROSPECTIVE.md)。
- 最终主机回归172/173 Python通过、1精确主机依赖skip；121 Go顶层通过、52真实PG、vet通过，独立Docker探针1skip。正式Python Agent/数据/工具源与S6完全相同，按相同内容镜像复用Linux Agent33/数据81项实际执行证据，零skip。
- 独立临时PostgreSQL真实v5→v6及重复迁移验证通过，旧paused状态、2次已用模型预算和123456微秒时间保留；临时容器清理。
- 实际Docker5案例33检查通过：冻结输入新run重试、模型替身运行中暂停、固定工具运行中暂停、来源样例配置改变后原快照恢复、正式发布后kill/重启唯一报告，以及实际1active+20queued/溢出拒绝/排队取消不创建Worker。长实验真实墙钟602.05秒、active记账601.08秒，含看门狗触发后的退出收尾；没有修改数据库时间或预算。
- 实际浏览器14检查通过，区分冻结重试/查询最新、显示新预算、创建关联任务并在排队时取消、刷新会话、无快照无重试按钮、CSRF/输入/归属拒绝及桌面/移动布局。浏览器child的真实DB attempt数0、模型发送0；S7实验全部mock/外部模型发送0，不追认为供应商或真实财报新增验证。
- 最终6项秘密边界通过，966929字节检查点和本机配置未含模型Key，示例密钥为空；正式Agent/工具/live恢复。3个常驻服务确认退出并移除，数据库/工件两个卷保留；S4/S5原raw各45及S6原raw148与索引均保持不变。
- S7失败与修复原样保留，最终当前源码/镜像/原始附件hash和文档检查另见s7-delivery-check。公开冻结重试仅failed，partial成功同版本主动重试尚未开放；正常重新研究可查询最新。

## S6当前交付

- 已实现订阅创建/启停/移除及历史、公司级60秒手动冷却、每天北京时间09:00与启动后当前版本检查。每owner最多10个未移除订阅，暂停仍占容量；sample/online分开。关闭主机不承诺持续监测，不补造离线历史。
- 排队前冻结完整财务输入，财务有效摘要去重与期内版本递增，公告身份另存。partial不推进完整基准、不解除风险；迟到旧报告只保留历史。报告记录生成基准，正式发布事务锁定当前完整基准，规则新增/持续/解除/不可比较与报告原子提交。
- 来源检查保存operation/实例/退出/ACK证据；未派发与远端ACK分开，未知结果保留待核对、不盲目再派发。失败/取消监测研究确认退出后，仅新检查可获得关联重试资格；独立failed任务的公开冻结重试留S7。
- [设计](implementation/s6-design.md)、[部署](implementation/s6-deploy.md)、[验收](implementation/s6-validation.md)、[ADR-0008](adr/0008-monitor-versions-and-baselines.md)与[独立证据](evidence/s6-20261015.json)记录当前源码、镜像与原始结果；S4/S5两份索引及各45份原raw保持不变。
- 最终主机回归：172/173 Python通过，1项主机缺PG saver明确跳过；Go117顶层通过、49项真实PG、vet通过，独立Docker探针1项skip。正式Linux数据81项、Agent33项实际执行、零skip。独立账本41项含38真实PG和v4→v5旧行保全；新增API5顶层及vet、监测DOM28项、S5兼容DOM19项通过。
- 最终Docker10案例45检查：9个受控case/37检查验证V1/V2/V3、partial/等待/修订/失败、新检查重试、旧版本迟到、不同生成/发布基准、owner与实际重启；mock发送预留12、外部模型调用0。在线600519另1案例8检查，3次真实模型发送预留、1份partial正式报告，同值重复来源检查不新增研究/模型；不代表实际市场跨天新公告已验证。
- 实际浏览器24检查通过：创建、完整报告初始化基准、partial无完整水位、冷却、启停、刷新、关联报告、移除历史、跨owner拒绝及1440/390视口。浏览器前后8个run/15发送预留不变，未新增分析或模型调用。[桌面](../artifacts/validation/s6-web-online-desktop.png)、[移动](../artifacts/validation/s6-web-sample-mobile.png)截图可查。
- 最终6项秘密边界通过，937727字节检查点与配置未含模型Key；示例Key为空、正式Agent/live恢复。3个常驻服务已确认退出移除，动态Worker/工具和未完检查无遗留，两个命名数据卷保留。
- 最终交付检查`s6-delivery-check.json`通过：145源码、10交付脚本、148原始/历史附件、5历史失败manifest hash，97 Python AST、19文档137本地链接及828共享文件秘密扫描。`s6-resource-final.json`只读复核项目容器0遗留、两个所属命名卷存在。
- 首次测试前置条件、bundle序列化、源码稳定性构建拒绝和浏览器采样失败均保留。实际浏览器发现partial误标完整版本后，公开投影已改读取完整baseline，最终构建/回归/实际验收均重新执行，修复前通过记录不冒充最终镜像证明。

## S5当前交付

- 已实现公开暂停、恢复、取消和只读检查点摘要。暂停意图持久化后只允许已授权步骤有界收尾，Worker同步保存进度并退出；确认所属执行退出清理后才显示paused/释放执行位。恢复同run/thread/冻结输入，重新排队、递增epoch并取得新许可。
- [S5设计](implementation/s5-design.md)、[Agent与Worker](implementation/s5-agent.md)、[账本](implementation/s5-store.md)、[网页](implementation/s5-web.md)、[验收](implementation/s5-validation.md)及[独立精简证据](evidence/s5-20261015.json)记录最终实现。核心阶段完成不等于S7的18项完整AC全部通过，剩余精确情景见[验收台账](VALIDATION.md)。
- 完整主机回归：148个Python测试中147通过/1项因缺PostgreSQL saver显式跳过，Go90个顶层测试通过/1个独立Docker探针skip，vet通过；33个真实PostgreSQL测试通过。原始记录`s5-regression-20261015T092517Z/manifest.json`，受检源码起止hash一致。
- 正式Linux Agent镜像24项实际执行、零跳过，包含主机未安装saver的上述单项；独立Go Worker13项及vet、账本28项（26项真实PG）通过。记录分别为`s5-agent-workflow-20261015T092345Z`、`s5-worker-controlled-20261015T091707Z`、`s5-taskstore-20261015T090832Z`下的manifest。
- 最终生产Runtime/Agent的Docker控制记录`s5-runtime-live-20261015T092601Z/manifest.json`通过20项断言。在线600519在metrics gate暂停，恢复保持原快照，最终3次真实模型发送预留、1份partial正式报告；另一个sample活动任务在0模型发送时取消。两个case使用live配置，只有前者实际调用模型。
- `s5-runtime-faults-20261015T092813Z/manifest.json`的5个受控case/58项断言通过：Go实际被中断并重启；回复已保存、候选已保存、图done三个发布前窗口均恢复为唯一报告/事件；排队取消不创建Worker；模型结果未知时拒绝恢复、不退款/不重发，清理后释放名额并可取消。模型为替身、外部调用0，不计DeepSeek成功。
- `s5-cancel-effects-20261015T093530Z/manifest.json`补充2个case/28项检查通过：实际Docker中取消模型未决Worker，以及带明确运行标记的固定计算工具，确认独立退出/移除证明、操作结算、无正式发布及执行位释放。均为受控实验，外部模型调用0。
- 网页19项S5控制DOM、14项原流程兼容及28项实际浏览器检查分别通过。浏览器在fetch前暂停sample任务，刷新恢复相同run、epoch1→2，真实DeepSeek3次预留后产生complete正式报告；实际按钮取消另一个starting sample为0次发送。首次取消点击因目标迅速变化未发控制，该任务完成及4次预留原样保留，故浏览器总计7次预留。还验证三类控制/检查点/报告的跨owner404、409/403及桌面/移动布局；记录`s5-web-browser-20261015.json`，[桌面截图](../artifacts/validation/s5-web-paused-desktop.png)、[移动截图](../artifacts/validation/s5-web-mobile.png)。样例真实调用模型不计真实公司财报。
- 最终6项秘密边界检查通过，检查点1,470,072字节及服务配置未含模型Key，示例Key为空、正式Agent/live配置已恢复，动态资源和未完任务均无遗留；记录`s5-secret-boundary-20261015.json`，扫描晚于全部选定运行和浏览器。`s5-cleanup-20261015T094427Z.json`确认3个常驻服务退出并移除，两个命名数据库/工件卷保留。
- 最终交付检查`artifacts/validation/s5-delivery-check.json`通过：125个源码、16个额外交付文件、45份原始证据与4份历史失败记录hash；S4原始45份raw及索引/DOM保全；84份Python AST、19文档122本地链接及669份共享文件秘密扫描通过。
- 历史失败均保留，包括首轮主机缺saver错误、受控镜像复制失败和首次取消工具采样窗口失败。S4精简索引与所有原raw hash保持原样，S5另建当前源码和证据索引。

## 已完成

- PRD、总体架构、逐功能复用矩阵和架构决策。
- 逐步实施方案：[IMPLEMENTATION_PLAN](IMPLEMENTATION_PLAN.md)。
- 确定阶段记录与验证方式；已有持久任务API、真实模型研究、S5恢复控制与S6财报监测，最终展示按S7推进。
- [S4真实验收](implementation/s4-validation.md)与[精简证据](evidence/s4-20261015.json)：LangGraph串行图、同步PostgreSQL检查点、固定gate/当前step许可、每run六次模型发送上限、两注册补充工具、严格claims、隔离复核与事务唯一正式发布。
- S4历史完整回归141项Python、72项Go顶层及vet通过；23项真实数据库顶层测试实际执行。Python零skip；Go独立Docker探针1项明确skip，由其他实际Docker证据补充。源码起止hash一致，证据`s4-regression-20261015T083128Z/manifest.json`。
- 实际Linux Agent镜像17项禁网工作流测试、最小PG gate8项、独立taskstore19项（含并发许可/发布与最后事件失败整事务回滚）、checkpointer角色隔离8项通过。45个Agent wheel版本/hash独立锁定。
- 95项真实S4集成检查通过：三公司600519/000858/300750在线正式报告；两显式样例由真实模型分别选择现金流/负债工具；无效Key实际认证失败、无正式报告。六个任务共17次发送预留，5份正式报告；浏览器另提交300750并成功，3次预留。数量不当作供应商计费统计。
- S4本地网页和JSON/Markdown导出完成。14项受控DOM及18项实际浏览器检查通过，实际查看报告、两种下载、刷新会话、在线提交、partial/失败提示、移动布局和A/B隔离；[历史桌面截图](../artifacts/validation/s4-web-desktop-viewport.png)。这18项不代替S5新增按钮的浏览器验收。
- S4中用户误填的示例密钥已由程序迁移到忽略的.env，示例已清空。其实际检查点1743426字节和本机服务配置未含模型Key；S4的3个常驻容器已确认退出删除、动态Worker/工具无遗留，两个命名卷保留。S5本轮最终扫描与清理使用上列独立记录。
- 项目内Go1.27.2已下载并校验；环境检查、离线检查、样例执行与真实容器检查入口已建立。
- Python固定工具：六项指标、四条演示规则、Decimal/缺失/口径、UTF8有界协议、显式sample与online协议；S2新增来源封套Schema。
- Go工具管理：锁定SDK、固定镜像/入口、受限策略、输出帧/大小校验、deadline与退出/清理记录；CLI已编译。
- S3历史完整回归：103项Python、60项Go顶层测试及go vet通过；`artifacts/validation/stage3-regression-20261015T064747Z.json`保存当时源码hash。真实数据库测试全部执行；旧Docker资源实验入口1项明确skip，由实际集成及S1七项实测补充。
- [真实Docker阶段验收](implementation/docker-validation.md)通过：正常金融工具闭环及七项隔离/负载实验，所有容器退出/删除确认。已核查项目容器无遗留。[精简证据](evidence/s1-20261015.json)可随项目保存。
- 合成固定工具实验已运行：`artifacts/validation/sample-tool-20261014T121623Z.json`；明确sample，不是在线正式研究报告。
- [三公司来源前置探针](implementation/source-probe.md)：22次公开请求与22份原响应hash复核通过，仅证明有限端点与指定期间可取得。
- S2在线数据：[设计](implementation/s2-design.md)、[真实验收](implementation/s2-validation.md)、[可分享证据](evidence/s2-20261015.json)。可信FastAPI服务、固定来源adapter、完整有界公告分页与报告期/修订选择、Decimal归一化已实现。
- S2 operation：服务认证/实例代际、幂等、异步取消与退出确认、未ACK保留与有界容量、失败/取消诊断保存；真实Linux Python3.12.13容器64项数据模块测试通过。
- S2 Go存储：跨语言规范hash、有效数值hash、原响应验证、内容寻址对象、排他发布和owner/run冻结收据；Windows及真实Linux三包14项测试通过。S3已补归属数据库与用户鉴权。
- 三公司600519/000858/300750真实Docker服务→Go落盘→隔离指标工具通过；33次公开来源请求、45个对象重算hash一致、终态落盘后ACK；工具与数据服务实际退出删除确认，最终项目容器0遗留。
- 原文审计升级为6份官方PDF、48项Decimal核对。分别确认CNY/元/合并/累计与同期末，避免宁德时代千元二次放大和中报上年末列冒充同期。四次公司资料请求验证沪深主板、创业板、科创板标识，行业未知仍停止。
- S3持久任务：[设计](implementation/s3-design.md)、[验收/复现](implementation/s3-validation.md)、[精简证据](evidence/s3-20261015.json)。PostgreSQL保存run/attempt/operation、事件、工件归属、预算及唯一执行位，FIFO待运行队列20；动态可信Worker串行取数/工具/候选，Go独占文件写入。
- 两用户配置口令换随机会话，数据库只保存摘要；精确Origin/Host、CSRF、列表/详情/事件/下载归属检查已实现。11项账本测试、11项API/会话测试、4项Runtime副作用测试均含真实数据库验证。
- 34项真实运行生命周期检查通过：两用户sample与600519在线、下载隔离、实际Go重启保留会话和任务、强制中断running任务后对账为interrupted，再执行新任务。最终证据`s3-runtime-20261015T065326Z/manifest.json`。
- [完整Compose](implementation/s3-compose.md)28项检查通过：三常驻服务健康，只有Runtime发布127.0.0.1:8080，sample及SH600519到checkpoint_ready；实际观察两独立Worker非root/只读/无socket或密钥挂载。服务退出、动态资源和本轮容器清理确认，命名数据卷保留。
- 修复并发重复迁移DDL争锁、交易所提示跨接口拒绝、明确未派发被Cancel/404误变UNKNOWN；控制/真实回归均通过。更新的实际Linux数据镜像67项数据测试通过，无skip，退出清理确认。

## 本阶段交付入口

> 校正（2026-12-01）：以下 S7/S6/S5/S4/S3 条目是按时间保留的历史阶段日志，所列启动脚本与 `.cache/s5-validation.json` 的 `user_a_token` 登录方式均已失效或归档，不应再执行。当前唯一生产入口为 `python scripts/history_services.py`（`status` / `restart` / `cleanup`），详见 [归档说明](ARCHIVE.md)。历史事实不作改写。

- 历史入口（已失效）：`python scripts/stage7_services.py start`；打开http://127.0.0.1:8080后直接进入研究主界面，无需用户访问口令，操作/清理见[S7部署](implementation/s7-deploy.md)。2026-11-14 已重建并复用原卷重启 S7，当前 Runtime/Data/PostgreSQL 正在运行，实际 Chrome 免登录验收通过。

- 历史入口（已失效）：`python scripts/stage6_services.py start`，操作与清理见[S6部署](implementation/s6-deploy.md)；主机、Linux、Docker、DOM和实际浏览器证据分列。下列S5及更早入口保留为历史范围，不重新执行以覆盖旧证据。

- `python scripts/stage5_services.py start`：读取本机私有模型配置，创建独立S5三服务；打开127.0.0.1:8080，只在自己电脑从`.cache/s5-validation.json`复制user_a_token登录。`cleanup`确认服务退出后清理容器、保留两个卷；再次start创建另一组环境，操作限制见[S5部署](implementation/s5-deploy.md)。
- `python scripts/check_stage5.py`、`python scripts/check_agent_workflow.py --stage S5`、`node scripts/check_stage5_web.cjs`：主机/真实PG、正式镜像禁网Agent和受控DOM验证，三类结果分列。
- `python scripts/check_stage5_runtime.py --suite live|faults`及`python scripts/check_stage5_cancel_effects.py`：独立验证环境顺序运行的真实Docker实验；live使用真实在线来源/模型，faults和cancel-effects使用受控镜像。会改变本组Runtime，不在有其他任务时运行。秘密、浏览器及退出清理另留证。
- S4旧入口和计数保持历史范围，见[S4验收](implementation/s4-validation.md)，不通过重跑旧交付脚本覆盖历史证据。
- `python scripts/check_stage3_compose.py`：运行完整本机Compose验收，默认结束清理容器并保留卷；持续服务按[操作说明](implementation/s3-compose.md)提供两用户口令并使用`--keep`。
- `python scripts/start_stage3_services.py` → `python scripts/check_stage3.py` → `python scripts/check_stage3_runtime.py` → `python scripts/cleanup_stage3_services.py`：独立随机标签的真实数据库/故障验证；生成配置仅在忽略目录，不读用户.env。
- `python scripts/check_stage2_online.py --companies 600519`：临时启动本机Docker数据服务，运行真实取数/冻结/固定工具并清理；无companies参数则运行本轮三家公司。
- `python scripts/check_stage2.py`：本地控制回归；`check_data_container_tests.py --suite all`和`check_go_data_container_tests.py`实际禁网Linux验证。
- 重建、依赖与独立Go入口见[S2验收与复现](implementation/s2-validation.md)。模型Key不参与这些入口。

## 当前证据与限制

- Docker Engine29.8.2/API1.56可达，旧阻塞已解除；`tool-container-20261015T021319Z.json`与`container-isolation-20261015T021330Z.json`为真实通过记录。
- 本机Python3.14.3；实际工具、数据和Agent镜像Python3.12.13。数据与Agent分别锁定依赖，Agent使用LangGraph1.2.15、PG checkpointer3.2.0、OpenAI SDK3.31.0；官方DeepSeek普通模式、SDK零隐藏重试。
- 单机实验不等于生产多租户隔离或性能基准；S5控制与S6核心监测已完成。基础工具/模型调用不执行任意生成代码，Go控制器是持有Docker socket的可信组件。
- 三家公司已验真实模型与正式报告，不代表所有上市公司逐一原文审计。报告基于结构化合并报表，没有自动阅读全部附注；负债结构字段未取得时明确partial。S3候选仍formal_report:false，只有正式发布行驱动报告接口投影为true。
- 重启确认旧执行退出后可记interrupted，只有显式Resume经退出、版本与检查点核查后重新排队，不自动接管。已保存结果复用；模型结果未记录时标记恢复阻塞，确认本地退出后释放执行位但不退款/盲发。旧数据实例消失且operation未确认时仍保留执行位。
- 6次模型上限、10分钟累计时限和满队列边界含真实PG/受控时间测试，原S5证据不计实际10分钟或1active＋20queued；S7已单独实际验证这两项。真实供应商推理中暂停未现场复现；S7以模型替身和固定工具验证执行中pause、来源配置变化后旧快照恢复与正式发布后kill，详见[验收台账](VALIDATION.md)。
- S7冻结版本重试已交付为关联新run；Resume仅恢复paused/interrupted，不能把failed当原run恢复；冻结前失败仅重新查询最新。
- 最新指当次固定来源/有界时间窗内确认的报告期；最新期更正无法绑定数值仍停止。历史未知期更正按报告期末边界保留/判断，不把旧更正永久绑定未来报告。
- 本轮沿用本机系统代理仅传入子进程，未修改系统设置或发布外部内容。模型Key由本机程序读取调用，未在聊天、共享记录、图状态或Worker环境中输出/保存。

## 后续使用

按[演示说明](DEMO.md)启动并练习讲解；简历、岗位调研与学习材料已于 2026-12-01 归档到项目外，见[归档说明](ARCHIVE.md)，使用时保持证据范围。可按岗位重点继续扩展多执行位调度/容量基准、Trace面板或Kubernetes沙箱适配；这些候选能力不属于已完成范围。


2026-10-20 I0续：用户要求继续，已完成八份历史封套离线hash及指标依赖核对，形成[指标与兼容候选](implementation/history-integration-options.md)。指标包/旧功能兼容仍待明确选择，未批准其他建议，未开始产品实现；不将本次离线统计计为新数据源或新公式验收。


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


## 2026-10-20 实施已授权

用户原文“可以实施”，批准history-integration-contract.md review-1。I0完成，I1进行中，I2～I5待实施；不再重复请求已有设计授权。采用planning-with-files沿用既有文件，历史证据保留。启动检查发现Docker Linux Engine未运行，已尝试启动现有Docker Desktop；不修改用户服务或卷。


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


## 2026-10-21 默认主流程统一完成

新历史数据已成为默认研究/监测输入，旧新建入口关闭，保留归档和旧冻结任务控制。三市场非金融完整 Agent、校验发布和导出通过默认网页的真实 Docker mock 验收；CN 暂停恢复、owner/CSRF、桌面与移动通过。迁移按用户确认保留启停、排除已移除/样例、存量可超额；实际旧订阅为 0，新版 6 个暂停订阅保持。真实 PG 110 项全通过；最终 Go build/test/vet 通过，Python 224 项/1 依赖 skip。当前仍为 mock，原 3 份真实报告逐字段保全，真实预算保持 3run/6发送预留。

详情 implementation/history-primary-integration.md；最终主机 i1-history-core-20261021T070813Z-79be28、PG i1-history-pg-20261021T065438Z-6ba9e9、网页 history-primary-web-20261021T070420351Z-f307e8、状态 history-primary-state-20261021T071101Z-214333.json。旧网页首次失败与历史 S5 证据恢复事件另记，旧 S5 JSON 已与原 SHA256 完全相等。

交付索引 [history-primary-delivered-20261021T071320Z-d4dd5c.json](evidence/history-primary-delivered-20261021T071320Z-d4dd5c.json)。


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


## 2026-10-23 2.3 详细整改设计（尚未实施）

用户请求详细修改方案，并确认“结构化结论＋程序生成正文”“最多8展示主题＋内部原子结论，内部上限实测后定”。交付docs/implementation/agent-structured-remediation-design-20261023.md：原子事实/合法scope、模型结构选择、确定性编译、问题answer_contract和覆盖账本、Reviewer同稿审查、多错误安全反馈、独立版本与D0–D7验收计划。保持6发送/600秒、节点尝试上限、来源/公式/unknown/可比政策，不引入新框架或提高token。只读重建三市场计划范围：92/84/39指标与19/21/20指标组，原失败及交付索引hash核对不变。设计证据docs/evidence/agent-structured-design-20261023T071458Z-f311e7.json。本轮未改运行源码/schema/提示词，未运行测试、真实模型或部署；不能把设计或用户的两项形式决定当作实施/真实调用/默认切换批准。


## 2026-10-23 2.3 实施启动

用户明确要求按详细方案实施，已授权D0–D5代码与离线/隔离验收；两项报告形式决定不再询问。固化三市场九份原始失败响应及原计划/hash，采用独立research_v23和新合同，旧版本不改。阶段进度及验证追加记录；真实模型及正式默认切换仍未授权。


2.3阶段D0–D2：九份真实原始失败及原计划已固化research-2.3-live-regressions.json。已实现独立结构选择合同、原子事实/scope、精确编译、覆盖核验、统一渲染和Reviewer按目标审查。初始14项合同反例及96项三发送受控图通过；完整回归仍在进行。测量docs/evidence/agent-a23-capacity-20261023T073703Z-3207f5.json覆盖13场景含最大192结论/200审查，最大完整请求355481字节，现固化96事实/192结论/200目标/8主题；既有512KiB/2MiB和token上限不增。所有模型输出均合成，不是新真实验收。下一步完整图、Go/PG/固定镜像与网页验证。


## 2026-10-23 2.3 结构化整改 D0–D5 完成（真实模型待新批准）

已按用户批准完成独立 research_v23、protocol 9、封闭选择与确定性编译、精确证据/覆盖账本、逐项 Reviewer、多错误安全反馈及 Go/网页适配。八个展示主题与内部原子结论分离；13 场景实测固化96事实/192结论/200目标，最大完整请求355608字节，原512KiB/2MiB、393216tokens、六发送/600秒及财务政策不增不改。保留原始选择和编译工件，完整逐期M2/TTM附表不缩减；原九份真实失败继续拒绝，旧66项镜像Python/提示词源码未改。

最终主机220 tests零fail/error/skip：artifacts/validation/agent-a23-20261023T075701Z-cfa1c0/manifest.json。最终镜像sha256:313d58c1d5c2d389211e8bd159664f158203b5258ed8adb722b577940c24834b，构建history-agent-image-20261023T075732Z.json；固定Linux165 tests及真实Go/Worker/工具/PG mock五场景通过：agent-a1-acceptance-20261023T075805Z-6b14f2/manifest.json，临时容器/网络清理通过。独立PG i1-history-pg-20261023T074839Z-b504d3：137pass/零fail/7明确opt-in skip，Go/SQL与最终源码相同，临时PG删除。Go全包build/vet/test通过agent-a23-go-20261023T080019Z-67e78a/result.json。压力docs/evidence/agent-a23-capacity-20261023T075753Z-8b3abd.json；离线浏览器六场景、零异常/请求及桌面/手机截图：agent-a23-browser-20261023T0800/manifest.json。

首轮旧2.2图整组看门狗超时、Go已有Windows并发工件文件占用失败及浏览器函数包装语法错误均保留原证据；最终分组回归、并发用例连续20次及Go全包、正确浏览器函数均通过。未宣称旧文件占用问题根治，未扩大生产时限。比较编译复用同一Engine，原计划各候选范围与既有可比函数逐项一致。

实施结果docs/implementation/agent-structured-remediation-results-20261023.md、ADR0012。最终21份发送样例docs/evidence/agent-a23-live-payload-review-20261023T075815Z-600d74.json，包含既有三市场冻结数据和五类目标的合成选择/审查。本轮零真实模型/新财务来源请求，正式入口/报告/监测基准未切换；2.3默认关闭且live派发明确拒绝。D6需新的3run/18预留批准与独立scope，旧额度不可复用；D7及双Agent继续后置。受控通过不是模型语义质量证明。



## 2026-10-23 2.3 真实验收新批准与准备

用户明确批准本轮3run/18次发送预留。新增独立agent-a23-live-20261023及授权文件，绑定最终镜像313d58c1…和21样例审阅-20261023T075815Z-600d74。仅扩展Go验收批准绑定和持久额度，不修改已审阅Python/提示词/数据。先Go全包和独立PG验证，再执行真实三市场；失败计数、未知不重发、旧scope不复用，不切换正式默认流程。


2.3新批准保护验证通过：Go全包build/vet/test agent-a23-go-20261023T081146Z-46ada1/result.json；独立PG i1-history-pg-20261023T081146Z-2d6e31/manifest.json，138pass、8明确opt-in skip，含新scope持久/幂等及旧批准冲突，临时PG删除。最终受验Python/提示词和21样例hash不变。已启动唯一一次批准runner，按固定镜像与新账本执行三市场，不重置/退款/自动替换run。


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


## 2026-10-23 Planner修正版实施启动

用户批准按详细方案修改。采用独立2.4包/提示词/schema与protocol10，保留旧2.3源码、镜像和失败。P0已固化六原始回复及哈希匹配请求。P1引用/能力，P2原生预检和可信返修，P3完整图回归，P4Go/镜像/PG/网页/容量依次执行；本轮不调用真实模型，不切正式入口。


## 2026-10-23 Planner修正版2.4 P0–P4完成（真实调用待新批准）

用户批准按详细方案实施，已完成独立research_v24/提示词/schema、protocol10、新准入默认关闭且live派发拒绝。专用FinancialMetricRef＋当前312引用enum；原生计划预检精确收集143引用格式、7主题、2工具范围、6既有停止条件错误；工具候选指向tool字段并标related_path，不伪装成指标候选。完整诊断、按类型计数、32项/16KiB反馈、安全上稿/来源模型工件、快照专门化schema hash和未解决链接均已接通。原币/unknown/公式/禁止假设、六发送600秒和节点次数不改。

最终主机artifacts/validation/agent-a24-20261023T090553Z-57fcff/manifest.json为256pass/零fail-error-skip；固定Linux200pass，真实Go/Worker/工具/PG mock五场景及清理通过：agent-a1-acceptance-20261023T090856Z-b97078/manifest.json。最终镜像sha256:ceb63eef5c80b5a97718c3f9f40cdc69002cd7908a43c4ee5bc2778bb119ce02，history-agent-image-20261023T090603Z.json。Go全包build/vet/test通过agent-a24-go-20261023T085624Z-d5d965；独立PG i1-history-pg-20261023T085624Z-63236c为144pass/零fail/9明确opt-in skip，临时PG删除。

反馈驱动完整图正确反馈四发送完成，丢失反馈两发送失败；修正上稿暂停恢复/原快照保留。初期schema缺文件、Go注册/版本读漏接、测试独立导入路径问题及停止的冗余中间主机验证记录均保留；最终重新冻结并验收，未扩大生产限额/测试看门狗。

容量13场景docs/evidence/agent-a24-capacity-20261023T090610Z-d02f89.json：Planner50214B、返修70731B，最大完整请求356354B，192结论/200目标边界及完整报告输出818499B均通过。六个离线浏览器场景和截图agent-a24-browser-20261023T0900通过，最终编译fixture与受浏览器检查fixture字节相同。上稿/诊断schema还独立核验六原回复的18个完整/页/上稿对象。受控结果不是供应商输出或质量/费用证明。

交付docs/implementation/agent-planner-remediation-results-20261023.md及ADR0013；最终21份样例docs/evidence/agent-a24-live-payload-review-20261023T090856Z-307f2c.json。交付审计匹配419文件，旧2.3镜像86项Python/提示词全部不变，旧六原回复/原请求hash一致，旧fail和账本不改。本轮零真实模型/新来源请求，正式默认入口、报告和监测基准未切换。此前三个run已用完，旧余12发送不可用于第四run；新真实3run/18预留需另行批准及独立scope绑定，默认切换/双Agent后置。


## 2026-10-24 2.4真实验收与默认切换启动

用户明确授权默认流程切换及真实验证，按此前21样例绑定独立agent-a24-live-20261024、3run/18预留、每run六发送/600秒，失败计数，旧scope不复用。固定ceb63eef…镜像及已审阅Python/提示词不改；先验证批准保护和三市场真实结果，再按验收门槛切默认并保留回退。当前未发送、未切换；阶段结果继续追加。


2.4本轮批准绑定：Go全包build/vet/test通过agent-a24-go-20261024T065833Z-b7925d/result.json，源码期间不变。首轮独立PG检查在Go编译尚未完成时120秒超时（i1-history-pg-20261024T065833Z-f5b65f），零测试结果，不冒称通过；临时PG已删除，缓存预热后另起检查，旧超时证据保留。原主服务三个容器原为停止状态，已恢复同容器/原镜像，原卷不变；原库无排队/未完成检查、启用订阅为零，model_mode仍mock，未切新版和真实模式。


2.4新批准保护通过：独立PG i1-history-pg-20261024T070449Z-c13f4b，145pass、零fail、10明确opt-in skip，临时PG删除；含新scope持久幂等/旧批准拒绝及缺批准零派发。固定106源码及21样例hash再次匹配。启动唯一批准runner，固定三市场请求键和保留卷；本轮3run/18预留，原账本不操作，无新来源请求。


## 2026-10-24 2.4真实验收完成：未通过，默认切换未执行

用户本轮已明确授权默认切换及真实流程验证；独立批准agent-a24-live-20261024绑定最终ceb63eef…镜像及此前21样例。实际3run/12预留，CN h_8a5ab925fba91243681a0687ecea0aa3、HK h_d2f4bac7ea1fe4b1f4df83cff481d04c、US h_a1ba6c603738c18637584db24b8e77a7，各1Planner+3Analyst；3Planner均首次通过，12批工具完成，三Analyst第三次后RESEARCH_NODE_ATTEMPT_LIMIT，0Reviewer/0最终报告。CN/HK/US分别24/20/40个不同指标引用、4/3/5工具批、67.972738/43.943074/66.700361活动秒。失败计数，不退款；余6发送上限不授权第四run，旧scope未复用。

十二请求按最终源码重建均与trace哈希相同；九Analyst原回复重放，拒绝码及完整诊断完全复现。三计划24问题所需事实均有合法覆盖选择，不是计划无解。九回复共有154处目标/断言不匹配：value_state用value_positive，cross_period_order混单期value_available，accounting_definition用value_available/value_negative，data_availability用跨期关系等。部分为范围自身合法但不回答目标的事实，不能笼统称财务值算错。逐问题目录未直接给合法范围/断言组合；覆盖错误缺具体目标合法候选；六Analyst返修无上稿，仅node/error_code/feedback。建议先补逐问题合法选项、精确覆盖反馈与Analyst安全上稿，状态可推导部分程序计算，保持严格覆盖与unknown，原受验合同本轮未改。

十二回复均stop，无截断；完整请求最大65405B。供应商prompt190048/completion30488/total220536tokens，不是费用；合计178.616173活动秒。真实运行artifacts/validation/agent-a24-live-20261024T070711Z-0dfd29/manifest.json保持fail/Go exit1；最终只读诊断offline-audit-20261024T071506Z-6e6d73.json，前两版诊断保留。Go全包build/vet/test agent-a24-go-20261024T065833Z-b7925d通过；独立PG首轮120秒超时零测试i1-history-pg-20261024T065833Z-f5b65f保留，重跑i1-history-pg-20261024T070449Z-c13f4b为145pass/10明确opt-in skip，临时PG删除。固定106源码和21样例哈希不变。

原服务三容器开始为停止，已恢复同容器/原镜像/原卷；网页健康、lzj可登录，三份旧真实报告与原证据完全相同，原库零排队/未完成检查/启用订阅。release-gate docs/evidence/agent-a24-release-gate-20261024T071328Z-2757f9为未达到切换门槛，保留检查通过；当前仍原默认及mock，不能称新完整Agent默认已启用。默认切换已获授权，无需重复询问；暂不切换原因是完整质量失败。独立账本PG已停止保留卷/忽略私有配置，setup/Worker/工具/网络清理，零新财务来源请求，未修改订阅基准/正式报告/旧预算。双Agent继续后置。

详细结果及具体修正建议：docs/implementation/agent-planner-live-results-20261024.md。本轮没有自行扩大额度、第四run、修改冻结Python或把失败报告发布。


## 2026-10-24 Analyst修正版2.5实施启动

用户明确授权按建议修改。P0原九回复/十二请求哈希固化；P1逐题合法选项与程序导出重复覆盖字段；P2精确反馈/Analyst安全上稿；P3负例及反馈驱动图；P4Go/固定镜像/PG/容量/网页依次执行。详见docs/implementation/agent-analyst-remediation-plan-20261024.md。旧2.4失败与额度保留，本轮无新真实额度，默认切换既有授权保留并以完整质量为门槛。


2.5 P1–P3与Go检查进度：新增26项合同/图/修正检查均通过，覆盖原九回复154错目标组合不可选、覆盖缺漏与unknown区别、同稿防篡改、有限反馈与恢复；正确反馈四发送成功、故障反馈四发送失败。Go全包build/vet/test agent-a25-go-20261024T074251Z-b49d68通过；独立PG i1-history-pg-20261024T074455Z-2ff2a4为151pass/11明确opt-in skip并清理。容量初次16场景通过，最大请求358007B，但补充长ID+192合法选项+64待核实问题的边界发现安全上稿超过24KiB。已将上稿问题引用改为程序question_index避免重复长ID，保留全部条目且新增边界测试通过；初版镜像history-agent-image-20261024T074707Z仍保留，因四源码变化不作最终交付，待重建。


## 2026-10-24 Analyst修正版2.5 P0–P4完成（真实模型待新额度批准）

按用户批准完成独立research_v25、program-owned逐题合法option_id与动态enum、严格逐题覆盖证明、程序导出重复关联及状态、精确反馈/覆盖账本、Analyst安全上稿/源工件和protocol11。最多8主题/96事实/192结论/200审查、原数据/公式/币种/unknown/禁止假设、Go6发送/600秒及节点次数不变。旧2.4的106项Python/提示词源码、原9失败及3run/12预留保留，不复用余6发送创建第四run。2.5默认关闭且live缺新绑定明确拒绝；已取得的默认切换授权继续有效，仍以完整质量通过为门槛。

主机agent-a25-20261024T075156Z-4864b2为282pass/零fail-error-skip（旧256+新26）；最后补充登记analysis_compilation/draft_view_capacity两个schema阻断枚举及合同断言后，受影响54项tools/effects/Analyst回归通过：agent-a25-contract-followup-20261024T080158Z-5bb131。54为重复项，不与282累加；最终审计明确仅这两个文件差异，运行Python/镜像代码不变。首轮缺schema $id失败agent-a25-20261024T074251Z-f355ce保留。

最终镜像sha256:b1563d5c059194a31a24c47eebcbc4abf08863f1cb137e609bbf1f8892245e84，history-agent-image-20261024T075019Z。锁定Linux224pass/零fail-error-skip，真实Go/Worker/工具/PG受控五场景及清理通过：agent-a1-acceptance-20261024T075137Z-cdbffb；主机开发jsonschema检查明确在Linux排除、在主机执行。Go全包build/vet/test agent-a25-go-20261024T074251Z-b49d68通过；独立PG i1-history-pg-20261024T074455Z-2ff2a4为151pass/零fail、11明确opt-in skip，临时PG删除。

原9回复在2.4继续拒绝；154处错误目标组合均不在2.5合法选项目录内。正确反馈+安全上稿四发送完成报告，故障反馈四发送失败；返修暂停恢复、错绑定/未知选项/额外指令/状态及正文篡改、遗漏与真实数据限制区别均覆盖。全局超限不截掉原回复，完整诊断/原工件保留；合法192项与64待核实问题安全上稿用question_index完整表示在24KiB内。首轮局部变量遮蔽、schema枚举/测试前缀和长ID上稿边界问题均记录，早期镜像074707Z保留为中间产物，未加大限额或隐瞒失败。

容量17场景docs/evidence/agent-a25-capacity-20261024T075224Z-a47ffa：Planner50243B/返修71339B、Analyst163918B/返修188840B、Reviewer358007B、审查后分析返修208306B、完整候选828439B；上稿22157B、反馈16161B，均低于既有上限。六个离线浏览器场景agent-a25-browser-20261024T075238Z通过，桌面/手机截图目检、零请求/异常，受验fixture与最终a0927503字节同一。以上均为受控结果，不是供应商质量/费用证明。

最终21发送样例docs/evidence/agent-a25-live-payload-review-20261024T075225Z-91c35b，绑定最终镜像及既有三市场冻结财务数据，新增逐题选项/精确覆盖/Analyst上稿。交付结果docs/implementation/agent-analyst-remediation-results-20261024.md、ADR0014。最终审计脚本audit_research25_delivery.py核对461文件（含旧原失败、最终源码与样例）；初次审计080456Z-3d31ed保留，最终更新状态文档后追加新索引。无真实模型/新财务来源调用，未切默认/覆盖正式报告/更新订阅基准。新真实3run/18预留必须另批并用新scope，双Agent后置。


## 2026-10-24 2.5真实验收新批准与绑定

用户明确批准本轮3run/18次发送预留，独立agent-a25-live-20261024绑定最终b1563d5c…镜像及21样例075225Z-91c35b。仅新增Go批准绑定及独立额度保护，不修改已审阅Python/提示词。先Go/PG保护验证，再按固定三市场请求键真实执行；失败计数，未知不重发，旧scope不操作。既有默认切换授权继续沿用，完整质量通过后切换。


2.5新批准保护通过：Go全包build/vet/test agent-a25-go-20261024T080850Z-567de8，独立PG i1-history-pg-20261024T080850Z-8c6ed3为152pass/12明确opt-in skip并清理；新增scope持久幂等/旧批准拒绝及未绑定零派发。固定镜像Python/提示词不变，启动唯一批准runner，三市场稳定请求键及新保留卷，失败计数，不重置/退款/自动补run。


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


## 2026-10-24 2.6真实验收批准已收到

用户明确批准本轮3run/18预留；独立agent-a26-live-20261024绑定最终b96镜像及21样例114506Z-bcdb03。仅增加Go批准绑定、独立账本与固定请求键验收，不修改已审阅Python/提示词。先Go/PG保护检查再执行；旧scope不复用、失败计数、未知不重发、无新来源。既有默认切换授权继续沿用，完整质量通过后切换。


2.6新批准保护复验通过：Go全包build/vet/test agent-a26-go-20261024T121025Z-529fda；独立PG i1-history-pg-20261024T121025Z-960a1e通过，临时PG已删除。最终Python/提示词及21发送样例哈希未变。唯一批准runner于20261024T121434Z启动，固定三市场请求键、独立持久账本和最多3run/18预留；运行证据目录agent-a26-live-20261024T121434Z-736c53。实际结果待完成，不把启动或保护检查当作真实质量通过。


## 2026-10-24 2.6真实验收完成：hash字段混淆阻断，默认未切换

用户新批准agent-a26-live-20261024绑定最终b96镜像及21样例114506Z-bcdb03。唯一runner证据artifacts/validation/agent-a26-live-20261024T121434Z-736c53/manifest.json保持fail/Go exit1；实际3run/15预留（CN/HK/US各5），失败计数，余3发送不授权第四run，零新增财务来源请求。固定Python/提示词及21样例哈希未变。

三个Planner与三个Analyst均首稿通过，12工具批、24题所需事实均存在合法选择；九Reviewer均RESEARCH_REVIEW_CONTRACT_MISMATCH，三run最终RESEARCH_NODE_ATTEMPT_LIMIT，零最终报告。15发送请求按源码/当时父状态重建均匹配trace；三个Analyst及九Reviewer原回复接受状态与完整诊断精确重放。7份Reviewer误抄contract.schema_hash，港股后2份误抄contract.effective_schema_hash；正确review_contract.catalog_hash与受信provenance和校验端一致。返修仅报字段路径，没有可信期望值；准入早停使六次返修无previous_draft_view。

只读诊断仅替换九回复的review_contract_hash，其余合同检查均无剩余错误，明确diagnostic_only、不具发布资格，未更改原回复/账本或发布报告。不能将诊断衍生对象当作真实通过。完整请求最大247054B，15回复均stop无截断；供应商prompt688035/completion40027/total728062 tokens，活动180.265793秒，不代表金额。

最终Go全包build/vet/test agent-a26-go-20261024T121025Z-529fda通过；独立真实PG i1-history-pg-20261024T121025Z-960a1e为159pass/14明确opt-in skip，临时PG删除。首轮SHA256误替换为SHA266的编译失败证据120843Z-c0a050/2923ac保留，发生在模型前，已纠正复验。只读审计offline-audit-20261024T121827Z-528e32；原服务检查docs/evidence/agent-a26-release-gate-20261024T121840Z-c4e41d通过：同容器/镜像/卷/mock配置，网页与lzj身份A正常，三旧真实报告与原report全量相等，零启用订阅/未完成检查/排队。验收PG停止、独立持久账本保留，子容器及网络清理。

详细结果与具体建议docs/implementation/agent-reviewer-live-results-20261024.md：建议程序生成绑定信封，模型仅选择审查决定；operation/父稿/目录绑定及语义校验保留，基础设施身份错误停止，内容错误才有限返修；补本轮原回复与反馈驱动回归。此为后续建议，尚未改新协议或提示词、未增加真实额度。默认切换授权保留，但完整质量未通过，本轮不切换；双Agent后置。


## 2026-10-24 2.7程序绑定审查信封实施

用户明确批准“程序生成身份与hash绑定，模型只输出审查决定，保留全部证据校验”。独立research_v27/protocol13，不覆盖2.6源码/原失败。P0固化2.6真实15请求/九Reviewer原回复；P1ReviewSelection仅decisions，程序生成状态/绑定/父稿hash/合同hash；P2派发前持久化请求及父工件，Go绑定operation/input_hash和来源，接受时拒绝换父稿/跨run/过期或未知结果；P3错误分流、有限内容返修、原异议/unknown/无变化停止回归；P4Go/PG/主机/容量/固定Linux与容器受控、报告/UI和完整证据索引。每阶段追加记录，原默认入口/报告/订阅基准不变，默认切换授权保留但仍需三市场真实质量；本轮无新增真实额度，不调用供应商或新财务来源。


2.7隔离PG复验通过：i1-history-pg-20261024T125000Z-7d40eb（{'pass': 167, 'skip': 15}），原临时PG删除。新增派发绑定持久幂等/不可替换/授权、仅精确已完成operation可取来源、缺上下文零预留通过；清理助手修复后无挂起。完整主机、24容量场景和固定镜像构建正在执行，无真实调用。


2.7 P4当前：主机专项12项及完整图8项通过；最终Go全包agent-a27-go-20261024T125310Z-e0d37a通过，真实PG167pass/15明确opt-in skip。最终镜像bcf6d732...（history-agent-image-20261024T125129Z）；24容量场景agent-a27-capacity-20261024T125202Z-4d7abb最大492122B，候选完整通过。七场景隔离浏览器agent-a27-browser-20261024T125311Z通过、桌面手机截图已目检、零请求/异常；最终21样例agent-a27-live-payload-review-20261024T125311Z-3fe8e3已准备，只构造载荷未调用模型。主机全量和固定Linux/容器受控仍进行中，未切默认。


## 2026-10-24 2.7程序绑定审查信封完成（离线/隔离通过）

用户明确批准采用程序生成身份/hash、模型仅输出审查决定，已完成独立research_v27/protocol13及共享Go/Worker/工具/报告/trace/UI支持。ReviewSelection只有decisions，额外身份/status/source字段拒绝；程序生成绑定/父稿hash/合同hash/status/source。Go派发前持久化snapshot+完整request+父/工具refs，再沿用原预算预留；接受时仅按精确已完成operation及原attempt关联原上下文，错身份/父稿直接RESEARCH_MODEL_CONTEXT_MISMATCH停止，内容错误才有限返修。旧无变化/未执行动作停止、unknown、原币、财务公式/期间和6发送/600秒等政策不变。

完整主机artifacts/validation/agent-a27-20261024T125112Z-e88a07/manifest.json为330项、零fail/error/skip，全部source_hashes未变（旧310+新12合同/8图）。早期9/12合同和8图重复开发检查不累加。最终Go build/vet/test agent-a27-go-20261024T125310Z-e0d37a通过；真实独立PG i1-history-pg-20261024T125000Z-7d40eb为167pass/15明确opt-in skip、临时PG删除。首轮漏ModelName失败124149Z-64ff82和清理挂起timeout124453Z-11fd8a保留；先删新上下文、先Rollback再Close，并加Go110秒内部看门狗（外层仍120秒）及未来超时部分日志，不提高预算。

最终镜像sha256:bcf6d732feb4b0b29c44caac700a484e56809df9ef8aeb08e9ea87c096c21033，history-agent-image-20261024T125129Z。固定Linux224+26+18共268项，零fail/error/skip；实际Go/Worker/工具/PG受控CN暂停恢复/HK/US/CN未知/CN取消五场景全部通过，agent-a1-acceptance-20261024T125310Z-bde028，容器及网络已清理。三份正式受控JSON通过精确确定性重建及来源metadata核对，report-rebuild-20261024T130009Z-3907c3；Markdown导出可用由Go检查，另存重建稿，不冒称导出字节比较。

24容量场景docs/evidence/agent-a27-capacity-20261024T125202Z-4d7abb最大492122B、候选902936B，原限额不变；早期21场景124530Z-ccac6e仅中间范围。七离线网页场景agent-a27-browser-20261024T125311Z通过，桌面/手机截图目检、零请求/异常，fixture e8b5cdfb。2.6便携原失败fixture2055426B/7613d143...保留15请求hash和九原Reviewer拒绝；新版只取decisions的离线兼容不是旧真实run成功。

最终21份可审阅样例docs/evidence/agent-a27-live-payload-review-20261024T125311Z-3fe8e3绑定最终镜像，全部仅既有CN/HK/US冻结数据及新版程序信封/安全返修内容。样例源操作是明确受控占位，不是实际供应商/Go来源。本轮零真实模型/新财务来源调用，未新增/重置live账本或复用2.6余3发送。默认切换授权保留，2.7真实质量尚未执行，未切默认或改订阅基准。

原服务检查docs/evidence/agent-a27-release-gate-20261024T125525Z-b0040b通过：原三容器/镜像/卷/mock配置、健康、lzj身份A及三旧真实report全量对象不变；零启用订阅/未完成检查/排队。详细计划/结果agent-envelope-remediation-plan/results-20261024.md，ADR0016。交付索引audit_research27_delivery.py核对旧2.6源码/原失败未变及最终全部证据；之后申请新真实3run/18预留须独立批准，不能将本轮受控结果作为默认发布门槛通过。


## 2026-10-25 2.7真实验收与默认切换启动

用户明确批准独立3run/18发送预留，agent-a27-live-20261025绑定最终bcf镜像及21不变样例的新范围记录070243Z-811e4a；默认切换本轮再次获明确授权。准备新独立账本/稳定请求键、验收与生产门控分离；冻结Python/提示词不改，先Go/PG保护再启动唯一runner，三市场完整质量通过后切默认。原scope不复用，失败计数，未知不重发，无新财务来源。运行结果及切换逐阶段追加，不覆盖旧证据。


2.7真实批准保护通过：Go全包agent-a27-go-20261025T071208Z-0abae1 build/vet/test通过，真实独立PG i1-history-pg-20261025T071007Z-cf62f1为169pass/16明确opt-in skip并删除临时PG。原服务全部停止，已按既有配置/镜像恢复同三容器，健康/零队列/零启用订阅/零未完成检查，证据primary-restore-20261025T071250Z-68498f；无真实调用。固定Python/提示词/21样例不变，启动唯一独立scope agent-a27-live-20261025 runner，失败计数、未知不重发，不操作旧额度。


2.7真实三市场均通过后首次切换071751Z-a80e34的健康/原报告检查通过，但补充检查发现现有生产schema9跳过version6基础SQL，导致新增research_model_contexts表缺失。已072108Z-c3e94f回滚原mock服务/配置，无额外模型调用；原切换记录保持原值，另记后续验证失败。根因为先前仅新建PG验证覆盖DDL，未覆盖现有schema9升级。正在将新表移至独立version10迁移、增加旧库完整行保持/幂等回归，并把缺表/版本检查纳入切换成功条件。冻结Python/提示词/真实报告与本轮3run11发送结果不改，无第四run。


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

## 2026-10-26 reading3正式接入：离线阶段

主代理批准按原final-r5结构接入正式2.8 candidate。新增research_v28/reader_v3.py与闭合schema，candidate默认reading3，Python/Go/API/UI/Markdown/ZIP同源分流；旧reading1/2精确重建及独立reading_v3历史路径保留。完整合法谓词、unknown、无可选关系/历史、实际非日历财年、累计上下文不明及精确值边界补齐；不增公式/Writer/模型合同。独立报告信息保留mock/live及sample/online性质。

主机reading3-host-20261026T080902Z-576c3e：52阅读、5旧sidecar通过，Go build/vet/test通过（221pass/123明确opt-in skip），显式三市场Python→Go MD及ZIP成员一致；旧34源码/44工件保护核对通过。独立PG首轮因未提供旧reader2 fixture而有未允许skip判fail；按旧fixture复验i1-history-pg-20261026T081108Z-babb9d为200pass/22独立opt-in skip，临时DB清理。后续仅验收脚本/测试增量，最终专项与源码绑定另列，不能称旧测试源hash永久不变。

固定Agent298d88ae…及Runtime977a1d49…构建成功；首轮固定Linux242基线+26Reviewer+51阅读零skip、五mock E2E实际通过，但finally清理超时使总runner失败且manifest未写。post-failure-resource-audit保留各日志hash和退出0证明，精确所有权清理三个残留容器/空network；不追认整体pass。runner改为进度/manifest必落盘、逐资源unknown与notfound分开。live-gate首轮新增stub语法错误0发送失败保留；修正后九场景通过并补detail、实际终态和拒绝码断言复验进行中。

真实验收新独立scope为agent-a28-reading3-live-20261026，总3run18预留/单run6发送600活动秒；旧scope不复用。21具体载荷索引agent-a28-reading3-live-payload-review-20261026T081512Z-1d9f06已准备。真实runner未执行，仍等待主代理gate1；生产仍原2.7，gate2前不切换。

离线预览preview-r2在127.0.0.1:18932，三市场1280/390默认三附录折叠、全部claim/依据展开、报告信息、MD/ZIP下载、篡改拒绝、无横向溢出/页面错误/外部请求通过；默认与展开截图分开保留。历史评测汇总3/3、0/3、1/3批次和11/0/8预留，不混mock/live，不宣称泛化/严格AB/分析准确率。旧README已精确归档，新入口提供离线演示、架构、贡献与失败案例。执行记录及最终索引后续追加，不覆盖历史产物。

## 2026-10-26 Reading3真实三市场通过并上线（最终）

本轮唯一scope agent-a28-reading3-live-20261026 的真实验收agent-a28-reading3-live-20261026T083756Z-132e59为pass/Go0：CN3/HK4/US3，总3run10预留及10确认回复，252264prompt+14736completion=267000tokens（非金额），99.1911活动秒。HK一次Planner工具主题拒绝后恢复；不称全首稿通过。三正式报告均reading3，固定298d88ae…镜像network=none审计10原请求/回复、程序绑定、原Analyst/Reviewer重放及JSON/Markdown/ZIP成员精确重建通过。初次审计只因缺cmd只读挂载失败，原失败与同auditor SHA后续通过分别保留。

原2.7三容器恢复记录084544Z-22a255：均退出0/OOMfalse、停止时间早于本轮真实试跑，原因未知；先原PG后SQL五项idle全0，再原data/runtime，原配置字节/ID/镜像保持。085211Z-f82f01正式切换和085219Z-f7a2c2独立后验均pass，生产8080默认2.8/protocol14/reading3/deepseek-flash真实模式，schema10；原身份A、三旧报告全量对象及原卷保留，非验收预算。旧Runtime停止保留，私有配置与pg_dump备份保留，未回滚，切换/后验零模型/新来源调用。

真实只读演示18935/PID14016，reader-preview-r2：三市场桌面/390默认三附录折叠与全部依据/报告信息/下载/篡改拒绝通过，实际MD六尺寸通过，零API/异常/外网；报告信息同源且无顶部验收段。历史预览与报告不改写；本轮自有多余18932/18934已核命令行后停止，旧18930/18931未动。评测12行4批在独立新目录实际复算，JSON/CSV/MD三个SHA与字节相同，完整失败分母保留。README已精确归档并简化，当前入口/架构/启动演示/贡献说明已同步上线事实。结果implementation/reading3-release-results-20261026.md，最终不可变索引另列。

## 2026-10-28 原文研究阶段0/1进展

阶段0冻结五家公司50题草案，人工标注待完成。独立SEC入口取得Apple/Microsoft各两份2024/2025财年10-K HTML；四份原文hash、manifest、submissions及DEI身份/期间经独立自动核对，r1日期对比误判失败和r2通过均保留。其他三家公司及人工双审待核验，原文解析与质量验收仍在进行；未调用付费模型、未接入生产或更改旧监测。详见 implementation/financial-evidence-execution-20261028.md。

## 2026-10-28 原文研究首批审阅产物与当前门槛

已扩展至五家公司十份真实10-K并独立核对来源、hash、DEI身份与实际期间，冻结3公司开发/2公司保留及50题。Apple/Microsoft三字段共24条事实、70处原文数值及6个已有同比结果经主代理独立重放；ProfitLoss缺失仍unknown。独立原文下载、定位/关键词检索、开放主张与逐题覆盖、模拟补查/返修及离线受监督进程已实现实验版本，最终主代理49项专项通过、0失败/错误/跳过。实际短时限杀进程验证与原失败均保留。

人工审阅包已生成，用户明确由其指定复核者，尚无人工标注结果。阶段2广泛表格/脚注语义、人工金标、真实tokenizer、完整质量/成本与真实模型验收尚未完成；阶段6正式Go/数据库/阅读接入及部署未实施，监测仍固定1.0。未调用付费模型、未复用旧scope或操作生产；未重新探测生产健康。324个原发布实现文件hash一致，历史报告、失败、审批和索引保留。结果与下一依赖见 [阶段结果](implementation/financial-evidence-milestone-results-20261028.md)。

## 2026-10-28 两家公司20题候选与审阅包完成

Apple/Microsoft各10题已从空模板推进为带真实原文的中文候选卡，仍为agent_candidate/pending。主代理独立重放20题82处引用；最终相关离线/模拟专项59项通过、0失败/错误/跳过，不与旧轮累加。复核返回表绑定候选/语料/schema三hash，评分入口拒绝候选充当人工金标，生成器拒绝覆盖历史目录；完整审阅ZIP已准备，等待用户指定复核者的实际意见。

新DOM诊断能定位82/82证据，但每题单次关键词前5实际展开仅2/20组必需对应块全部读到；仍未验证表格/脚注语义，不能当Recall或研究准确率。原候选、三轮诊断和失败保留，未使用保留测试集调参。本轮0新联网、0付费模型、0生产操作；阶段5真实评测和阶段6接入尚未实施。详见 [候选标注与交付](implementation/financial-evidence-candidate-annotations-20261028.md)。

## 2026-10-28 Apple/Microsoft 20题候选标注

来源先行候选及绑定SHA的人工审阅模板已生成，含实际期、原文DOM/原文、单位与限制；候选状态均为agent_candidate/human_review pending，不是人工金标。新检索诊断暴露完整集合覆盖缺口，未作为正式Recall或质量分；本轮无付费模型/新网络/生产调用。详见 implementation/financial-evidence-candidate-annotations-20261028.md。

## 2026-10-29 取消人工评测，继续自动化构建

用户最新指令取消人工评测环节；不再等待指定复核者或人工金标。旧pending和审阅包保留，不回填为已批准。新增自动化协议、双公告按章节取证与共享EvidenceSession；修正逐题重置搜索/读取上限的风险，核对公司和实际期间。固定类别策略未接开放模型工作流，不称研究全链路完成。

实际20题离线对照：C机械参考集合读齐2/20，未优于旧基线；B为4/20，但每题均有章节超限，20次失败保留且无截断。同公司共用run额度仅尝试2题即8搜索/12读取/20工具，其余8题逐一留作未尝试。相关62项通过、0失败/错误/跳过，主代理独立源/日志/预算审计通过；均非金融分析准确率，真实模型tokens未知。下一步按整run规划并复用已读证据，不等待人工评测、不扩大预算。未新增联网/付费模型/生产操作，未验证生产即时健康；正式接入未完成。详见[本轮实施记录](implementation/financial-evidence-automated-continuation-20261029.md)。

## 2026-11-01 单公司单任务报告候选可交付

按目标对齐方案完成Apple/Microsoft单run离线候选：已有数值底座、任务共享证据池、邻接已读包复用、闭合Planner参数实际执行、Analyst补查及模拟审核。各4模拟发送，分别7搜索/6读取/13工具与7/7/14工具，没有扩额；三项数值、局部公司解释和未确认事项进入同源网页/Markdown/ZIP。正文及审核为代理编写fixture，不是实际模型分析；整体收入/利润等解释仍有缺口。

最终相关71项通过，0失败/错误/跳过；CSS手机溢出修复后阅读3项复验，不累加。独立原文/数值/日志/hash审计、真实ZIP6成员重读、两公司1280/390及全部原文引用浏览器检查通过。保留初轮手机失败、r1源码未预冻缺口、r2固定fixture及r3非法计划失败。强制超时实际杀掉回收子进程，但账本unknown，不能恢复后重试；尚未证明跨进程恢复或Go权威预算。未联网、未付费模型调用、未操作生产，真实token与研究质量未评，阶段6正式接入未完成。详见[交付记录](implementation/financial-evidence-task-reports-20261029.md)。

## 2026-11-01 阶段2—4独立离线工程实现

新增结构解析/表格格网与实际链接、版本可比性检查、精确章节过滤及四类受限工具、可恢复缓存/检索状态，以及开放操作/补查/逐Claim审核的独立工作流。OS锁与不可覆盖日志在效应前保存额度，已收回复不重发；每步换真实新进程恢复，取消/超时/未知操作保守终止。

10份原文/712张表完成结构核对（金融表头及非显式关系仍unknown），最终两公司各4模拟发送、14总工具、4不同worker PID。90项相关测试通过，0失败/错误/跳过；独立原件/事件/hash/Schema/ZIP及桌面手机通过，真实取消/超时/并发/启动前取消与不重发通过。r3请求trace可变引用导致hash失败已保留，r4修复并重新冻结复验。

CLI仅本地模拟transport；真实tokenizer、模型研究质量/成本及scope验收未做。无网络/付费模型/生产操作，旧实现/工件及监测pins不变；生产即时健康未探测。阶段5真实评测和阶段6Go/PostgreSQL权威预算/权限集成仍未完成。实现、失败及边界见[阶段2—4记录](implementation/financial-evidence-stages234-20261101.md)。

## 2026-11-02 阶段5离线对照准备已开始

先核对上轮1392文件全部hash/大小一致，再由Terra/high构建首版、主代理修正并独立审计。新工具冻结Apple/Microsoft的共同任务、B全部Item7/8检出范围、C历史模拟实读集合与50题完整分母；未读取保留答案或运行保留检索。旧人工入口和旧流程不改，人工评测不作为前置条件。

最终r7离线包及独立来源/输入审计通过，本轮9项相关测试零失败/错误/跳过。B当前完整表格/定位表示约4.28MB/12.38MB，超过512KiB，C候选约65KB；tokens未知、供应商封装未冻结，不能认定C更优。Microsoft重复标题的逻辑完整性仍未知。首轮解析失败及r2—r6局限/构建失败均保留。

阶段5尚未完成真实研究质量/成本评测，付费包亦未达到批准即可执行状态；4run/最多24发送只是建议，不是额度授权。下一步精简重复元数据并确认完整章节、冻结真实模型/tokenizer/请求与独立scope。未联网、未发送模型、未操作生产或验证即时健康；阶段6未启动。详见[阶段5结果](implementation/financial-evidence-stage5-results-20261102.md)与[整体路线](implementation/financial-evidence-roadmap-20261102.md)。


## 2026-11-02 紧凑证据与SDK容量继续实施

四份开发候选可无损展开，真实SDK本地MockTransport与官方tokenizer数据完成实际序列化/离线计数。压缩C为Apple 55,457bytes/20,073tokens，Microsoft 59,602/21,138；两项均低于既有字节及离线输入门。B仍超限，逻辑章节完整性与服务端tokenizer等价未证明，不是可执行付费包。11项本轮相关测试与四份独立解码/wire审计通过；没有模型真实发送或生产操作。后续须确认章节/紧凑语义表示与三角色live适配再冻结独立scope，不扩大预算、不复用旧额度。详见 implementation/financial-evidence-capacity-results-20261102.md。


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


## 2026-11-14 全目录清理审计完成，未执行删除

已遍历66,344个文件/8.50GB，完成源码/合同/脚本/文档交叉审查与全库重复散列。优先可再生成候选约5.75GB；历史证据、真实模型账本、报告工件、私有配置和当前Docker资源均保护。完整分类、删除影响和A/B/C清理档位见[全目录清理审计报告](implementation/project-cleanup-audit-20261114.md)，等待用户选择后再删除。当前S7服务仍健康运行。


## 2026-11-14 深度清理完成，当前统一history入口

用户选择深度清理、项目外归档后删除、统一history入口。归档位于 `E:\pythonproject\finrun-cleanup-archive-20261114`；共归档12,949文件/2.22GB，删除可再生成36,315文件/6.00GB，独立迁移核验0错误。最终项目约1.08GB，保留约796MB现役测试夹具和Go工具链。

当前 `http://127.0.0.1:8080` 由history三容器运行，新Runtime `630d531253e3…`，免登录CDP页面验证通过。S7容器已清理、命名卷保留；`stage7_services.py` 仅作为history基础模块。Go build/test/vet通过；Python全量786项有1个依赖skip，唯一临时目录占用错误已处理并复跑相关10项通过。

注意：前15条旧研究记录中13条因命名卷及归档均缺少对应工件而返回503，未伪造或修改数据库，不能宣称旧报告全部可读。详见[验证台账](VALIDATION.md)和[归档说明](ARCHIVE.md)。
