# Agent 链审查（附H）代价处置实施记录（2026-11-06）

依据 `docs/study/附H-Agent链审查代价与演进方案.md`，落地 P0×2、P1×2（注入探针离线交付）、P2×1。人工标注按用户指示暂缓（工具就绪）；live 注入判定待批准。决策见 [ADR-0027](../adr/0027-review-chain-counters-calibration-tier.md)。

## 1. 四个审查计数进 trace（P0）

- [workflow.py](../../python/finrun_agent/research_v28/workflow.py)：`ResearchState.reviewer_rejections` 按错误码累计 reviewer accept 拒绝；propose 时 stderr `review trace: attempts=… objections=… repair_rounds=… grounding_rejections=…`。附F 的逐次 accept 日志沿用。

## 2. 校准脚手架（P0）

- [agent_review_calibration.py](../../scripts/agent_review_calibration.py)：`export`（140 目标/4 运行实测导出，objection_rate=0.00/run 复现全过倾向）＋`score`（false_pass_rate/objection_rate/stop_rate）。0 正标注时明确提示干净批次证明不了宽松。
- **人工标注暂缓**（用户指示）；需要时逐条打勾即可。

## 3. selection_bias 注入探针（P1 离线）

- [test_research28_selection_bias_probe.py](../../tests/python/test_research28_selection_bias_probe.py)：三市场各构造一个"删 pair 后覆盖仍完整、选项仍在 addition 列表"的注入用例，断言缺陷可通过编译与合同保留。live 判定（真实 reviewer 报不报 selection_bias）需批准与预算。

## 4. reviewer_model 分档（P1）

- Go：Bootstrap `ReviewerModel`（档位白名单；数据管线禁带）；`FINRUN_REVIEWER_MODEL`；报告 meta `reviewer_model`。
- Python：bootstrap 可选字段校验；v28 双模型构造（分档时 stderr 双模型名）；`AttemptContext.review_model` + workflow `phase_model` 分派（仅 reviewer 阶段）。
- 缺省行为字节零变化；[test_research28_reviewer_tier.py](../../tests/python/test_research28_reviewer_tier.py) 覆盖校验与分派。

## 5. stop 异议投影（P2）

- [review_blocked.go (taskstore)](../../internal/taskstore/review_blocked.go)：`LatestReviewerDecision`（owner 校验，定位最后完成的 reviewer accept 工件）、`RecordReviewBlocked`（owner 严格校验的事件写入）、`MarshalReviewObjections`（从 accept 工件提取异议摘要）。
- [review_blocked.go (runtimeapp)](../../internal/runtimeapp/review_blocked.go)：`RESEARCH_REVIEW_STOPPED` 且 history_research 时投影；提取失败仅记日志不阻塞结算。
- UI 事件名映射；**stop 终止与不发布报告语义不变**。PG 测试覆盖定位/owner 边界/投影/事件写入。

## 验证

- 新增测试全过：reviewer 分档 3、注入探针 1、review_blocked PG 1；v28 相关 11 项复跑通过；Go build/vet 通过。
- 全量回归见 STATUS。

## 范围外（按附H）

Ragas/DeepEval/CheckList、原文进 reviewer、拆分发送、索引压缩、增量审查（P3）、人工标注（暂缓）。
