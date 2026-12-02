# 0043：人工语义与三市场对照通过后才进入生产评审

日期：2026-11-15。状态：最终scorecard为candidate_for_production_review；未部署调查Agent。对照见[三方对照](investigation-comparison-20261115.md)。

## 背景

早期程序回放和模型accept无法发现覆盖、截断和OCR语义问题。需要真实用户评价、三市场覆盖、确定性基线/当前生产对照和用户任务共同决定是否进入生产评审。

## 决定

1. 人工标签包括证据支持、should_flag、有效发现、有效问题、补查贡献和正确拒答。
2. 任何false pass都阻止候选；预算耗尽或OCR质量说明可由程序拒绝，并保留原始Claim供审计。
3. 初次证据足够且存在有效新发现时，不强制补查；发生补查则必须有实际贡献。
4. 回放只允许system prompt变化及新增质量元数据，原始请求hash和其余业务内容必须保持；回放继续使用原始请求hash。
5. 候选状态只表示可以评审生产接入，不表示已经部署或所有公司均验收。

## 验证结果

- 实质accepted Claim支持率4/4=100%；false-pass 0/2。
- 有效新发现3、有效新问题4；US正确拒答1/1。
- CN/HK/US均覆盖，用户任务此前已完成，三方对照completed。
- CN OCR质量说明program_reject，HK问题Claim revise/reject；均保留原始草案。
- 未调用新模型进行最终评分或恢复，未部署生产。
- 最终Python全量852项，851通过、1既有依赖skip，1006.331秒；Go全量test/build/vet通过。
