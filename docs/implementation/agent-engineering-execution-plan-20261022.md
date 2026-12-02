# Agent 工程逐步执行计划

日期：2026-10-22，Asia/Shanghai。依据：2026-10-21 设计及用户后续两项明确决定；用户现已要求制定执行计划并从第一步执行。

## 已确认范围

继续使用 Go Runtime + 已锁定 LangGraph；先单 Agent 工程改进，之后同预算比较最多两个专业子 Agent。仅使用现有财务数据；每 run 最多 6 次模型发送预留、600 秒累计活动时间。报告只含事实、有证据支持的解释、待核实问题，不输出假设，也不能借问题暗示未知原因。已有金融股展示限制、原币、严格 unknown、映射版本和确定性四条监测规则继续有效。

## 执行步骤与验收

| 步骤 | 工作及交付 | 进入下一步的依据 | 当前状态 |
| --- | --- | --- | --- |
| 1 / A0 | 固化源码和离线基线；设计研究计划、发现、审查、报告合同；建立案例及验收矩阵 | 可重跑的基线、正反合同样例、明确的现有能力与缺口；区分实际通过和未来验收 | 已完成（本节末有结果） |
| 2 / A1a | 实现版本化节点合同、公共约束及 Planner/Analyst/Reviewer/Writer 提示词 | 参数、引用、无假设政策和预算分配离线回归通过 | 已完成（离线合同/请求构造） |
| 3 / A1b | 将现有数据投影为任务工具；加入期间/指标选择及注册表约束 | 固定快照、枚举参数、unknown 与数值重算通过；不增加公式 | 已完成（离线工具/协议/适配） |
| 4 / A1c | 实现标准版规划→工具→分析→审查→报告工作流 | Go 全局许可、预留、未知结果不重发、取消和恢复不退化；最多 6 次发送 | 已完成（受控图/固定协议/Go接入；固定镜像端到端在第6步） |
| 5 / A1d | 增加本地 trace、步骤展示和新版报告适配 | 版本/调用/证据/审查问题可追溯；旧报告原文保留；不发送云追踪 | 已完成（本地摘要/报告适配/离线浏览器；未部署） |
| 6 / A1 验收 | 完成离线、mock、真实 PG/Docker 验证；准备具体真实模型载荷及总预算 | 分层证据齐全；真实模型须对具体载荷与额度另行确认 | 真实3run/11预留已执行：1个程序通过、2个失败；发现语义缺陷，未通过总体验收，待整改复验 |
| 7 / A2 | 两个专业子图串行实验，相同输入和总预算对照标准版 | 硬约束零错误，质量/成本/时延有证据；无收益则标准版仍默认 | 待执行 |
| 8 / A3 | 完成正式研究/报告/监测端到端接入和交付 | 新报告不影响四条确定性规则及基准；旧记录保全；默认切换与回退可核验 | 待执行 |

步骤 5 先提供可验收的报告适配，步骤 8 才完成最终默认接入。后续步骤依赖前步产物；本次首先完成步骤 1，不将后续待执行项标为完成。

## 第一步的实施范围

1. 读取现有源码、合同、测试及冻结样例，保存相关文件 SHA256。
2. 运行既有历史数据、指标、报告和工作流测试，注明主机依赖跳过。
3. 在 `contracts/drafts/agent-research-v2/` 写候选合同与合成示例；不注册到当前发布入口。
4. 建立至少 24 项评测矩阵，明确数值/权限/生命周期的现有测试与新分析能力的未来验收；给候选合同加入正反测试。
5. 保存命令结果、基线产物、局限及 hash，追加 STATUS/VALIDATION/规划记录。

## 行为与质量验收原则

- 自主规划可观察为：根据覆盖与异常选择问题、期间和工具；说明证据不足并停止；不用固定全工具调用冒充规划。
- 审查可观察为：逐条指出引用/解释问题，必要时消耗剩余额度修正；不得为得到通过而新增发送。
- 数值、币种、期间、证券、归属、公式和引用绑定要求零错误。自然语言的证据支持另作人工抽查，不能仅凭 JSON Schema 或另一个模型通过。
- 同预算对照分开发示例与保留案例，记录 token（有返回时）、发送预留、活动耗时、有效与重复工具调用、修正和失败。
- 新金额公式、阈值、数据源、额外模型预算或对外数据目的地不随本计划自动增加。

## 进度与证据规则

