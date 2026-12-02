# Reviewer 修正版 2.6 实施与验证结果

已按用户批准完成独立2.6版，并落实单独确认的终止政策：Reviewer要求返修后，分析语义未改变时停止run，保留未解决原因，不自动通过、不增加仲裁Agent或预算。已经完成主机、数据库、固定Linux、真实容器受控模型、容量及网页验证；尚未使用新的真实模型额度，默认流程未切换。

## 具体问题与修复

| 2.5具体问题 | 2.6处理 | 验证依据 |
| --- | --- | --- |
| 符号问题附带不可比局限，Reviewer混淆目标可比性；错误反馈无允许值 | 提供逐目标review_contract、明确comparability枚举、合同hash及精确allowed/关联路径 | 原13份Analyst/Reviewer回复在2.5精确重放；新增合同与反馈依赖回归 |
| coverage_missing无具体缺失事实，已记录unknown被泛化要求返修 | 每个fail有目标内事实/结论定位；coverage_missing必须对应真实missing；selection_bias可要求补选明确合法关系；不可自动修复的证据疑问定位停止 | unknown局限与遗漏分离、错题/未知/已选选项拒绝、有效补选和定位停止完整图 |
| CN/HK返修后整个编译稿hash不变，仍再次付费审查 | 语义hash忽略编号/顺序/主题搬移；无变化RESEARCH_REVISION_UNCHANGED，变化但动作未完成RESEARCH_REVISION_UNRESOLVED，均在复审前终止 | 无变化/编号作弊/无关待核实变化四发送停止，无最终报告；有效补选含Planner修正在六发送内完成 |
| Reviewer没有安全上稿，返修缺少原位置 | 程序索引及检查编码，绑定当前完整稿、合同和源模型工件；精确反馈；未知ID计数不回显 | 正确反馈四发送完成，故障反馈五发送失败；返修暂停恢复、跨绑定/索引/恶意额外字段/越界拒绝 |
| 待核实理由只有通用enum，实际依scope子集校验 | 首次scope.allowed_missing_evidence与编译校验共用同一函数 | 真实范围理由合同和原错误回归 |
| 80字符编号＋192结论＋64待核实请求组合超过512KiB | 六项检查共享规则；statement目标隐含自身ID；局限引用完整facts；Reviewer只省略重复selection，保留全部正文、事实、问题、局限、工具回执及完整稿hash | 完整长编号边界、21容量场景；完整请求最大494764B |

语义与金融边界保持：原币、unknown、原公式和期间政策、完整逐期M2/TTM/同比附表、四条确定性监测规则、金融企业展示限制、禁止假设和经营原因猜测。没有新来源、框架、依赖或通用shell工具。保留最多八主题/96事实/192结论/200审查目标、请求512KiB/响应2MiB/效应16和32MiB、输出393216tokens、每run六发送/600活动秒、节点次数及共享修正预算。

研究包research_v26、prompt research-nodes.2.6、effect research-effect.2.6、报告history-report.2.6、Worker protocol12。Go准入/版本固定/工具/模型账本容量/检查点/报告绑定/追踪及Web读取已经接通。新开关默认关闭；本轮尚无2.6独立live批准，live零派发。旧2.5 Python/提示词、失败/报告和三个run十六次预留不改。

## 最终验证

| 检查 | 结果与证据 |
| --- | --- |
| 完整主机 | 310项、零fail/error/skip；`artifacts/validation/agent-a26-20261024T113849Z-b06c61/manifest.json` |
| 构建脚本补充 | 10项重复检查通过；`agent-a26-build-followup-20261024T114612Z-279286`；只覆盖之后的本机Docker复制上限及打包路径，不与310累计 |
| 公共合同补充 | 29项重复检查通过；`agent-a26-contract-followup-20261024T114811Z-007418`；修复共享effect schema残留旧工具前缀，并校验实际固定工具请求与执行器，不与310累计 |
| Go全包 | build/vet/test通过，包含Web来源hash；`artifacts/validation/agent-a26-go-20261024T113849Z-7212c0/result.json` |
| 真实独立PG | 158pass、零fail、13明确opt-in skip；`i1-history-pg-20261024T113113Z-114941/manifest.json`，临时PG删除 |
| 固定Linux | 224项既有回归＋26项Reviewer专项，均零fail/error/skip；受控容器manifest及两组LINUX_RESULTS分别记录，开发jsonschema检查在主机执行并明确排除 |
| 实际Go/Worker/工具/PG，受控模型 | CN暂停恢复、HK、US、CN未知结果、CN取消五场景通过；`agent-a1-acceptance-20261024T114456Z-ae9c92/manifest.json`，容器/网络已清理 |
| 容量 | 21场景；`docs/evidence/agent-a26-capacity-20261024T113843Z-25af30.json` |
| 网页 | 七个离线场景、零请求/错误，桌面/手机截图目检；`agent-a26-browser-20261024T114438Z/manifest.json`，fixture f1503262；旧2.2兼容、未审查文本过滤、惰性文本和中文停止原因 |

