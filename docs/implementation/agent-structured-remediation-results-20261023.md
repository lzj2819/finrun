# 2.3 结构化研究整改实施结果

日期：2026-10-23。用户已批准实施详细方案的 D0–D5；本轮已完成代码和离线、隔离集成验收。真实模型验收 D6、正式默认切换 D7 尚未执行。

## 已完成的行为

模型负责规划问题、选择证据范围和结论类型、组织最多八个主题，并独立逐项审查。程序负责财务事实、期间、公式、比较政策、精确引用和最终正文。新合同不再要求模型抄写金额、日期、TTM 标签及重复的绑定数组。

每个原子事实绑定一个现有指标，每条比较使用一个经过现有政策核验的同指标范围。主题可以包含多条原子结论；实际容量为 96 项事实、192 条结论、200 个审查目标。跨快照、跨运行引用、错误谓词、unknown 比较、超限内容、重复或遗漏审查均明确拒绝，不自动改写或删减输出。

每个计划问题声明所需指标及目标，程序核对结论是否真正回答该目标。数值堆列不能替代符号分析或期间比较；困难指标不能从返修中删除。数据不足可以产生带明确 unresolved 范围的受限报告，不能假称完整回答。计划之外的数据仍完整保存在逐期 M2/TTM 附表，明确注明“列出不等于已分析”。

首版五类目标：数值与状态、数值符号、现有公式与依赖区间、数据可用性、同指标期间大小关系。比较范围为计划内相邻期和首末期；无法用当前能力回答的计划在派发下游前拒绝。不增加经营因果、假设、估值、新公式、跨币种换算或金融企业分析。

Reviewer 接收同一份编译稿与完整语义证据，对每条结论及每个问题恰好审查一次。最终固定效应重放工具证据、重新编译原始选择、核验 Reviewer 与所有版本/hash，再生成 JSON 和 Markdown。网页消费同一展示树，并继续显示完整逐期数据和已有确定性规则。

## 阶段与实现位置

| 阶段 | 实现及依据 |
| --- | --- |
| D0 | contracts/fixtures/research-2.3-live-regressions.json 固化三市场原输入、原计划、九份未修饰的 Analyst 失败输出及原工件哈希；旧 2.2 校验仍拒绝九份原文 |
| D1 | research_v23/contracts.py、catalog.py、compiler.py；独立 Selection/CompiledFindings/Review、原子目录、合法 scope、问题覆盖与主题合同 |
| D2 | rendering.py、reporting.py、capacity.py；确定性正文与完整逐期附表；13 个容量场景冻结内部上限 |
| D3 | feedback.py、effects.py、prompts/research-v2.3/；精确 JSON Pointer、多错误、有限选项及计数；完整诊断与有界修正反馈；contracts/research-errors-2.3.json 贯通 Go/网页 |
| D4 | workflow.py、Go runtime/Worker/sandbox/checkpoint；protocol 9、新固定效应、预算及恢复、报告版本绑定；新准入默认关闭 |
| D5 | 主机、锁定 Linux、真实 PostgreSQL/Worker/工具容器、浏览器验证；结果见下表 |

完整诊断保存在固定效应结果工件中，以 report_ref 内容哈希标识。模型反馈最多 32 项且小于 16 KiB；truncated 明确表示未展示全部。feedback_page 可确定性读取后续页，当前工作流不新增诊断工具或额外模型调用，返修后全部重新校验。目录比较编译复用同一解析 Engine，所有原计划范围的候选比较均与原比较函数逐项一致。

现有六次发送/600 秒、节点尝试上限、失败计数和未知结果不重发保持。明确区分节点次数、总发送及修正耗尽；正常受控路径为 Planner→Analyst→Reviewer 三次，含计划修正和审查返修的受控路径恰好六次。旧 2.2 包及财务工具未修改。新增 ADR 为 docs/adr/0012-structured-research-compilation.md。

## 最终验证依据

