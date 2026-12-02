# 0039：Agent价值必须经人工语义标注与默认Hold门证明

日期：2026-11-15。状态：离线评测工具与US真实先导完成，发布决策为hold；CN/HK、完整对照和生产接入未执行。实施见[M5结果](../implementation/m5-investigation-evaluation-results-20261115.md)与[真实先导](../implementation/m5-investigation-live-20261115.md)。

## 背景

M4证明调查回路可以受控运行，但模型或Reviewer接受Claim不等于原文在语义上支持它。既有消融也表明当前生产链的许多结论可由确定性规则复现。若只统计调用次数、引用存在或文字差异，会把成本误报成Agent价值。

## 决定

1. 对照分为确定性基线、当前生产链、M4 Mock和M4 live evaluation；Mock永远不计入live质量证据。
2. 程序只自动判断hash、回放、引用身份、实读集合、预算及补查新增证据；证据支持、有效新问题/发现和应否拒答必须人工标注。
3. 标注范围包括rejected与revised草案，避免只评估最终幸存者；false pass以人工should_flag为分母，无阳性目标时返回null。
4. 补查必须产生新实读证据，并进入最终答案或经人工判为decisive，才可贡献有效增量。
5. 任何合成/非live输入、缺标注、缺市场、缺对照或缺用户任务均输出hold；工具不提供生产dispatch。
6. 真实评测另需独立live_evaluation合同、同输入CN/HK/US样本、payload审批和有界预算；不得复用offline_mock标记真实客户端。

## 后果

- 可以识别“调用了更多工具但没有新证据”的假增量。
- 空标注不会产生支持率或零false-pass的虚假结论。
- 当前M5结果只能是hold，不代表新Agent失败，也不代表具备生产价值。
- 实际导出暴露并修复了M4排序JSON磁盘回放缺陷；后续验收必须包含真实写盘重读。

## 验证

- M5定向9/9、M4+M5联合27/27通过。
- 实际五例导出14个标注目标；补查样例为no_new_read_evidence，空标注scorecard为hold。
- 新M4/M5工件41个hash复核一致。后续获批US Apple真实先导完成2次settled发送、0重试，报告unresolved、accepted Claim=0；磁盘回放一致，live评分仍hold。没有新增实读/补查贡献，未使用剩余run追求正向结果。详见[M5真实先导](../implementation/m5-investigation-live-20261115.md)。
- 最新Python全量837项，836通过、1个既有依赖跳过，913.997秒；Go全量test/build/vet通过。早期并行build的临时目录竞态已在串行复跑中消除并保留记录。