每步追加日期、变更、命令、结果及限制；旧失败、样例和阶段证据保留。源码基线 hash 只证明对应时点的文件，不将旧验证冒充新实现通过。主机、mock、真实数据库/容器和真实模型分别报告。

## 第一步开始记录

- 当前源码仍使用 `finrun-history-agent.1.0` / `history-claims.1.0`；已核对当前报告禁止非空 hypotheses。
- 初次 rg 将 Windows 通配符放入路径参数导致错误，并引用了不存在的 `test_contracts.py`；后续改用目录配合 `-g` 和真实文件名，不重复错误命令。
- 研究计划/Finding/Review/报告是独立候选合同，A0 的结构验证不代表运行时授权、证据语义支持或完整工作流已实现。

## 第一步完成记录

- 完整交付说明：[A0 合同与评测](agent-engineering-a0-contracts-and-evaluation.md)。候选目录 `contracts/drafts/agent-research-v2/`；可重跑脚本 `scripts/agent_a0_baseline.py`。
- 最终离线证据 `artifacts/validation/agent-a0-20261022T081745Z-000b2b/manifest.json`：候选合同/矩阵 11 项、财务/既有合同 14 项、历史来源/缓存/worker 36 项、受控历史图 3 项，共 64 项通过，0 fail/error/skip。现有 Python 版本/包版本记录在 manifest；固定 Linux 镜像尚未验收。
- 38 场景矩阵：29 项关联检查 passed，4 项 Go/数据库检查 not_run，5 项新能力 not_implemented；不能称 38 项全部通过。A1 的上下文/语义校验尚未实现，C10 仅验证结构检查的明确边界。
- 现版合成基线保存到 `current-behavior.synthetic.json`，包括现有指标/规则/补充工具、有效观察与四类实际拒绝样例。不是应用正式报告。
- 首轮全量主机检查在 Windows asyncio socketpair 创建阶段卡住，已中止；随后有界分组检查保存超时堆栈。允许本地 socketpair 后全部相关离线测试通过。旧日志及失败证据保留，未宣称该首轮全量检查通过。
- 无生产代码、服务、依赖、数据库、正式报告或监测基准变更，无真实数据源请求或模型调用。下一步为 A1a，接入可执行节点合同与提示词；候选合同结构通过不表示该步完成。

## 第二步完成记录（2026-10-22 追加）

- 交付说明：[A1a 节点与提示词](agent-engineering-a1a-nodes-and-prompts.md)。已实现独立 v2 节点合同、严格类型/快照/引用/审查/布局校验、完整上游工件 hash 绑定，以及六份版本化提示词和纯请求构造。
- Writer 仅组织章节和获准引用，不重写金额/正文；Review 分别接受事实、解释、待核实问题。A0 草案和原证据不改。
- 原镜像脚本只收集顶层 py，已补齐 Python 子包和 Agent 提示词资源打包，并以临时目录和隔离子进程验证导入。未实际构建/切换镜像。
- 最终 `artifacts/validation/agent-a1a-20261022T083700Z-73906c/manifest.json`：100 项通过，0 fail/error/skip（新节点/提示词/打包36，旧草案11，财务及共享合同14，历史数据36，旧受控图3）。A0 记录的既有 Python 与草案文件 hash 无变化。
- 早期 unknown 用例构造错误、隔离子进程依赖可见性错误及诊断均已记录，失败和中间成功日志保留。主机包与固定 Linux Agent 锁不同，未宣称容器/真实 PG/模型验收。
- 无假设政策由封闭类型/提示词及后续语义审查共同约束；程序引用校验和文本数字检查不证明全部自然语言语义正确。旧 v1 不一致反馈不在本步改写，以免改变冻结请求。
- 第 3 步 A1b 待执行：固定快照数据投影、注册表和期间/指标参数化工具。当前服务、默认图、数据库、正式报告和监测基准未改，无真实来源请求或模型发送。

## 第三步完成记录（2026-10-22 追加）

