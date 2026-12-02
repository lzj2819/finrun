# 阶段2—4实施与验收清单

依据用户2026-11-01“实现阶段2—4所有功能”的授权推进。当前采用独立离线实现；不改变旧2.8/reading3、SDK取数限制、生产服务或监测1.0。人工评测已经取消。真实模型发送仍须另有冻结载荷、独立scope及额度授权；本轮不发送。

## 功能范围

阶段2：真实文件版本/DOM/字符范围；章节和父子关系；表格原始格子及rowspan/colspan格网；显式表头、单位/期间上下文、脚注实际锚点；复杂、歧义或无显式关联继续unknown并保留原貌。既有数值对齐规则不改，比较两个申报版本的重叠期间，差异标记为changed_comparative而不推断错误或经营原因。

阶段3：受限关键词搜索、章节读取、上下文展开、表格读取；不得把Item 7A当作Item 7。原文、表头/单位/脚注和父范围一起返回，超限不截断，保存全部候选排名、实际读取与未覆盖范围。会话可序列化恢复索引绑定、缓存、计数、日志与已读集；外部额度下界不一致时拒绝恢复。

阶段4：独立合同与三个固定模型角色。Planner最多三个补充问题，有界操作实际驱动取证；Analyst补查或输出中文Claim；Reviewer逐条检查支持、矛盾、因果强度及遗漏，并由程序绑定父稿/身份/hash。基础三项数值必须真正显示两期程序占位符，不能用一个收入主张冒充三个领域都覆盖。补查/返修共享6发送、600活动秒、32工具及8搜索/12读取；缺审查额度时停止。字节/token分别检查，未知真实token或未授权live scope时拒绝真实发送。

## 持久化与运行边界

`evidence_run_store.py`提供用于阶段4隔离验证的OS锁、不可覆盖hash链事件和anchor，保留每次模型/工具效应前的额度。已收到回复先fsync；按操作cursor恢复，不能重发已知回复。使用新进程加载持久化检索会话，不依赖原进程内存。悬而未决的模型或工具操作终止为unknown，禁止自动重试；取消/超时由外部监督器kill/wait并落实际退出记录。

本地运行目录的日志不是生产Go/PostgreSQL身份与预算权威，也不防御能重写整个受信目录的特权用户。日志有64MiB上限，超限失败而不截断。正式接入仍属于阶段6。

## 验证方式

先用合成HTML和模拟模型覆盖正常、补查、返修、假引用、跨版本、单位/脚注缺失、晚披露比较数、因果过强、文档指令注入、预算/容量、旧状态回填、未知回复、取消、超时、跨进程恢复及并发锁。再运行冻结真实开发原文；冻结实现后仅验证保留公司，不在保留样本上调参。

模拟Reviewer通过、数值重建及检索覆盖均不构成金融研究准确率。真实LLM语义支持、译文正确率及成本收益由后续独立验收记录，不因本轮代码完成而宣称已证明。

首次工作流专项在默认执行环境的系统临时目录创建/清理被拒（7个测试、12个环境错误），没有进入实际模型或来源调用。随后按授权在完整执行环境重跑7项通过；新增路径继续用相关专项和独立工件验证，不删除此前失败记录。

## 实现与最终验证

本轮原委托Terra承担解析/检索，代理只返回接口方案，后进入pending_init且没有落盘模块；中止其待初始化任务后，由主代理完成实现。没有换用另一个构建模型。下述独立审计指不同程序路径对原件/事件/哈希重放，不是第二模型或人工双审。

| 范围 | 实现 | 已验证行为 |
|---|---|---|
| 阶段2结构 | `sec_evidence_v4.py` | 原文SHA、真实DOM/字符范围、父子容器、章节/候选附注标题、格子/跨行列格网、显式链接/continuation、相邻单位候选与原始HTML保留 |
| 阶段2可比性 | `evidence_comparability_v4.py` | 既有对齐事实的实际起止、标签、单位、accession与披露日期；共同期间匹配/比较数变化/单位或定义差异分开；不推断变更原因 |
| 阶段3工具 | `sec_retrieval_v4.py` | search/read_section/read_context/get_table；Item 7与7A分开；完整候选排名、实读/缓存/失败及未覆盖；上下文含单位候选和显式/候选脚注，超限不截断 |
| 阶段3恢复 | 同一模块的snapshot/catalog/coverage | 索引/期间/财政年度标识绑定，缓存/日志/已读集/计数保存；缓存请求计入32总工具，物理搜索/读取分别受8/12限制；外部账本下界不同或未完成效应拒绝恢复 |
| 阶段4工作流 | `evidence_workflow_v4.py`与独立回复schema | 开放问题/有界操作、补查、返修及跨证据Claim；三项基础数字必须实际绑定两期值；逐Claim审核支持/矛盾/因果及遗漏；身份和父稿由程序绑定 |
| 阶段4持久化 | `evidence_run_store.py` | OS锁、效应前fsync、不可覆盖事件/hash链/anchor；旧状态/尾部删除拒绝；已收回复先保存，重启不重发；工具中断unknown不假定成功 |
| 阶段4监督 | `evidence_stage4_runner.py` | 每步真实新进程、累计剩余额度、启动前取消/幂等取消、运行中取消和超时kill/wait；并发RUN_BUSY；不完整监督记录不自动重放；live入口拒绝未验证tokenizer/未授权scope |

