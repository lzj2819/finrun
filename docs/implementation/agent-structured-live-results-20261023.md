# 2.3 真实模型验收结果：未通过

日期：2026-10-23。D6 已按本轮新批准执行完毕，验收未通过；D7 默认切换未开始。不能将此前离线及 mock 通过描述为真实完整流程通过。

## 授权、范围与执行

用户明确批准本轮最多 3 个 run／18 次发送预留；每 run 最多 6 次、600 秒，失败计数、不退款。授权固化于 docs/evidence/agent-a23-live-approved-20261023.json，绑定 21 份具体发送审阅 docs/evidence/agent-a23-live-payload-review-20261023T075815Z-600d74.json，固定镜像 `sha256:313d58c1d5c2d389211e8bd159664f158203b5258ed8adb722b577940c24834b`，目的地 https://api.deepseek.com/chat/completions，模型 deepseek-flash，输出上限 393216 tokens。

新增独立 agent-a23-live-20261023 账本与稳定请求键。仅补 Go 验收授权绑定、新 scope、保护测试及独立 runner；受验 Python、提示词、财务数据和镜像保持审阅版本。没有新财务来源请求，没有正式服务、报告或监测基准切换。

执行前 Go 全包 build/vet/test 通过：artifacts/validation/agent-a23-go-20261023T081146Z-46ada1/result.json。真实独立 PostgreSQL 验证：artifacts/validation/i1-history-pg-20261023T081146Z-2d6e31/manifest.json，138 pass、零 fail、8 个明确 opt-in skip；包含新 scope 独立、重启幂等、旧授权冲突和未绑定零派发。该临时 PG 已删除。本轮 live 单独显式执行，未把 skip 当成真实执行证据。

## 实际结果

| 市场 | run | 预留发送 | 累计活动秒 | 结果 |
| --- | --- | ---: | ---: | --- |
| 沪深 | h_2102046350c4b004aee6019836f64525 | 2 | 11.467719 | Planner 两次均拒绝，无报告 |
| 港股 | h_13ef8d88a400f4968d61e0c9f41c30d9 | 2 | 12.227645 | Planner 两次均拒绝，无报告 |
| 美股 | h_d20aa6b3ffd0cf76db7c81b91bd32654 | 2 | 12.207915 | Planner 两次均拒绝，无报告 |

三市场终态均为 RESEARCH_NODE_ATTEMPT_LIMIT，节点拒绝码为 RESEARCH_METRIC_UNKNOWN。六份响应 finish_reason 均为 stop，JSON/字段形状和快照绑定通过；没有 token 截断、网络未知结果、工具执行、Analyst 或 Reviewer。此次不能判断新 Analyst/Reviewer 在真实模型上的质量。

持久账本最终为 **3 run／6 次发送预留**，累计活动 35.903279 秒。供应商返回 prompt 68536、completion 3976、total 72512 tokens；这是 token 用量，不是金额。剩余 12 次发送上限不能用于第四个 run，未退款、重置或替换失败任务。

原始执行保留：artifacts/validation/agent-a23-live-20261023T081242Z-f22e8f/manifest.json，result=fail、Go exit=1。所有原工件与响应哈希均核验；未覆盖为成功。

## 只读离线复核

诊断文件：同目录 offline-diagnostics-20261023T081519Z.json，由 scripts/diagnose_research23_live.py 读取原响应、重新按原合同校验产生；没有修改引用、补选期间或再次调用模型。

六份计划的指标引用数分别为 CN 23/20、HK 29/23、US 27/21，共 143 个引用位置，全部不在 metric_catalog 中。模型使用了 `operating_cash_flow_ttm`、`current_ratio` 等指标名称，而合同需要目录内完整的 `YYYY-MM-DD:metric_id`。原目录确实包含完整引用；并非冻结数据本身无该类指标。

这是项目当前 Planner 接口、提示与反馈的缺口，不应归为模型服务或 token 容量故障：

1. Question.required_metric_refs 复用的通用 Reference 类型允许无期间的普通标识符，因此这些错误通过了形状校验，后续目录成员校验才拒绝。
2. Planner 提示要求根据目录选择，但没有完整引用的明确正反例。工具注册表同时提供不含期间的 metric_names，模型连续选择了这一种名称。该原因是源码及实际行为支持的设计推断，不能证明模型内部如何决定。
3. research_v23/validation.py 捕获旧工具计划编译错误后，统一构造 `/tool_choices` 路径，并丢弃原合法选项。实际错误属于 `/questions/{i}/required_metric_refs/{j}`，而六次反馈都只给一个相同的笼统问题。第二次模型调用未获可执行的修正指引。
4. 既有 mock 从目录精确复制引用，离线测试未覆盖“真实模型持续输出 bare metric name，并收到精确修正提示”的交互。此前 220/165 测试通过不能弥补这一真实接口回归缺口。

cross_period_order 的范围也未通过引用准入，不能自行将指标名展开为任意最新期或全部期间来制造成功；这种修复会改变模型选择的范围，并可能超过每题上限。本轮未做这种归一化。

## 后续整改建议

优先修 Planner 的输入和反馈，保持金融含义及预算不变：

- 使用明确的期间指标引用格式，并以当前目录成员校验作为最终依据。动态合法选项或候选短 ID 需测量完整请求，不能为减少歧义引入新的容量问题。
- Planner 文本和 schema 描述明确区分 metric_id 与 metric_ref，给目录中的合法原样示例及非法 bare-name 反例；跨期问题要选择实际多期引用。
- 在 2.3 自己的预检中收集全部指标引用错误，返回精确路径和有界的可信目录选项。不要统一把旧错误改写为 `/tool_choices`，也不要回显任意非法模型文本。
- 固化本轮六份未改写响应为失败回归，核对完整首次请求与修正请求，确认修正反馈能够指向具体字段；补充修正后可进入完整正常路径的受控集成，再进行新版本真实验收。

以上是根据本轮证据提出的下一步，不表示已修改受验版本或新增真实调用额度。修正版本应保留本轮失败和原镜像；新真实调用必须另行批准，不能直接重启本轮 runner 消耗新的三个 run。

## 清理和保留

只读复核 post-run-readonly-check.json：独立账本 PG 已停止，保留卷与忽略的私有配置；本部署零剩余 Worker/工具容器，setup 和网络清理成功；原 Python/提示词/镜像和实际执行 Go 源码哈希仍匹配。没有操作旧 scope 或正式服务。

本轮工作只交付真实执行结果、诊断及整改建议；没有宣称完整 Agent 报告已可正式启用。
