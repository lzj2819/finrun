# A1 2.1 整改交付（真实模型待批准）

用户已批准按五项建议逐步实施。计划：[整改阶段](agent-remediation-plan-20261023.md)；设计决定：[ADR 0010](../adr/0010-evidence-bound-research-interpretations.md)。本次没有新增真实来源或模型请求，没有修改正式服务、业务数据库、旧报告或监测基准。

## 已实现

1. R1：原始 `CN-SEM-01` 解释及证据来源 hash 收入独立回归夹具。新解释绑定精确指标、公式编号和完整口径语义哈希；公式/期间说明由程序生成，错误反例在进入 Reviewer 前被拒绝，即使给定 Reviewer pass 也不能生成报告。旧报告和失败证据不改。
2. R2：Planner 只选择问题指标和工具/问题关系，程序编译完整指标并集与期间。模型不能覆盖重复参数，旧指标/主题/工具范围检查继续复用。反馈仅包含有限安全错误码、固定字段路径及程序允许值，不返回被拒正文或 Pydantic 原始错误。
3. R3：每条解释都有公式/期间、可比性、证据、局限、无假设五项审查及依据，接受/拒绝必须一致。单期陈述与跨期比较分别处理。自由文本尚不能由程序证明全部语义正确，仍待真实模型行为验收。
4. R4：三次常规发送加程序布局；计划最多一次修正，最多保留三次额外发送。合成 HK 类序列“计划拒绝→修正计划→分析→审查要求重做→重做分析→复审”恰好六次完成。额度不足、stop、结果未知都不发布。Go 继续核对真实已退出的模型/节点/工具工件、预算和父链后才暂存；Worker 退出和清理仍是正式发布前提。
5. R5：压缩 Planner 的重复上下文，后续只提供所用指标、完整依赖定义/区间及回放后的工具回执。新报告保留原始节点文档，生成说明放在独立 presentation；网页兼容新旧报告并维持 textContent。版本、镜像与测试见下文。

主要代码：`python/finrun_agent/research_v21/`、`prompts/research-v2.1/`、独立 `research-node-2.1`/`research-effect-request-2.1` schema；Go runtime/worker/sandbox 增加按固定版本选择的新入口。旧 2.0 核心 Python/提示词/计算文件与上一轮最终主机证据的二十一份源码 hash 一致。

## 验证与证据

- 最终主机：`artifacts/validation/agent-a21-20261023T052203Z-5f84ff/manifest.json`，173 通过，零失败/错误/跳过。包含十一项新合同回归、八项实际 LangGraph 流程/恢复测试（暂停项遍历十个效应边界）、旧版/财务/数据回归。
- 最终 Go 全包 build/vet/test：`artifacts/validation/agent-a21-go-20261023T051915Z-9cf65e/result.json`，三项 exit0，源码在检查期间未变。普通依赖跳过按日志保留，不能称这些检查均真实运行了 PG/容器。
- 独立真实 PostgreSQL：`artifacts/validation/i1-history-pg-20261023T051624Z-f7d30e/manifest.json`，124 pass、零 fail、三个明确 opt-in skip（旧版容器、新版容器、旧版 live）。实际覆盖新版六次预留、完成结果复用、未知结果拒绝重发、新版待批准 live 不创建操作/不使用旧 scope；自建 PG 删除。
- 离线 Chromium：`artifacts/validation/agent-a1d-browser-20261023T051908514Z-bf7102/manifest.json`，六场景、四截图、网络请求与页面错误均零；实际检查桌面和手机截图。夹具 `agent-a21-ui-fixture-20261023T051838Z.json` 明确合成，含程序公式展示；不是网页正式部署或真实公司研究证据。
- 最终固定镜像：`sha256:b1296d1003319b713dbbf1b55e33cdefa79f8c8260ca5c93c628332c0221b020`，构建 `artifacts/validation/history-agent-image-20261023T052201Z.json`；依赖锁不变，无安装新框架。最终 `artifacts/validation/agent-a1-acceptance-20261023T052313Z-eb9b51/manifest.json`：120项固定Linux测试、五个真实Go/Worker/工具/PG场景通过。三市场各三次发送生成正式合成报告，CN暂停后从实际PG恢复原快照；未知结果/取消各一次预留且无报告。固定工具禁网；Worker使用隔离桥接网络连接Go/PG，不混称Worker禁网。临时容器和网络全部清理。
- 独立开发 schema 解析：`artifacts/validation/agent-a21-development-effect-schema-20261023.json`。jsonschema 仍仅主机开发依赖，不加入生产镜像。

初轮主机172通过、固定镜像119 Linux检查及五个容器场景均保留。复核发现 Pydantic Literal 整数会把布尔值转换为整数，已将编译预算改成严格 int 上下界并补回归，才形成最终173项与新镜像；不能把初轮镜像当最终代码。直接沙箱图检查在 Windows asyncio 初始化无输出，中止后改有界脚本且允许本机回环，最终通过。读取不存在目录和一次 cache 大范围查找已中止/纠正，不影响业务。

## 真实验收申请准备

最终镜像的二十一份具体样例与数据范围：`docs/evidence/agent-a21-live-payload-review-20261023T052328Z-d87f3c.json`。使用已有贵州茅台、腾讯（hk-total-revenue.2）、Apple 冻结输入并核对原 hash；后续计划/解释/逐项审查为明确标记的本地合成示例，真实后续请求随经过验证的模型输出决定。没有读取/发送新 API 密钥或原始来源包。

拟向 `https://api.deepseek.com/chat/completions`，模型 `deepseek-flash`，新独立 scope `agent-a21-live-20261023`，最多三个 run／十八次发送预留；每 run 六次／六百秒，失败计数不退款。旧两个 scope 不复用。当前尚未批准，程序会拒绝新版 live；只有新批准后才接上对应持久账本并执行。正常三次不保证实际每次均成功。

字节测量及交付 hash 将单独保存。数据合同、提示词及节点语义已变化，字节数不直接代表 token/费用，仍需新真实验收测量质量、实际修正率和用量。双专业 Agent 实验与默认切换尚未进行。


最终字节记录：`artifacts/validation/agent-a21-request-sizes-20261023T052657Z-34aee0.json`。同四指标范围的Planner正常请求约71–73KB降到35–37KB；Reviewer因新增公式解释示例略增。新三次正常示例合计约74–75KB，旧四次约117–118KB。不是token/费用证明。


## 2026-10-23 后续真实验收结论

用户批准的新三run已执行，九次预留，三个市场均失败且无报告。前述离线交付是对应时点的工程证据；真实输入/输出容量未闭合，不能证明真实报告语义质量通过。详见 [2.1真实验收结果](agent-remediation-live-results-20261023.md)，原失败日志和本页历史记录保留。新账本已停止保留，默认入口仍关闭。
