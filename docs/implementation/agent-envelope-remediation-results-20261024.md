# 2.7 程序绑定审查信封交付结果

已按用户批准完成独立2.7实现及离线/隔离验收。Reviewer模型只返回审查决定，程序生成身份、hash、总体状态及来源。已能在真实Go/Worker/工具/PG和受控模型中完成三市场正式报告；本轮零供应商调用、零新财务来源请求，不把受控结果当作真实模型质量通过，尚未切换默认流程。

## 1. 实际修改

新增 `python/finrun_agent/research_v27`、`prompts/research-v2.7`、Worker protocol13和对应共享schemas。工作流、提示词、效应、报告分别为2.7，新开关默认关闭，未批准的live在任何操作/预留前拒绝；2.6完整Python/提示词、原失败和旧版本恢复保留。

| 层 | 改动及作用 |
| --- | --- |
| 模型合同 | `ReviewSelection`只有decisions。模型额外提交binding、schema_version、findings_hash、review_contract_hash、status、source均拒绝，不静默覆盖。 |
| 程序编译 | `reviewer.compile_review`生成完整Review：当前快照、完整父稿hash、重建合同hash、状态和source。stop优先于revise，全部accept才pass。 |
| 派发持久化 | Reviewer请求hash同时包含snapshot、完整request、两父节点ref及工具ref。Go验证已完成父操作，保存内容寻址上下文，`app.research_model_contexts`先不可替换绑定，再沿用原子模型预留。 |
| 接收来源 | 按run/step/input_hash/result_ref关联原已完成且退出的operation，保留原operation/attempt身份；Go验证父ref，固定Python效应验证源model_ref/step/父ref及派发语义投影，不使用恢复时的新稿。 |
| 错误分流 | `RESEARCH_MODEL_CONTEXT_MISMATCH`直接停止；目标缺漏、错误适用性、异议引用等才走有限内容返修和有界安全上稿。 |
| 输入和追踪 | Reviewer输入去掉需抄写的程序身份/hash，完整metadata保存在程序工件/trace。安全上稿向模型仅投影结构和行索引，仍先在程序侧校验绑定。 |
| 最终报告 | 重新验证全部文档及工具；Review.source的父节点/工具/model引用与候选metadata一致。JSON、Markdown、网页继续使用同一程序正文。 |

程序绑定代码在 `internal/runtimeapp/research27_binding.go`，持久约束在 `internal/taskstore/research_model_context.go`及schema.sql。原始响应和完整编译Review分别保留，source记录operation_id、原attempt_id、model_step、model_ref、request input_hash、context_ref、selection_hash及父/工具ref。

本轮仍是一个规划/分析/审查工作流，没有新增仲裁或多Agent框架。原币、unknown、严格期间/口径、M2/TTM/同比、禁止假设、四条规则、金融股仅展示、6发送/600秒及节点/返修次数全部沿用。

## 2. 验证结果

| 验证 | 结果与证据 |
| --- | --- |
| 完整主机 | 330项，零fail/error/skip；`artifacts/validation/agent-a27-20261024T125112Z-e88a07/manifest.json`，全部来源hash未变。含旧310项及新12合同/8完整图。早期9项、后续12项和8图是重复开发检查，不累加。 |
| Go全包 | build/vet/test通过，`agent-a27-go-20261024T125310Z-e0d37a/result.json`；含最终网页来源hash。早期124149Z-c752a3保留。 |
| 真实独立PG | 167pass、15明确opt-in skip，临时PG删除；`i1-history-pg-20261024T125000Z-7d40eb/manifest.json`。检查不可替换绑定/幂等/授权、精确已完成operation与父稿、无上下文零发送；15个跳过不冒称已运行。 |
| 固定Linux | 224旧基线＋26Reviewer＋18信封专项，共268项，零fail/error/skip。主机jsonschema开发检查明确从Linux排除，在主机执行；三批看门狗300/150/150秒。 |
| 实际容器受控 | CN暂停恢复/HK/US/CN未知/CN取消五场景全部通过；`agent-a1-acceptance-20261024T125310Z-bde028/manifest.json`。三报告各3发送，未知和取消各1预留无报告；检查点/权限/清理通过。 |
| 报告重建 | 三份已发布受控JSON精确重建、审查来源与父/工具/model引用通过；`report-rebuild-20261024T130009Z-3907c3.json`。Markdown导出可用由Go检查，另存程序重建Markdown；没有把重建文件宣称为与原导出逐字节比较。 |
| 容量 | 24场景；`docs/evidence/agent-a27-capacity-20261024T125202Z-4d7abb.json`。包含本轮2.6三实际计划和长ID/192结论/64待核实请求/200目标等边界。 |
| 网页 | 七个隔离离线场景通过、零请求/异常，桌面及手机截图目检；`agent-a27-browser-20261024T125311Z/manifest.json`，fixture e8b5cdfb。八主题、待核实问题、不溢出、未审查文本过滤、惰性文本、旧2.2兼容及既有停止原因。 |