最终镜像 `sha256:b96db8a7d71ad95fa46a488d5161a4359aeeafc6144d7fed30ea097911e2b714`，构建证据 `artifacts/validation/history-agent-image-20261024T114413Z.json`。打包Python/提示词及依赖闭包哈希固定，无构建联网。

容量最大值为：Planner50243B、Planner返修71915B、Analyst177028B、Analyst返修202526B、Reviewer481453B、Reviewer返修494764B、审查后Analyst返修233253B；Analyst上稿22170B、Reviewer上稿9396B、反馈16242B；候选完整输出902053B。均是canonical JSON字节，不是供应商token或实际费用。不存在合法追加选项的合成场景明确标记无可执行补选返修，不伪造revise来走流程。

## 中间问题与证据保留

1. 最初Reviewer压缩行在严格tuple模型中不接受JSON数组，改为仅行容器允许list转tuple，其余枚举/字段仍严格；测试模型误用字符串切分识别Reviewer角色，改为显式映射后完整图通过。首轮失败不当作模型质量证据。
2. 初次Go记录脚本/测试复制把sha256误写为sha266，已修正，后续完整Go检查重新执行。最初309项主机及98741a54…镜像为容量优化前结果，保留为中间证据。
3. 两次隔离PG在5秒Docker冷exec就绪检查超时，零测试、容器删除，原fail保留。只将验证启动探针设为15秒，既有Go测试及生产时间预算未改。
4. 中间镜像构建复制在30秒超时，`history-agent-image-20261024T113950Z.json`保留fail。只将本机构建文件复制设为90秒，并记录23060480字节、成功复制14.849秒；不扩大测试或Agent限额。10项补充检查及实际新镜像构建验证此后续变化。
5. 首次合并Linux测试300秒超时，`agent-a1-acceptance-20261024T113435Z-6d2c96`保持fail。最终分为既有224项（原300秒）和新增26项（150秒）；不减少模块或提高原看门狗。补充TimeoutExpired脱敏部分日志保存，避免后续超时没有定位证据。
6. 310项后公共effect-request schema审计发现工具前缀仍为research25_；仅修JSON Schema及现有测试断言，运行镜像代码原本为research26_，29项补充回归通过。最终审计明确310源码中的三处后续差异及两份补充证据，不覆盖历史hash。

## 真实验收与发布边界

最终21份可审阅样例：`docs/evidence/agent-a26-live-payload-review-20261024T114506Z-bcdb03.json`，绑定最终b96镜像及既有沪深/港股/美股冻结财务输入。包含逐目标规则/覆盖证明、合法选项、定位异议、结构化选择、程序编译稿、逐项审查及三个节点的安全返修上稿。样例为程序/受控模型构造，不能冒充本轮供应商输出。

拟申请独立新三个run／十八次发送预留，每run六次／600秒，输出393216tokens，失败计数、不退款，目的地 `https://api.deepseek.com/chat/completions`，模型deepseek-flash。2.5三个run已用完，余两次发送不能用于第四run；本轮实施授权未增加真实模型额度。旧样例113449Z-a54a15属于中间镜像，不用于最终批准。

默认切换授权已有，仍以完整三市场真实质量通过为门槛，不重复询问该授权。原服务检查 `docs/evidence/agent-a26-release-gate-20261024T114638Z-4f477a.json`：原三容器/镜像/数据库与报告卷及mock配置不变，网页健康、身份A登录可用，三旧报告与原始验收对象全量相等，零启用订阅/未完成检查，未切换默认或更新基准。2.6受控验收通过不等于真实模型质量通过。

设计：`docs/implementation/agent-reviewer-remediation-plan-20261024.md`；决策ADR0015；每阶段追加STATUS/VALIDATION/task_plan/progress/findings，不覆盖历史证据。


## 2026-10-24 2.6 P5完成（真实质量失败），P6未达到门槛

新批准3run/18预留已执行，实际3run/15预留，三个Planner/Analyst首稿通过、九Reviewer误填审查合同hash被拒，零报告。原始manifest agent-a26-live-20261024T121434Z-736c53保持fail，离线审计121827Z-528e32精确重放。P5执行与定位完成；P6完整三市场质量门槛未通过，默认切换既有授权保留但本轮不执行。原网页/报告/订阅保留检查121840Z-c4e41d通过，账本保留/验收资源清理。后续建议先分离程序绑定信封与模型审查内容，详见docs/implementation/agent-reviewer-live-results-20261024.md；不自动复用余3发送或启动新版本验收。