解析器在冻结后对6份开发原文、4份保留原文完成结构核对，共712张表。712张表均有格网映射，本批没有显式`th/scope`财务表头，因此表头含义及单位/期间/脚注的非显式关系仍为unknown或candidate，未把几何映射计为金融语义成功。原始表格、全部格子、表头候选、单位线索和实际链接均保留；未按保留公司题目调检索。该批只验证结构，不是50题的研究质量评测。

最终候选目录 `financial-evidence-stages234-20261101-r4`：Apple为4模拟发送/5搜索/7物理读取/14总工具，Microsoft为4/5/9/14。总工具包括缓存，两者各有4个不同worker PID。监督累计活动时间约81.971秒和91.443秒，含worker启动/恢复/执行及本地持久化成本；不是模型推理耗时，不能据两个样本估计P95。前置解析单独记录在结构核对summary。

独立原件审计逐个重放两报告各6事实/3既有公式与20/27个实际读取块；逐事件重算manifest/hash链、anchor、单调额度、四次请求回复hash、真实worker退出与源码快照，均通过。全部模拟回复通过独立JSON Schema核对。两份报告网页/Markdown/ZIP同源，实际ZIP每包6成员逐字节重读/CRC通过，1280/390默认与原文展开、全部主张和精确引用、图表/无溢出/零外部请求通过。

最终90项相关测试通过，0失败/错误/跳过，包括既有回归和新增风险路径，不与先前71/87/89项相加。`runtime-checks/result.json`真实验证：模型请求已预留后取消、超时、并发拒绝、终止后再step无新进程/无重发，以及取消发生在dispatch前时零发送/零工具。未知回复/工具仍保留已消费额度，不作为可重用余额。

## 本轮发现并保留的不足/失败

原r1—r3均保留。复核修正：启动前取消不应先启动worker；公告所属期间不能直接充当解释适用期间；添加其他事实引用不能覆盖解释原文的期间；比较数/定义/单位冲突必须显式披露；返修必须保留Analyst+Reviewer两发送；请求日志必须保存不可变副本。

其中r3独立审计实际发现补查后的可变`tool_results`列表改动了旧Analyst trace，导致请求hash不一致。实际transport已收到深拷贝，早先不可覆盖事件保存了原请求，但末端trace错误，未追认为通过。r4在构造、记录时深拷贝请求/回复，新增回归，重新冻结/运行并通过独立审计。故保留 `r3/independent-delivery-audit-failure.json`。系统临时目录权限失败与随后重跑也在记录中保留。

## 交付边界

阶段2—4的独立离线工程功能已经实现并验证：不是仅在同进程重建对象，也不是逐题固定option流程。CLI目前只提供本地模拟transport；live发送因真实tokenizer与验收scope未具备而被硬拒绝。没有付费模型、网络请求、Go/数据库/Docker/生产操作；未检查生产即时健康，未改变监测pins。

本轮不声称复杂表格金融含义全部确认、模型语义或中文准确率、重要变化全面覆盖、真实模型质量/成本对照或生产级权限/预算权威已通过。表格/来源范围未知、缺少明确财政年度标识的解释、数据不足或超限均保持unknown/未覆盖。只认明确期间文本与冻结财政年度元数据，不能把发表年份当作解释年份；数字继续来自既有对齐/公式。

本地目录校验不能抵抗有权重写整个目录的特权用户；监督器也不是生产Docker资源边界。真实模型质量/费用在阶段5，Go/PostgreSQL权威持久化/权限/取消清理/正式服务发布在阶段6完成。人工评测不再阻塞这些后续工作。

## 复现入口

已有输入在 `artifacts/validation/financial-evidence-stages234-20261101-r4/inputs/{AAPL,MSFT}/spec.json`。下列NEW_RUN_DIRECTORY和NEW_READING_DIRECTORY必须尚不存在；step每次启动新的受监督worker，drive至多执行六步，不会无限循环。

```powershell
python scripts/evidence_stage4_runner.py init artifacts/validation/financial-evidence-stages234-20261101-r4/inputs/AAPL/spec.json NEW_RUN_DIRECTORY
python scripts/evidence_stage4_runner.py step NEW_RUN_DIRECTORY
python scripts/evidence_stage4_runner.py status NEW_RUN_DIRECTORY
python scripts/evidence_stage4_runner.py drive NEW_RUN_DIRECTORY
python scripts/evidence_stage4_runner.py export NEW_RUN_DIRECTORY NEW_RUN_DIRECTORY/run-bundle.json
python scripts/export_evidence_task_reading.py NEW_RUN_DIRECTORY/run-bundle.json NEW_READING_DIRECTORY
```

取消使用 `python scripts/evidence_stage4_runner.py cancel NEW_RUN_DIRECTORY`，可重复提交。取消/超时/失败的step或drive以非零退出，status仍可读取状态；未审查通过的run不能导出候选。执行中断或已终止run不能靠换一个checkpoint清零余额。代码/索引/fixture改变时拒绝继续原run，必须保留原工件，不追认新实现复验为旧run的成功。

原件结构核对：`scripts/validate_stage2_corpus.py NEW_DIRECTORY`。审计：`scripts/audit_evidence_task_report.py BUNDLE NEW_AUDIT_JSON`、`scripts/verify_stage234_delivery.py FINAL_CANDIDATE_DIRECTORY --output NEW_AUDIT_JSON`；验证器输出文件也使用独占创建，不覆盖历史结论。
