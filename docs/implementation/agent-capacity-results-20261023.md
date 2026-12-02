# 2.2 容量与执行整改交付

用户要求扩大token上限并继续修复。本轮完成独立2.2实现与离线/隔离验收；没有调用真实模型，没有切换正式网页或改变正式报告、数据库和监测基准。旧2.0/2.1失败证据及账本保留。新版本真实模型质量尚未验证。

## 变更

| 层 | 2.2容量/行为 |
| --- | --- |
| 模型输出 | max_tokens由4096提高到393216，取本轮核对的官方上限 |
| 请求/响应 | 完整请求512KiB；SDK响应2MiB；模型JSON解析与旧校验适配显式使用新额度 |
| 上下文/超时 | 完整请求字节加输出预留不超过保守1000000；SDK180秒；Go仍限制累计600秒 |
| 控制/效应 | Go认证后请求8MiB、模型工件16MiB；新版控制回复32MiB；效应输入16MiB/输出32MiB |
| 工具计划 | 保留全部选择，按每批12项确定性拆分，最多32批；Go/Worker/检查点/追踪同步支持 |
| 依赖证据 | 公共依赖字典去重，完整可还原，语义哈希与财务算法不变 |
| 失败处理 | 计划接受前检查分析载荷；各节点发出前复检；length明确终止，避免重复消耗同容量发送 |

主代码：python/finrun_agent/research_v22、prompts/research-v2.2，独立2.2合同。Go按固定版本选择protocol8与注册工具。旧版本仍使用原限制，新准入FINRUN_RESEARCH_V22_ENABLED默认关闭；当前2.2真实派发在Go层阻断，等待新批准及独立scope绑定。详情见[ADR0011](../adr/0011-research-capacity-and-deterministic-batches.md)。

token、字节、文件大小分别处理，不承诺任意未来文件都能装入模型。针对当前三个市场冻结数据、96项指标和最长合同文本的完整返修请求，实测最大408543字节，约399KiB，低于512KiB。测量不是供应商token用量或费用；较大输出上限不保证时限内完成。

## 验证依据

- 最终主机：artifacts/validation/agent-a22-20261023T064519Z-0d9e45/manifest.json，195通过，无fail/error/skip；最终源码hash核对一致。主机Python3.14、Pydantic2.13.4、LangGraph1.2.2、OpenAI1.109.1，与固定Linux依赖版本分开报告。
- 固定镜像：sha256:4c6c28a4a7467f859c8cfd0824c0d28682923293e4c31adeba8dc597b0b34ebd，构建history-agent-image-20261023T064544Z.json，使用缓存依赖离线安装，依赖锁不变。
- 固定Linux及真实Go/Worker/工具/PG mock：artifacts/validation/agent-a1-acceptance-20261023T064634Z-91526d/manifest.json。Linux141项通过；五场景CN暂停恢复、HK、US、未知回调不重发、CN取消通过。Linux使用Pydantic2.14.1、LangGraph1.2.15、OpenAI3.31.0。测试容器禁网；真实Worker仅桥接本轮Go/PG，固定工具禁网。临时容器、网络已清理。
- 最终独立PG：artifacts/validation/i1-history-pg-20261023T064851Z-969490/manifest.json，130通过、零fail、5个明确opt-in skip（旧/2.1/2.2容器与两版旧live）。2.2容器由上述独立验收覆盖；旧live不重跑。测试包含大响应、六次预留、未知不重发、新版未批准live零操作/零旧scope预留。临时PG删除。
- Go全包build/vet/test与四项旧SDK兼容回归：artifacts/validation/agent-a22-go-sdk-20261023T064710Z/result.json，均通过。
- 容量测量：docs/evidence/agent-a22-capacity-sizes-20261023T064816Z-71d201.json。包括实际三市场原计划范围的分析/审查/返修，以及96项范围和满长合同文本；完整请求未切片或截断。

保留首轮Anaconda/Pydantic2.9.2导致的singleton Literal schema多余enum一致性失败：agent-a22-20261023T062143Z-f25035。恢复项目原主机环境后通过，旧合同文件未为该环境差异改写。首次PG尝试Docker未就绪记录i1-history-pg-20261023T062301Z-37f8c5保留；后台启动Docker后隔离验收通过。初次沙箱内回环测试因权限停止，允许本地连接后有界复验通过。

六份2.1 Planner原指标范围的结构分批回归通过且无丢失；原CN首计划/HK第二计划还有数字正文问题，原文仍拒绝。工具理由正文政策单独回归，未因删除旧工具计划适配而漏校验。lossless还原、超限明确拒绝、截断只预留一次、SDK大响应和旧默认限制均有回归。网页仅扩展2.2合同兼容，复用原排版；本轮未新增浏览器视觉验收证据。

## 下一步

已准备最终镜像的21份具体请求：docs/evidence/agent-a22-live-payload-review-20261023T064648Z-43a240.json。每市场48项指标/4批工具，含三节点正常、非法输出修正及审查返修样例，并展示一条解释与逐项审查。均为已有冻结数据；下游文档是合成示例，实际请求依赖合法模型选择。无新来源或实际发送。

拟申请新的最多3run/18发送预留、每run6次/600秒，DeepSeek固定目的地与deepseek-flash，输出上限393216。旧2.1额度已耗尽三个run，剩余发送上限不可用于第四run。本轮扩容授权不等于新的真实调用授权。收到新批准后，先绑定独立账本scope和批准记录、验证保护，再真实执行。真实语义通过前，不切换默认入口，不启动双Agent实验。