| 验证 | 结果 | 原始证据 |
| --- | --- | --- |
| 主机离线合同、图、财务及历史回归 | 220 tests，零 fail/error/skip；含 17 项新合同、8 项新图场景 | artifacts/validation/agent-a23-20261023T075701Z-cfa1c0/manifest.json |
| Go 全包 build/vet/test | 通过；未配置数据库/独立容器/真实模型的 opt-in 测试明确 skip，不能算实际 PG/live 证据 | artifacts/validation/agent-a23-go-20261023T080019Z-67e78a/result.json |
| 独立真实 PostgreSQL | 137 pass、零 fail、7 个明确 opt-in skip；原临时数据库已删除 | artifacts/validation/i1-history-pg-20261023T074839Z-b504d3/manifest.json |
| 最终镜像构建 | 离线本地依赖闭包；源码/hash 固定，临时 builder 清理 | artifacts/validation/history-agent-image-20261023T075732Z.json |
| 最终镜像内 Linux 回归 | 165 tests，零 fail/error/skip；jsonschema 开发检查在主机运行，Linux 排除项逐项登记 | artifacts/validation/agent-a1-acceptance-20261023T075805Z-6b14f2/manifest.json |
| Go＋真实 Worker/工具/PG，受控模型 | CN 暂停恢复、HK、US、CN unknown、CN 取消五场景通过；容器与网络清理通过 | 同上 go-worker-tool-postgres-e2e 日志及三市场报告 |
| 完整链容量测量 | 13 场景通过；实际触及 192 结论/200 目标；最大完整请求 355608 bytes < 524288 | docs/evidence/agent-a23-capacity-20261023T075753Z-8b3abd.json |
| 离线浏览器 | 六场景通过、零页面异常/网络请求；桌面/手机无横向溢出，旧 2.2 可读，未审查文本过滤，HTML 惰性；截图已目检 | artifacts/validation/agent-a23-browser-20261023T0800/manifest.json |

最终镜像：`sha256:313d58c1d5c2d389211e8bd159664f158203b5258ed8adb722b577940c24834b`。最终源代码和各工件哈希由交付索引再次核对。PG 验证虽早于最后的 Python 改动，其全部受验 Go/SQL 源码与最终源码逐项一致；最终 Python 与容器场景由最终镜像单独覆盖。

浏览器截图为真实渲染器加载合成的已编译报告，使用隔离上下文，不修改当前网页/登录或发网络请求；不能视为正式网站部署验收。压力测量中的真实冻结数据配合合成选择与审查，以及单独标注的边界输入；它们不是供应商输出、实际 token/费用或模型语义质量证据。

## 保留的中间失败及修正

首轮主机回归中旧 2.2 整组图测试在并行负载下触发 45 秒测试看门狗，原 manifest 保留：agent-a23-20261023T073903Z-71c4c2。将测试分为流程、暂停、恢复组后最终全部通过；未扩大生产活动时间或节点预算。中间镜像和测试也保留，但以本表最终镜像为交付依据。

Go 首轮全包检查的已有 TestConcurrentImmutableObjectsAndReceipt 遇到 Windows 文件占用失败，原记录 agent-a23-go-20261023T075849Z-f819bb 保留。针对该用例连续 20 次复查及最终全包检查通过，未修改工件存储代码。该间歇问题未被宣称根治，后续若复发需单独调查。

浏览器首次调用的包装表达式语法失败，保留 browser-check.js；改用工具要求的函数包装 browser-call.js 后六场景通过。没有把失败尝试覆盖为通过记录。

## 后续真实验收边界

21 份最终镜像对应的具体发送样例：docs/evidence/agent-a23-live-payload-review-20261023T075815Z-600d74.json。包含三市场既有冻结财务数据、封闭问题与证据目录、程序编译稿、逐项审查及有界返修内容，覆盖五种目标；实际下游载荷取决于同一数据范围内通过校验的模型选择。无凭据、数据库 DSN、新财务来源或原始网页/PDF。

本轮零真实模型、零新财务来源请求；正式默认入口、报告和监测基准未切换。2.3 真实派发当前明确拒绝，新准入默认关闭。此前 2.2 已耗尽三个 run；剩余发送额度不能用于第四个 run。D6 需新的批准和独立 scope 后再补绑定及保护验证，拟同一 DeepSeek 目的地/model，最多 3 run/18 次发送预留、每 run 6 次/600 秒，失败计数、无退款。不得自动复用旧授权。

离线结构和工程安全通过不代表真实模型已经能完整执行新合同。D6 需分别核对三市场完整报告、实际目标覆盖、原值/期间/unknown/比较及审查内容；不以 schema 通过代替研究质量。通过后再评估 D7 正式研究与监测切换，双 Agent 实验继续后置。