- 交付说明：[A1b 固定分析工具](agent-engineering-a1b-fixed-tools.md)。四种标准库工具、只读注册表、快照/领域/期间/指标参数校验、协议与 Agent 侧准备和结果回放已实现。
- 原二十基础指标和六个已有补充指标逐期索引，最多三百一十二项；不新增金额公式、阈值或来源。financial_context 只投影选中指标的实际依赖，历史层十七字段仍保留。
- Planner 可接收真实注册表说明；Analyst/Reviewer 需同一会话且已重放核对的工具结果，Writer 仍只组织获准引用；整个结果包括上游绑定和确定性引用。
- 最终 `artifacts/validation/agent-a1b-20261022T090131Z-e0cd86/manifest.json`：135 项通过，零失败/错误/跳过。新增工具35、节点/提示词36、旧草案11、财务/共享合同14、历史数据36、旧受控图3。此前两个较小范围通过记录保留，本步无失败测试。
- 旧 v1 代码、计算模块和 A0 草案 hash 未改；v2 上下文数量/派生金额长度、请求构造及验证脚本按本步需求调整。原始金额长度与财务公式保持，现金流差额使用既有 Decimal 精度避免截断。
- 尚未实际派发禁网 Docker 或接 Go 预算/许可/恢复；未修改服务、依赖、数据库、正式报告或监测基准，无真实模型/来源请求。第 4 步 A1c 为完整标准版流程和 Go 边界接入。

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


## 2026-10-23 2.2 真实验收完成：未通过

已按用户新批准执行独立scope agent-a22-live-20261023，固定镜像4c6c28a4…与21样例hash匹配。最终三个run、12次发送预留，无报告，未进入Reviewer；失败不退款，剩六次发送上限不授权第四run。CN h_00cf33a5e291983022951c78e320b42b：92指标/8工具批、4预留/139.109245活动秒；HK h_69df7077ef8cdb5c009e5b6170878355：84/8、4/154.278554；US h_84e7e799435ea1844615070bde3e7db5：39/6、4/94.130680。三Planner首次通过，22批工具完成，12模型响应均stop；Analyst6763–13113 completion tokens完整，三个请求分别223305/187289/92938字节，无旧容量/并集/4096截断失败。

失败均为Analyst合同：CN数字正文、解释11/9条超8；HK禁止词正文、数字正文、解释9条超8；US数字正文、unknown非局限解释、数字正文。每run1Planner+3Analyst，先触发节点最多三次限制而非六发送总额耗尽，终态RESEARCH_CORRECTION_EXHAUSTED。逐项只读离线审计还发现绑定并集不一致、多指标可比组混用、unknown混入比较，首错会掩盖其它错误；US底层RESEARCH_INTERPRETATION_UNKNOWN_DATA被白名单折成NODE_REJECTED。不能仅消除数字/条数错误就声称语义修复。下一轮优先日期/标签/绑定的程序编译与逐项具体反馈，不自动放宽合同。

供应商prompt567374/completion96535/total663909 tokens，不是金额；累计387.518479活动秒。原运行artifacts/validation/agent-a22-live-20261023T065504Z-ab2b68/manifest.json保留fail/Go exit1；诊断offline-diagnostics-20261023T070524Z.json，前两版诊断保留。所有原工件与受验Python/Go hash核对。执行前Go全包build/vet/test通过agent-a22-live-go-20261023T065436Z-1380b4/result.json；隔离PG i1-history-pg-20261023T065359Z-2d9254：131pass、零fail、6明确opt-in skip。本轮live由独立批准执行覆盖，临时PG删除。

setup/Worker/工具及网络清理完成；独立账本PG停止，保留卷和忽略私有配置；只读Docker复核PG=false、零本部署Worker/工具。没有新财务来源请求、正式网页/数据库/报告/监测基准变更或旧scope重置。未进行第四run、自动重跑或新2.3合同修改。默认切换、双Agent及真实完整质量仍待验收。

交付docs/implementation/agent-capacity-live-results-20261023.md；结果docs/evidence/agent-a22-live-outcomes-20261023T070703Z-b4b3f6.json；最终索引docs/evidence/agent-a22-live-delivery-20261023T070703Z-b4b3f6.json。旧2.0/2.1失败与2.2离线成功证据继续保留，不能混称本次真实成功。


## 2026-10-23 2.3 详细整改设计（尚未实施）

用户请求详细修改方案，并确认“结构化结论＋程序生成正文”“最多8展示主题＋内部原子结论，内部上限实测后定”。交付docs/implementation/agent-structured-remediation-design-20261023.md：原子事实/合法scope、模型结构选择、确定性编译、问题answer_contract和覆盖账本、Reviewer同稿审查、多错误安全反馈、独立版本与D0–D7验收计划。保持6发送/600秒、节点尝试上限、来源/公式/unknown/可比政策，不引入新框架或提高token。只读重建三市场计划范围：92/84/39指标与19/21/20指标组，原失败及交付索引hash核对不变。设计证据docs/evidence/agent-structured-design-20261023T071458Z-f311e7.json。本轮未改运行源码/schema/提示词，未运行测试、真实模型或部署；不能把设计或用户的两项形式决定当作实施/真实调用/默认切换批准。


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


