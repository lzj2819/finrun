# 用户语义评价与任务结果

日期：2026-11-15  
状态：用户标注和两组任务已完成；覆盖感知复测未形成生产候选；生产接入继续hold  
协议：[评审协议](user-evaluation-20261115.md)

## 输入完整性

- 用户提交5个Claim和4个问题的完整标签，未由模型代填。
- 原始content_hash为null，已保留用户判断并仅规范化hash及恢复原文数组。
- 两组用户任务均完成，提交证据ref全部由程序确认存在。
- 用户自报错误/误读共5次，因此不把任务完成等同于零错误体验。

## 实际评分

| 指标 | 用户结果 |
|---|---:|
| 标注完成度 | 5/5 Claim、4/4问题 |
| 实质accepted Claim证据支持率 | 3/3 = 100% |
| should_flag目标 | 3 |
| false pass | 3/3 = 100% |
| 有效新发现 | 1 |
| 有效新问题 | 2 |
| 用户任务 | CN/HK均完成，ref全部有效 |
| 用户自报错误 | CN 3、HK 2，合计5 |

## 用户发现的主要问题

1. CN未解决项虽然字面限定选择页，但没有充分考虑资产负债分析和报表附注可能回答，Reviewer不应直接接受。
2. HK“缺少年度总收入”与块开头截断有关，不应把检索边界当成披露特征。
3. HK年度现金转换未解决需要跨查合并现金流量表，不能只依据Q4流动性片段。

因此，语义块和原生文本改善仍不足以免除覆盖审查。已将source_scope与evidence_coverage加入live Reviewer，并明确要求截断、OCR和跨章节不足时revise/reject。正在使用同一冻结输入复测，生产接入不提前开放。

证据：`artifacts/validation/user-evaluation-20261115/user-submitted/`。

## 覆盖感知复测结果

- CN `cn-moutai-live-002` 完成4次settled和写盘回放，形成3条Claim、无unresolved。新Claim尚未由用户重新标注，不能声称false-pass已下降。
- HK `hk-tencent-live-003` 在Planner第一次回复中额外输出 `question_id_note`，被封闭Schema拒绝，未进入后续调查；不追加第4个run。Planner提示已补充禁止额外字段，但没有继续消耗真实调用。
- 用户任务阶段证明人工评价可以揭示程序接受之外的问题，但当前Reviewer仍未获得生产级语义可靠性证据。生产接入继续hold。
- 最终Python全量848项，847通过、1既有依赖skip，463.835秒；Go全量test/build/vet通过。决策见[ADR-0042](../adr/0042-human-evidence-evaluation-gate.md)。
- 最新全量回归为852项、1006.331秒、851通过、1既有依赖skip；Go test/build/vet通过。
- 最终三市场评分：支持率4/4=100%、false-pass 0/2、有效发现3、有效问题4、US正确拒答1/1。CN OCR质量说明在发布前被程序拒绝，HK问题Claim被revise/拒绝。最终 `candidate_for_production_review`，但未部署；详见[对照](investigation-comparison-20261115.md)。
