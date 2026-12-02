# 2.7真实验收及默认流程切换结果

2026-10-25已完成三市场真实模型验收，并将本机默认完整研究流程切为2.7、DeepSeek真实模型模式。现有库已升级到版本10。网页地址仍为 `http://127.0.0.1:8080/`，lzj仍对应身份A，原有报告/订阅和数据库/报告/缓存卷保留。

## 批准与实际用量

用户明确批准“可以调用真实模型并切换默认流程再试一下”，并补充确认独立3run/18发送预留。批准记录 `docs/evidence/agent-a27-live-approved-20261025.json`，新scope `agent-a27-live-20261025`，21份不变具体样例的新范围记录 `agent-a27-live-payload-review-20261025T070243Z-811e4a.json`。仅使用原已审阅CN/HK/US冻结财务数据，无新财务来源请求。

固定Agent镜像 `sha256:bcf6d732feb4b0b29c44caac700a484e56809df9ef8aeb08e9ea87c096c21033`，Python/提示词/样例未改。目的地 `https://api.deepseek.com/chat/completions`，模型deepseek-flash。每run仍6发送/600秒、输出393216tokens；失败计数，无自动重发或预算重置。

本轮实际3run/11预留：CN4、HK3、US4；余7发送不能创建第四个验收run。默认启用后的普通用户新建任务沿用各run原6次/600秒限制，不使用本次隔离验收账本；切换和切换后检查均零模型调用。

## 三市场真实结果

证据目录：`artifacts/validation/agent-a27-live-20261025T071316Z-b61cf3/`，原manifest为pass，Go exit0。真实验收使用与正常应用相同的Go→Worker→工具→PG→最终报告链路，在独立账本库中执行；本轮验收报告保存在该目录，未冒充或覆盖主库身份A的既有报告。

| 市场 | run | 发送/工具批 | 恢复过程 | 最终报告 |
| --- | --- | --- | --- | --- |
| CN | h_7979381686d9368ccb266e42b29714ee | 4 / 7 | Analyst一次RESEARCH_OPTION_DUPLICATE，经原精确反馈返修接受 | 12期/240指标单元、3主题、64结论、62事实、12unknown；6answered/2data_limited |
| HK | h_5fd6f1a3edb8860317e18462f7f4faf9 | 3 / 4 | Planner/Analyst/Reviewer均首稿通过 | 12期/240单元、4主题、37结论、28事实、5unknown；5answered/3partially_answered |
| US | h_04af29fed243f1639db335f416275c1e | 4 / 5 | Planner一次RESEARCH_TOOL_TOPIC_MISMATCH，经原精确反馈返修接受 | 12期/240单元、4主题、47结论、39事实、7unknown；6answered/2partially_answered |

三个Reviewer原回复都只含decisions，均首稿通过，程序绑定实际operation/父稿/目录并生成完整Review，旧hash抄写阻断没有复现。三份报告均正式发布于隔离验收库，保留unknown、数据局限和原币；允许缺失不等于研究失败，也没有为了通过而补造数据。

只读审计 `offline-audit-20261025T071700Z-f3446e.json`：11请求按源码/当时父状态精确重建并匹配trace；Analyst/Reviewer原回复接受状态、完整诊断及编译文档hash精确重放；三Reviewer关联持久化派发上下文、原operation/attempt/model_ref及父/工具ref；三正式JSON与Markdown精确重建。未修改模型回复、未将诊断衍生对象作为报告。审计本身零调用。

11回复均finish_reason=stop，无截断；最大完整请求281255B。供应商返回prompt426303、completion24114、total450417tokens，合计活动146.430979秒；这些不是费用金额。结果证明本次三个冻结样本完成，不扩大为所有公司的质量保证。

## 默认流程与升级缺口修正

1. 首次切换 `docs/evidence/agent-a27-cutover-20261025T071751Z-a80e34.json` 的健康和原报告保留检查通过，但补充检查发现现有schema9生产库缺research_model_contexts。根因为新表原先放在version6基础SQL，而Migrate对现有高版本跳过基础DDL；新建验收库测试未覆盖此升级路径。原记录不覆盖，不能将其当作最终成功证据。
2. 已通过 `agent-a27-upgrade-rollback-20261025T072108Z-c3e94f.json` 恢复原容器/配置/mock模式；没有额外模型或新来源调用。没有恢复旧数据覆盖新数据，仅回滚运行配置；当时缺失迁移尚未修改业务数据。
3. 新表改为独立 `internal/taskstore/research_model_context_schema.sql`、schema10迁移；只在version<10执行，不重放base/history DDL。新增独立数据库的实际schema9缺表→10、原run整行保持、重复升级幂等检查，既有重复迁移不锁活跃任务检查继续通过。
4. 最终Go全包 `agent-a27-go-20261025T072310Z-57e5ba/result.json` 通过；真实PG `i1-history-pg-20261025T072310Z-a9c797/manifest.json` 为170pass/16明确opt-in skip，新增升级项明确pass，临时数据库删除。固定Agent、模型合同及本轮三个真实报告未变，无第四run或重新发送。
5. 最终Runtime镜像 `sha256:b9b3782edeac5a644f9aebc58274bf1cf26558ba1239d79a06e05cd5e64dbca2`，构建 `history-runtime-image-20261025T072503Z.json`。此前f7903fb1…镜像为升级修复前中间镜像，保留证据。
6. 再次切换 `docs/evidence/agent-a27-cutover-20261025T072617Z-1afa83.json` 通过，独立后验检查 `agent-a27-post-cutover-20261025T072723Z-6fe1df.json` 通过：表存在、schema10、真实模型/2.7/生产批准旗标正确且非验收模式、网页健康、lzj身份A、三旧report对象全量相同、原卷保留、零队列/启用订阅/未完成检查。旧Runtime容器、私有配置备份及私有pg_dump保留；不在公开证据中写密钥/DSN/备份内容。

新建研究任务现在默认 `finrun-research-agent.2.7`、`research-nodes.2.7`、Worker protocol13与history-report.2.7，走Planner→确定性工具→Analyst结构化选择→程序正文→Reviewer决定→程序信封及证据校验→最终报告。已有报告不重算，旧版本按原pins保留。金融股仅展示、原币、严格unknown、期间/TTM/同比、禁止假设、四条监测规则等不变。

## 其他保护检查与清理

- 今日Docker最初未运行，PG检查 `i1-history-pg-20261025T070619Z-1d269c` 在镜像检查退出，零测试/模型；后台Hidden启动Docker Desktop后恢复。原服务三容器原本停止，按原镜像/配置恢复，记录 `agent-a27-primary-restore-20261025T071250Z-68498f.json`，未触发模型。
- 今日首个Go build超时 `agent-a27-go-20261025T070619Z-a88226` 保留fail补充记录；原因未证实，未提高240秒限额。检查器补未来超时部分日志和fail保存，复验通过。
- 新批准保护初次完整Go `agent-a27-go-20261025T071208Z-0abae1` 通过；独立PG `i1-history-pg-20261025T071007Z-cf62f1` 为169pass/16opt-in skip。验收批准与生产批准分别门控，不允许互相绕过；新scope持久幂等，与旧额度独立。
- 实际验收PG已停止，独立账本卷和忽略的私有配置保留；setup、Worker/工具及网络清理。旧scope和旧失败未改。初始切换、回滚及最终切换分别留存，不删除历史失败或伪造一次成功。

实施与来源：ADR0016、`agent-envelope-remediation-results-20261024.md`。根计划/进度/发现、STATUS及VALIDATION按阶段追加；最终证据索引同时保留真实质量通过及旧库升级修正过程。
