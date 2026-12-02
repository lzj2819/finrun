# A1a：节点合同与版本化提示词

日期：2026-10-22。范围为执行计划第 2 步；只增加可执行本地合同、上下文校验和请求构造，不启用新工作流、不调用模型或切换服务。

## 交付

- `python/finrun_agent/models/research.py`：严格 Pydantic 合同，拒绝未知字段、隐式类型转换、假设字段、独立事实金额和自行发布。
- `python/finrun_agent/research_validation.py`：纯程序上下文校验，使用已冻结证据的指标目录，不授予 owner/模型/工具/发布权限。
- `python/finrun_agent/prompts/research-v2.0/`：公共边界、Planner、Analyst、Reviewer、Writer、Repair 六份独立提示词。
- `python/finrun_agent/research_prompts.py`：按角色裁剪输入，构造 JSON-mode 请求；输出 prompt/schema hash。没有 SDK 初始化、发送、重试或工具执行。
- `contracts/schemas/research-node.schema.json`：由同一 Pydantic 定义导出的共享 JSON Schema；四份 `research-*-synthetic.json` 是合成开发样例，不是实际公司载荷或正式报告。
- `scripts/build_agent_image.py`：源码打包支持 Python 子包和 Agent prompts 下的 Markdown，记录逐文件 SHA256、拒绝 symlink；本轮仅验证临时目录与导入，不构建或发布镜像。
- `scripts/validate_agent_research.py`：新增离线检查与既有 A0 回归，逐次保留独立证据目录。

## 从 A0 草案到可执行合同

A0 的 `2.0-draft` 示例、schema、评测矩阵和证据原样保留。可执行版本分别为 `research-plan.2.0`、`research-findings.2.0`、`research-review.2.0`、`research-report-layout.2.0`；提示词版本 `research-nodes.2.0`。

两项工程细化不扩大财务范围：

1. Findings 绑定完整 plan_hash；Review 绑定 findings_hash；Layout 绑定 findings_hash/review_hash。上游正文、计划、接受集合等改变后，旧审查/布局失效，防止只检查 ID 而沿用过期结论。
2. A0 Report 草案嵌套完整 Findings/Review；可执行 Writer 只返回章节和获准对象引用，不重复生成正文。Review 分别接受事实、解释和待核实问题；不遗漏对象处理或最终覆盖。后续报告程序从已审查工件及指标组装内容与数字。

旧 `history-report.1.0`、工作流、提示词版本、工具入口及冻结 checkpoint 没有改写。v1 纠错反馈的 hypotheses_max=3 历史不一致仍待旧流程退出时处理；本轮新节点合同及提示词始终禁止假设。不能为了修正旧反馈直接改变已冻结 v1 的请求 hash。

## 可执行约束

| 对象 | 程序校验 |
| --- | --- |
| 上下文 | 对照程序传入的 snapshot_id/input_hash，校验指标/期间/有限 Decimal/状态/引用；复制为只读目录 |
| Plan | 限定五类问题和四种工具名；问题/意图 ID 唯一，指标已知，工具参数在所选问题内，期间与指标一致；重复调用意图拒绝，支持不调用工具 |
| Budget | 严格整数，固定规划/分析/审查/组织各一，纠错预留二，总六次/六百秒；模型不得增额或重分配 |
| Findings | 事实仅引用计划内指标，证据集合严格配对；事实不重复，支持对象已知；unknown 只能支持 data_limitation 解释 |
| Review | 每个对象明确接受或提出问题；不能同时接受/拒绝，解释的支持事实也必须被接受；pass 必须无问题且完整接受 |
| Layout | 只允许 pass；章节唯一、非空、引用获准对象，所有获准事实/解释/待核实问题至少覆盖一次；只能候选状态 |
| JSON/体积 | JSON 重复键、非法常量、未知版本/字段拒绝；每次请求/输出受现有一百二十八 KiB 边界约束 |