最终Agent镜像：`sha256:bcf6d732feb4b0b29c44caac700a484e56809df9ef8aeb08e9ea87c096c21033`，构建证据 `artifacts/validation/history-agent-image-20261024T125129Z.json`。依赖及源码从已检查的本地内容构建，没有构建联网。

容量最大值：Planner50367B/返修72063B，Analyst177152B/返修202674B，Reviewer479376B/返修492122B，审查后Analyst返修234061B；完整Review64387B、候选902936B、候选效应输入640096B。原512KiB请求、2MiB模型响应、16/32MiB效应边界保持。容量是canonical字节测量，不代表供应商token或金额。无合法冗余选项的场景不伪造追加返修。

## 3. 失败基线与行为证明

`contracts/fixtures/research-2.7-envelope-regressions.json`固定2.6原15请求hash、原回复字节和父稿/工具/拒绝工件，2055426B，sha256为 `7613d1434fbc1f6cdec846aa457fbfb260675e9409d1570380fe95abc5cabd7f`。

旧15请求按固定2.6源码精确重建，九Reviewer仍因原错误hash拒绝。新版离线只取其decisions并由程序生成信封后，九份判断均通过当前合同；这是离线内容兼容证明，旧真实run未被追认成功，原回复、预算和fail manifest未改。

完整图证明：正常3发送；精确反馈＋安全上稿4发送成功，丢弃反馈5发送失败；有效补选5发送并将新Reviewer绑定新父稿；无变化/仅改编号4发送停止且无第二次Reviewer；身份错误3发送停止不付费修身份；暂停恢复保持原冻结数据、完成回调丢失复用原预留、未知结果不重发。真实容器另证实取消与未知结果不发布报告。

## 4. 中间问题保留

1. 第一轮新增PG测试漏配ModelName，无法生成合法版本pins，`i1-history-pg-20261024T124149Z-64ff82`保持fail。修复测试助手deepseek-flash配置。
2. 第二轮新上下文外键阻止旧清理顺序，旧助手在Rollback前pool.Close，持有事务连接导致挂起；`i1-history-pg-20261024T124453Z-11fd8a`保留timeout。仅终止本轮匹配工作区工具链/命令行的Go及测试子进程，临时PG清理，正式服务未动。该轮原manifest未保留部分输出，不能把0条记录称为0项执行。
3. 已修复两个隔离助手先删上下文、先Rollback再Close；检查器新增Go110秒内部看门狗（外层仍120秒）并保存未来超时部分日志，未提高Agent或测试预算。第三轮PG通过。
4. 开发脚本对UI版本清单路径的假设被断言中止，已定点续接。新增错误文案单独注册，保留原浏览器脚本标记兼容。未改财务呈现逻辑或掩盖原失败。

## 5. 真实验收及原服务边界

最终镜像对应21具体发送样例：`docs/evidence/agent-a27-live-payload-review-20261024T125311Z-3fe8e3.json`。仍仅既有CN/HK/US冻结财务数据、计划/选项/证据/审查规则/安全返修；Reviewer模型只返回decisions，程序生成来源metadata会随已验证审查稿进入Analyst返修输入。样例及占位operation来源明确为受控构造，不是供应商或真实操作记录。

本轮没有获得2.7真实额度，未调用DeepSeek，未创建或重置新的live账本，也未复用2.6余3发送。若要真实验收，应向同一已列目的地申请独立3run/18预留及具体新载荷批准；旧默认切换授权继续有效，但先过三市场真实质量门槛。

原服务检查 `docs/evidence/agent-a27-release-gate-20261024T125525Z-b0040b.json`：原三容器/镜像/卷/mock配置保持，网页健康、lzj身份A登录正常，三旧真实report对象与原证据全量相同；零启用订阅、未完成检查和排队任务。最后2.6真实账本仍停止保留；本轮受控验收容器和网络清理，无订阅基准或正式报告改写。

计划 `agent-envelope-remediation-plan-20261024.md`；架构决策ADR0016。各阶段已追加根计划、进度和发现；最终统一追加STATUS/VALIDATION及交付索引，所有旧证据保留。