## 2026-10-23 Planner修正版2.4 P0–P4完成（真实调用待新批准）

用户批准按详细方案实施，已完成独立research_v24/提示词/schema、protocol10、新准入默认关闭且live派发拒绝。专用FinancialMetricRef＋当前312引用enum；原生计划预检精确收集143引用格式、7主题、2工具范围、6既有停止条件错误；工具候选指向tool字段并标related_path，不伪装成指标候选。完整诊断、按类型计数、32项/16KiB反馈、安全上稿/来源模型工件、快照专门化schema hash和未解决链接均已接通。原币/unknown/公式/禁止假设、六发送600秒和节点次数不改。

最终主机artifacts/validation/agent-a24-20261023T090553Z-57fcff/manifest.json为256pass/零fail-error-skip；固定Linux200pass，真实Go/Worker/工具/PG mock五场景及清理通过：agent-a1-acceptance-20261023T090856Z-b97078/manifest.json。最终镜像sha256:ceb63eef5c80b5a97718c3f9f40cdc69002cd7908a43c4ee5bc2778bb119ce02，history-agent-image-20261023T090603Z.json。Go全包build/vet/test通过agent-a24-go-20261023T085624Z-d5d965；独立PG i1-history-pg-20261023T085624Z-63236c为144pass/零fail/9明确opt-in skip，临时PG删除。

反馈驱动完整图正确反馈四发送完成，丢失反馈两发送失败；修正上稿暂停恢复/原快照保留。初期schema缺文件、Go注册/版本读漏接、测试独立导入路径问题及停止的冗余中间主机验证记录均保留；最终重新冻结并验收，未扩大生产限额/测试看门狗。

容量13场景docs/evidence/agent-a24-capacity-20261023T090610Z-d02f89.json：Planner50214B、返修70731B，最大完整请求356354B，192结论/200目标边界及完整报告输出818499B均通过。六个离线浏览器场景和截图agent-a24-browser-20261023T0900通过，最终编译fixture与受浏览器检查fixture字节相同。上稿/诊断schema还独立核验六原回复的18个完整/页/上稿对象。受控结果不是供应商输出或质量/费用证明。

交付docs/implementation/agent-planner-remediation-results-20261023.md及ADR0013；最终21份样例docs/evidence/agent-a24-live-payload-review-20261023T090856Z-307f2c.json。交付审计匹配419文件，旧2.3镜像86项Python/提示词全部不变，旧六原回复/原请求hash一致，旧fail和账本不改。本轮零真实模型/新来源请求，正式默认入口、报告和监测基准未切换。此前三个run已用完，旧余12发送不可用于第四run；新真实3run/18预留需另行批准及独立scope绑定，默认切换/双Agent后置。


## 2026-10-24 Analyst修正版2.5 P0–P4完成（真实模型待新额度批准）

按用户批准完成独立research_v25、program-owned逐题合法option_id与动态enum、严格逐题覆盖证明、程序导出重复关联及状态、精确反馈/覆盖账本、Analyst安全上稿/源工件和protocol11。最多8主题/96事实/192结论/200审查、原数据/公式/币种/unknown/禁止假设、Go6发送/600秒及节点次数不变。旧2.4的106项Python/提示词源码、原9失败及3run/12预留保留，不复用余6发送创建第四run。2.5默认关闭且live缺新绑定明确拒绝；已取得的默认切换授权继续有效，仍以完整质量通过为门槛。

主机agent-a25-20261024T075156Z-4864b2为282pass/零fail-error-skip（旧256+新26）；最后补充登记analysis_compilation/draft_view_capacity两个schema阻断枚举及合同断言后，受影响54项tools/effects/Analyst回归通过：agent-a25-contract-followup-20261024T080158Z-5bb131。54为重复项，不与282累加；最终审计明确仅这两个文件差异，运行Python/镜像代码不变。首轮缺schema $id失败agent-a25-20261024T074251Z-f355ce保留。

最终镜像sha256:b1563d5c059194a31a24c47eebcbc4abf08863f1cb137e609bbf1f8892245e84，history-agent-image-20261024T075019Z。锁定Linux224pass/零fail-error-skip，真实Go/Worker/工具/PG受控五场景及清理通过：agent-a1-acceptance-20261024T075137Z-cdbffb；主机开发jsonschema检查明确在Linux排除、在主机执行。Go全包build/vet/test agent-a25-go-20261024T074251Z-b49d68通过；独立PG i1-history-pg-20261024T074455Z-2ff2a4为151pass/零fail、11明确opt-in skip，临时PG删除。

