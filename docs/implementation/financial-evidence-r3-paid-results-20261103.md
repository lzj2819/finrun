# r3 真实执行结果与来源元数据修复（2026-11-03）

## 目标与结论

目标仍是比较连续两期年度披露，给出有数值依据、有真实原文支持、明确未知的中文研究。不能把请求成功、合同校验通过或模型自评当成研究质量通过。

用户批准的 r3 包 SHA256 为 `55b92f38c2e346f4981607c0d0cfe337261312ca5af41a3f148b9431fbd6a168`，独立 scope 为 `evidence-current-mda-bc-corrected-20261103-r3`。按批准执行了四个案例，结果 **0/4 reviewed**。四案均在 Planner 和 Analyst 后触发 `INVALID_UNKNOWN_SCOPE`；共八次真实发送，均 HTTP 200，无新增未知收费。Reviewer 尚未调用，没有可发布研究报告。

| 案例 | 真实发送 | 终态 | 原工具/搜索/读取 | 原活动秒 |
| --- | ---: | --- | --- | ---: |
| Apple B_current_MDA | 2 | INVALID_UNKNOWN_SCOPE | 1/0/1 | 19.3018402 |
| Apple C_current_MDA | 2 | INVALID_UNKNOWN_SCOPE | 12/4/7 | 17.7411447 |
| Microsoft B_current_MDA | 2 | INVALID_UNKNOWN_SCOPE | 1/0/1 | 17.2315909 |
| Microsoft C_current_MDA | 2 | INVALID_UNKNOWN_SCOPE | 9/3/5 | 21.9036361 |

本批仍是最新冻结 FY2025 Item 7 MD&A 的全文 B 与按需 C，加现有 FY2024/2025 程序数值，不能称作原始两期 Item 7/8 全文实验。B 的 Analyst 真实最大输入为 Microsoft 的 23,374 tokens，未触发容量门；此前占位符数值和重复取证问题在本次请求中未重现，但整体未通过。

## 本次失败是什么

旧合同把两件事混在同一 `scope` 字段：数据来自已知披露，以及解释是否能确认。模型的待核实问题引用已知数值，同时写 `scope=unknown`，被旧守卫拒绝。此外，非数值解释把研究问题的两期比较窗口填成每条原文的适用期间；原文可能只解释本年，也可能来自有比较标题的上下文，或只是未来风险。只放宽守卫会掩盖来源和期间错误。

新候选因此采取独立编译：程序继续生成原有三条数值模板；模型定性草稿不再负责数值引用、scope 和期间。引用通过冻结原文/索引/申报/版本核对，实际适用期间通过原句和有界章节标题证明；无法证明时不生成已确认的历史解释。待核实问题与其已知数值背景分开保存。

旧失败和原模型回复均保留；离线重编译不是把旧 run 改成成功，也没有新增真实调用。

## 已完成的离线来源核查

独立检查了四份原始 SEC HTML 的 hash，以及 334 个不同的目标、标题和路径见证的 DOM 与文本 hash。受限解析覆盖明确年度语句、有效税率年度、同页比较标题、以及存在重复 PART II / Item 7 页头的有界跨页连接；遇到其他章节或年度边界即停止。完整证明和原始期间元数据保留。

四份真实草稿均得到 `recompiled_candidate_not_reviewed_or_accepted` 候选。Apple B 的一般宏观/关税风险段包含既有影响及未来不确定性，完整移入上下文说明，不能笼统改称纯未来陈述或作为本期变动原因。Microsoft C 的纯前瞻流动性说明独立保存，不作已实现经营现金流归因。两类说明及其引用都必须交给后续 Reviewer 检查。

新编译器不改变原文、数值、公式或保留解释正文；原始草稿、父稿 hash、实际变更、上下文数值引用和所有排除原因都有留档。来源期间候选不等于表格列、单位或脚注已经核对。

初版 Reviewer 请求的离线输入为 Apple B 19,086、Apple C 7,514、Microsoft B 31,026、Microsoft C 6,860 tokens。Microsoft B 超过 24,000 上限，这一失败保留在 `artifacts/validation/recompiled-review-preparation-20261103-r1`；不能据其他三个合格就宣称整批可执行。新编译候选尚无真实 Reviewer 结论。

## 费用和授权

本批按原冻结峰价计算的 usage 估算 USD **0.0320223**。累计真实发送 **19** 次；已确认 usage 峰价估算 USD **0.0677214**，另保留首次供应商失败的未知预留 USD **0.0121152**，合计 USD **0.0798366**。预算记账和供应商实际账单不是同一口径。

原累计边界 24 次 / USD 0.30 不增加，剩余五次 / USD 0.2201634。不清除旧未知预留、不修改终态 scope、不自动重试。若冻结另一版本的 Reviewer-only 输入，需要新的明确授权；它只验证既有真实草稿重编译后的复核，不能冒称同版本完整 B/C 工作流通过。

## 证据与下一步

- 批准、执行及独立审计：`artifacts/validation/financial-evidence-bc-r3-live-20261103-r1`。
- 真实请求/回复/日志：`artifacts/acceptance/evidence-current-mda-bc-corrected-20261103-r3`。
- 新候选及来源证明：`artifacts/validation/evidence-draft-v2-offline-20261103-r3`。
- 来源审计：`independent-period-source-audit.json`；解码、真实计数及完整分母：`independent-delivery-audit.json`。

后续先解决复核请求中重复元数据带来的容量问题，再完成固定载荷、权限门禁、恢复/未知状态/预算约束和模拟复核，形成可审阅的独立批准对象。真实研究质量尚无通过结论，阶段 5 未通过；阶段 6 正式接入及阶段 7 监测接入均未启动。此轮没有 Go、数据库、Docker 或生产操作，也未核查生产即时健康。
