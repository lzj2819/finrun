# Reading3正式流程实施记录（2026-10-26）

主代理批准离线阶段：正式candidate默认research-reading.3.0，沿用history-report.2.8 / protocol14及三模型角色；不修改财务计算、模型选择合同或每run6发送/600活动秒。真实runner等待gate1，生产切换等待gate2。新独立scope agent-a28-reading3-live-20261026，CN/HK/US各1run，总3run18发送；旧scope和证据不复用。

## 合同与实施顺序

正式reading3以现有完整reading底座生成blocks/evidence/coverage/charts及独立reader对象。source_report_hash绑定剔除reading/published_at并规范formal_report=false/status=validated_candidate的完整父报告；findings_hash和snapshot_hash保持，content_hash只排除自身，无sidecar parent_hash和自引用。旧reading1/2及独立reading_v3.py历史派生路径保持原逻辑和版本重建。

先补齐所有合法谓词/缺失/无可选关系/非日历财年/累计起止不明的完整块映射与实际展示，再接Python candidate/MD/ZIP、Go验证和重建、网页。每个句子绑定已获准statement和事实依据；不由表值补造新结论。对支持的全部谓词保留确定性表达，未知谓词拒绝。摘要无R1/R2时选取获准单值或说明缺口，不能编造方向。

Planner保持max4工具组和五必需槽位；加强请求中的工具组约束和明确修复反馈，不替模型改选。复用实际live-mode Worker和真实SDK本地MockTransport，增加反馈驱动返修及未批准0预留验证。先完成主机/固定Linux/Go/隔离PG和精确三市场同源导出，再冻结镜像、21载荷及新预算保护，请主代理gate1。真实结果全进入评测，三市场成功和回滚审核后才gate2。

评测汇总已有历史2.7/2.8失败与恢复，本批完成后追加；按批次版本/样本分开，不混mock/live，失败纳入分母，3样本只称冒烟。README收尾将旧全文保存并记录hash，再提供简洁入口/架构/启动与演示/边界。

## 审计

reading3原独立实现只支持真实CN所用谓词和固定最新指标，未接candidate/Go/UI；原5组Planner回复在PlanDraft的max4结构层拒绝，工具不兼容反馈已有精确路径及候选，但现local_provider只验证正常MockModel。全部历史失败保留。本记录创建时零模型/来源调用，未改生产。

## 离线阶段结果及 harness 失败（追加）

正式reader3已接入candidate默认路径、Python/Go/UI及MD/ZIP，同源父稿规范化和全部块映射生效。旧reading1/2和独立reading_v3.py历史实现不覆盖。主机52阅读+5旧sidecar通过，Go build/vet/test为221pass/123明确opt-in skip；三市场实际Python→Go MD和ZIP成员一致。host证据reading3-host-20261026T080902Z-576c3e。PG首轮未传旧reader2 fixture，总判fail（Go0并非全验收pass）；081108Z-babb9d复验200pass/22独立opt-in skip。初始专项3个测试辅助错误（facts误用属性/旧MD后缀）和Go测试引号导致一次gofmt拒绝已修，未动应用财务逻辑。

固定Agent build history-agent-image-20261026T080809Z.json为298d88ae…；Runtime history-runtime-image-20261026T081908Z.json为977a1d49…；两镜像全部打包源hash与现源码重新逐一核对一致。后续只是测试/验收/评测/文档变化，不为这些变化冒充应用重建。

原完整Linux轮080957Z-b2dd9c各批实际242基线/26Reviewer/51阅读零失败零skip，完整五mock E2E通过。finally清理Docker命令超时抛错，使整体失败且无manifest；完整日志和post-failure-resource-audit保留，不重写成pass。核查三个自有label容器均Exited0并逐个移除、PG/setup已notfound、空network移除。修runner先保存progress，逐次记录资源状态，finally异常不阻止最终manifest。首个live-gate082040Z-8b114e因test-only provider漏括号启动即失败、0预留；py_compile定位后修复。Docker小写no-such-object一度误标unknown，独立post-cleanup-audit确认不存在，改为大小写归一而非忽略超时。原失败manifest不改。

修后082349Z-b8be64九场景通过；增强detail落盘082742Z-9f0548通过；最终083054Z-c6d626增加实际终态/拒绝节点码和reading3版本断言，九项全部通过且cleanup_complete=true。正常validation/recovery/production/reading3各Planner1→Analyst1→Reviewer1、3预留；HK/US按精确反馈Planner1拒绝TOPIC后Planner2→Analyst1→Reviewer1、4预留；超五组两Planner、TOPIC→SCHEMA，忽略反馈两Planner、TOPIC→TOPIC，均NODE_ATTEMPT_LIMIT/2预留/无报告；未批准LIVE_APPROVAL_REQUIRED/0预留/0模型operation。全为真实SDK MockTransport，供应商请求为0。原三轮补充证据不相加为独立样本数。

三市场网页browser-r2.json与browser-default.json通过1280/390六尺寸、全部claim及精确依据集合、报告信息/下载/篡改拒绝、0API/异常/外网请求；默认三附录折叠截图与展开态分别保存。Connector Browser already in use发生在执行前；首个独立浏览器检查因试点折叠附录不可见链接超时，保留browser.json失败，修测试打开父details后通过。未改UI去绕过折叠行为。主代理目检US默认图通过。

评测脚本固定白名单manifest/detail/hash重算三历史批次3/3、0/3、1/3和11/0/8预留，全部失败在分母，不混mock/live。增加重复scope/run、缺市场、hash篡改和用量缺键/负数/布尔拒绝；专项3项通过。README全文精确归档与SHA256保存，新入口、架构/演示/贡献材料已编写，当前表述仍未上线。当前reading focus正在串行复验51阅读+五mock及清理；gate1包草案及独立审批proposal均approved=false，真实runner和生产切换未执行。

## Gate1执行、Gate2发布与最终收尾

主代理核对proposal329c9b…后放行gate1，另存正式批准1abd53c3…，324绑定保持。唯一真实run controller083756Z-132e59成功，3run10预留，不追加批次；完整细节见release-results。固定Linux审计首次缺cmd只读挂载而失败，后同auditor SHA/镜像补挂载通过；保留两个launch结果和日志。真实浏览器初壳顶部验收文字/硬编码3预留已仅在新reader-preview-r2修正为页尾说明与实际detail.run，原壳保留，未改冻结报告或应用。

原生产三容器在本轮之前已停止，原因未知。经主代理授权先原PG/SQL五项idle0，再原data/runtime恢复，原配置字节/ID/镜像不变；084547Z只读preflight身份A/旧三报告/health通过。Gate2 proposal023be5…另存正式批准db02744d…；085211Z切换和085219Z独立后验均pass，原卷/旧报告保持，schema10/生产2.8live及非验收预算核实。旧Runtime停止保留，私有config/pg_dump保留可回滚，未回滚；无发布附加模型或来源请求。

真实演示127.0.0.1:18935/PID14016保留；本轮多余18932/18934在核对命令行/目录后停止，原18930/18931不动。真实网页/MD六尺寸、默认/展开证据、同源性质和精确导出通过；父审目检HK1280/US390默认态通过。评测本次与历史共12行4批，独立新目录复算三个输出字节与SHA完全一致。README归档字节/哈希保留，当前入口文档更新已上线事实；无新功能扩大，未测限制仍列明。