原9回复在2.4继续拒绝；154处错误目标组合均不在2.5合法选项目录内。正确反馈+安全上稿四发送完成报告，故障反馈四发送失败；返修暂停恢复、错绑定/未知选项/额外指令/状态及正文篡改、遗漏与真实数据限制区别均覆盖。全局超限不截掉原回复，完整诊断/原工件保留；合法192项与64待核实问题安全上稿用question_index完整表示在24KiB内。首轮局部变量遮蔽、schema枚举/测试前缀和长ID上稿边界问题均记录，早期镜像074707Z保留为中间产物，未加大限额或隐瞒失败。

容量17场景docs/evidence/agent-a25-capacity-20261024T075224Z-a47ffa：Planner50243B/返修71339B、Analyst163918B/返修188840B、Reviewer358007B、审查后分析返修208306B、完整候选828439B；上稿22157B、反馈16161B，均低于既有上限。六个离线浏览器场景agent-a25-browser-20261024T075238Z通过，桌面/手机截图目检、零请求/异常，受验fixture与最终a0927503字节同一。以上均为受控结果，不是供应商质量/费用证明。

最终21发送样例docs/evidence/agent-a25-live-payload-review-20261024T075225Z-91c35b，绑定最终镜像及既有三市场冻结财务数据，新增逐题选项/精确覆盖/Analyst上稿。交付结果docs/implementation/agent-analyst-remediation-results-20261024.md、ADR0014。最终审计脚本audit_research25_delivery.py核对461文件（含旧原失败、最终源码与样例）；初次审计080456Z-3d31ed保留，最终更新状态文档后追加新索引。无真实模型/新财务来源调用，未切默认/覆盖正式报告/更新订阅基准。新真实3run/18预留必须另批并用新scope，双Agent后置。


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


## 2026-10-24 2.6 P5完成（真实质量失败），P6未达到门槛

新批准3run/18预留已执行，实际3run/15预留，三个Planner/Analyst首稿通过、九Reviewer误填审查合同hash被拒，零报告。原始manifest agent-a26-live-20261024T121434Z-736c53保持fail，离线审计121827Z-528e32精确重放。P5执行与定位完成；P6完整三市场质量门槛未通过，默认切换既有授权保留但本轮不执行。原网页/报告/订阅保留检查121840Z-c4e41d通过，账本保留/验收资源清理。后续建议先分离程序绑定信封与模型审查内容，详见docs/implementation/agent-reviewer-live-results-20261024.md；不自动复用余3发送或启动新版本验收。


## 2026-10-24 2.7 P0–P4完成

按用户批准实施程序绑定审查信封：P0原2.6失败固化，P1决策/身份职责拆分，P2持久派发/精确operation来源，P3语义/反馈/恢复，P4主机330、Go全包、真实PG167pass/15opt-in skip、固定Linux268、实际五容器场景、24容量、三正式受控JSON重建、七网页及原服务保留检查全部完成。详细结果docs/implementation/agent-envelope-remediation-results-20261024.md，最终21发送样例125311Z-3fe8e3和bcf6d732镜像。真实模型额度未增加；P5真实质量待独立新批准，P6默认切换授权保留但门槛尚未通过，本轮未切换。不把旧2.6错误回复或新版离线兼容追认真实通过；所有中间失败与旧证据保留。


## 2026-10-25 2.7 P5/P6完成

本轮独立批准的三市场真实验收3run/11预留全部生成报告，11请求与原回复重放/程序来源及JSON+Markdown重建通过；默认切换完成，最终Runtime b9b3782e...、Agent bcf6d732...、生产schema10、2.7/真实模型开关和旧报告/登录/卷保留均后验通过。初次切换后发现旧schema9升级缺表，已回滚并补独立version10迁移/真实旧库升级回归，失败与回滚证据保留；未追加模型、未第四run。最终切换072617Z-1afa83、后验072723Z-6fe1df。详细结果docs/implementation/agent-envelope-live-results-20261025.md。新用户研究任务现默认完整2.7真实流程；历史报告保留，验收报告独立存档。P5真实质量和P6已授权默认切换均完成，后续双Agent实验不属于本轮。
