# CN/HK原文调查与真实补查实施记录

日期：2026-11-15  
状态：适配与真实验证完成；HK补查未形成有效增量，发布继续hold；不接生产  
决策：[ADR-0040](../adr/0040-bounded-bilingual-corrective-retrieval.md)

## 实现

- `filing_evidence_v1.py`：官方PDF指定页解析、页码块、chunk/document hash、公司与期间manifest、原生/OCR覆盖标记。
- 中文按bigram、英文按词项共用BM25；反证query同时覆盖中英文限制词。
- `RetrievalSession`新增可选index/parser/tokenizer配置，旧SEC默认值与两文档回放保持。
- 文档只允许同一冻结公告，最多40个选择页、200万字符、5000块；乱码原生文本拒绝，OCR明确不能视为完整公告覆盖。
- live Analyst在初次证据不足时可请求一次纠正检索；第二次请求显式 `correction_state=followup_exhausted`，必须final。

## 真实输入

### HK

- Tencent Holdings Limited 2024 Annual Report，HKEX官方 `2025040800667.pdf`。
- 第2–25页、原生文本、1630块；公开来源URL/filed_at/hash进入manifest。
- 真实run：3次settled，Planner→Analyst补查→第二次Analyst仍要求补查，程序以ANALYST_FINAL_REQUIRED停止，无报告、无重试。
- 原因与修复：第二次请求此前未说明唯一补查已耗尽；已加入显式状态和系统提示，相关替身32/32通过。失败run不重跑。

### CN

- 贵州茅台2025 Annual Report，公司官方PDF。
- 第8–30页、OCR、1024块；OCR有个别识别误差，只用于机制验证，不作为无误差财务证据。
- 可定位“营业收入变动原因说明”和“经营活动现金流变动原因说明”等原文。
- 真实run完成：4次settled、回放一致、2条accepted（1条observation、1条unresolved），另一个问题未解决。
- 4次发送用于Planner、Analyst、Reviewer修正和复审；自动评测 `followups=[]`，所以没有发生补查，不计补查贡献。
- OCR语义和accepted Claim未进行人工评价，按用户决定保持该边界。

## HK修复版追加验证

首次HK失败不是未知结果，而是明确的连续search_more合同失败。修复后使用同一输入、不同代码版本执行 `hk-tencent-live-002`，不是重复重试。

- v2使用3次settled，第二次Analyst已正确提交final，证明followup_exhausted提示生效。
- v2随后被程序的英文归属规则拒绝：`Management stated/disclosed` 未被中文“公司/管理层”检查接受。已扩展为中英归属并补测试。
- 离线 `followup-analysis.json` 比较真实初次/补查evidence：补查新增 `/page[25]/block[24..26]`，但它们是数字或短词碎片；终稿4条草案均未引用这些新块，而是继续使用初次实读解释段。`structural_result=no_new_evidence_used`，没有有效补查增量。
- v3用于验证归属修复，但在任何模型发送前因跨进程ledger hash错误停止。根因是atomic_json把上一轮content_hash也纳入重算；已修复并增加跨进程reload测试。v3零发送，不再追加run。
- 所有成功、失败和中间工件均保留，未把失败草案冒充accepted报告。

## 最终判断

CN/HK原文检索机制已经可用于实验，真实模型能提出调查中英文问题并绑定页码证据。但本次真实结果没有证明补查贡献：CN没有补查，HK补查新增碎片未进入终稿。OCR、块碎片化和语义未人工评价仍是明确边界；调查Agent继续不接生产。

## 评价边界

只有补查发生不算增量；还需检查新增实读块及是否进入最终Claim。按用户要求，本轮不做人工语义评价或真实用户研究，也不接生产。