自然语言正文中直接写十进制数字也会被拒绝，要求金额/期间/比率从指标引用渲染。该限制不等于验证中文数词、同义表述、因果或全部语义。

## 提示词与上下文

所有角色继承原币、unknown、无假设、无投资建议、来源无指令权限、Go 独占许可/预算/发布的公共约束。提供合成正反例，明确“现金流与利润符号不同”不能推出回款恶化或造假；待核实问题须中性。

- Planner 接收紧凑指标目录，不含完整原始响应或重复证据明细。
- Analyst 只接收计划指定指标和所需证据；不自行扩大问题或执行工具。
- Reviewer 接收计划、发现及对应证据，对自然语言支持逐项审查。
- Writer 接收获准发现和审查，只组织引用，不另写分析或金额。
- Repair 只接收安全程序错误码及原有输入，纯构造一次修正请求；是否发送及如何占用预留由后续 Go 集成决定。

`ResearchContext.from_evidence` 接受程序已验证证据，不独立验证原始来源或归属。模型不能以格式正确的 hash 自行建立可信上下文；A1b/A1c 必须由受控 Go/工具链提供。

## 验证命令与边界

```powershell
python scripts/validate_agent_research.py --nodes-only
python scripts/validate_agent_research.py
```

不需要联网来实现本步；API 行为按本机已安装 Pydantic/既有模型请求方式核对，没有自动升级依赖。Windows 既有异步回归依赖本地 socketpair，重跑使用允许回环通信的环境。

测试覆盖快照错绑、已知但配错的证据、重复/越界工具参数、预算布尔/字符串/浮点隐式转换、无依据引用、unknown、正文数字、过期审查、未处理/相互矛盾的审查、未获准/遗漏的布局、提示词版本、输入裁剪、请求体积及镜像打包资源导入。

明确限制：上下文与引用正确不证明自然语言解释受支持，也不证明没有隐含假设。回归中保留一个“错误因果正文仍能通过引用检查”的边界用例；之后 Reviewer/人工语义验收必须拒绝它。来源注入用例本轮只验证输入/指令隔离，不宣称模型实际抗注入行为已通过。Go 运行时发送预留、真实模型、固定 Linux 镜像和真实 PG 均未在本步验收。

## 过程记录

早期 35 项节点测试有一个 unknown 用例构造错误：完整 golden 没有 unknown，导致 StopIteration。修正为显式缺失合成净利润并用现有计算器重建证据；未降低程序校验。首次失败与后续成功日志均保留。读取两个不存在的 Dockerfile/test 路径的错误已记录，实际构建脚本通过文件列表定位。

增加打包检查后，隔离子进程的 `-I` 隐藏了本机用户目录的 Pydantic；已显式提供已安装依赖目录，确保应用模块仍只从临时打包目录导入。默认全局 temp 在沙箱下也发生权限错误，临时上下文现限定于解析校验过的工作区 artifacts/validation；没有修改全局环境、安装包或绕过应用权限。

## 最终结果

证据 `artifacts/validation/agent-a1a-20261022T083700Z-73906c/manifest.json`：100 项通过，零失败/错误/跳过。包括新节点/提示词/打包 36、旧草案 11、财务/共享合同 14、历史来源及配套 36、旧受控图 3。所有历史 Python 模块和 A0 草案文件 hash 与 A0 基线一致；新增代码在未来入口使用，未改当前图。

失败 `agent-a1a-20261022T083109Z-a7c797`、中间通过 `agent-a1a-20261022T083159Z-871b1b`、打包测试失败 `agent-a1a-20261022T083506Z-c9c2ae` 和最终通过记录均保留。最终源码/提示词/共享 schema/fixture/test/build-script hash 逐项可核对。

本轮没有服务/数据库/依赖变更，没有真实模型或来源请求，没有正式报告/监测基准写入。下一步为任务工具；真实模型和完整图行为留待后续阶段。
