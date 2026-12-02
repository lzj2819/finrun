# Agent 链（附F）代价处置实施记录（2026-11-06）

依据 `docs/study/附F-Agent链代价与演进方案.md`，落地 P0×2、P1×1、P2×2；strict tool calling 实验与按行业 profile 不做。决策见 [ADR-0025](../adr/0025-agent-chain-live-replay-and-observation.md)。

## 1. 2.8 live 回归样例（P0）

- [generate_research28_regressions.py](../../scripts/generate_research28_regressions.py) → `contracts/fixtures/research-2.8-live-regressions.json`（1.4 MB；三市场 × {冻结输入、编译文档×3、模型/节点引用、逐发送 usage/request_bytes/input_hash}）。生成时校验冻结输入摘要与记录绑定一致。
- [test_research28_live_replay.py](../../tests/python/test_research28_live_replay.py)：编译文档重校验往返一致；四类钉住哈希重新生成一致；**planner（首tries市场）/analyst 请求重建后 gate 哈希与 live 审计的 input_hash 逐字节一致**；工具结果重算通过。HK planner 第二次尝试含未归档返修上下文，仅做编译校验（测试显式断言其哈希不可重建，防止未来被静默"修复"）。
- 原始线级回复不在仓库——测试不伪造；fixture 顶部声明回放语义。

## 2. 观测（P0）

- [workflow.py](../../python/finrun_agent/research_v28/workflow.py)：每次发送 `model send <phase>: request_bytes=<n>`；每次 accept `accept <phase> #<n>: ok|<code>`（stderr）。
- [agent_send_metrics.py](../../scripts/agent_send_metrics.py)：归档运行汇总——实测 p50=55,174 / p95=125,369 / max=129,856（24.8% of 512 KiB）、planner 第二次 3/9 市场运行、失败码 RESEARCH_TOOL_TOPIC_MISMATCH×4 / RESEARCH_NODE_SCHEMA×2（含对抗用例，非生产失败率）。

## 3. 容量回归（P1）

- [test_research28_capacity.py](../../tests/python/test_research28_capacity.py)：真实 US findings（27 条）基线 129,856 B；克隆至 `MAX_STATEMENTS=192` 经真实 `model_findings` 编码外推最坏 reviewer 请求 261,300 B（49.8% 上限）＜ 512 KiB。分页协议不做。

## 4. Mermaid + profile 注册表（P2）

- [generate_research_graph.py](../../scripts/generate_research_graph.py) → `docs/design/research28-graph.mmd`；`test_research28_graph.py` 锁定同步；`CURRENT_ARCHITECTURE.md` 引用。
- [profile.py](../../python/finrun_agent/research_v28/profile.py)：`PROFILES` 注册表 + `ACTIVE_PROFILE_VERSION` 分派；重构前后输出逐字节一致（回放测试的请求哈希钉住即为证明）；`test_research28_profile.py` 断言注册表完整性、五必需槽位固定、受控计划通过校验。

## 验证

- 新增测试全部通过：live 回放 2、容量 1、图同步 1、profile 注册表 3。
- profile/工作流改动后回放测试复跑通过（请求哈希钉住确认零漂移）。
- 本轮 Go 侧零改动（`build`/`vet` 复核通过）；Python 全量回归见 STATUS。
- 未做真实模型调用；不产生费用。

## 范围外（按附F）

Functional API、合并 gate/effect、引用/题数上限、Planner 3 次、prompt cache、strict tool calling 实验、按行业 profile。
