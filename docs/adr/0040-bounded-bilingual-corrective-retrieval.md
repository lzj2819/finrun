# 0040：以有界纠正检索和中英文原文块验证Agent增量

日期：2026-11-15。状态：实验实现与真实验证完成；无有效补查增量，生产接入保持hold。实施见[CN/HK记录](../implementation/bilingual-investigation-20261115.md)与[方法调研](../implementation/agent-method-research-20261115.md)。

## 背景

US真实先导只产生拒答，且当前生产链已有大量确定性选择。需要验证更合适的Agent方式，同时覆盖CN/HK公告原文，不能把全自主循环、更多角色或模型自我反馈当作价值。

## 决定

1. 吸收CRAG的检索纠正思想，但只允许在同一冻结公告内进行一次query改写/补查，不开放网页搜索。
2. 保留财务程序、数值关系、实读集合、Claim准入和最多5次发送；第二次Analyst必须明确知道补查已耗尽并提交final。
3. PDF按页生成证据块，中文bigram和英文词项共用BM25；原生乱码拒绝，OCR及选择页覆盖必须标记。
4. RetrievalSession通过可选profile扩展，旧SEC默认与回放不变。
5. 公司/管理层归属同时接受中文和英文Management/The Company。
6. 只把“新增实读且进入最终Claim”作为可能的补查增量；补查发生本身不算价值。

## 后果

- CN/HK可以进行真实原文调查实验，但OCR和页内块碎片化会影响证据质量。
- HK真实补查新增3个碎片块，终稿未使用，未证明有效增量；CN没有补查。
- 连续search_more、英文归属和跨进程ledger hash缺陷均已修复并加回归，但不以这些工程修复冒充Agent价值。
- 当前生产继续使用M3链，调查Agent不部署。

## 验证

- 腾讯新版生产E2E：live4/7，3.2/reading5，6图ZIP；旧TTM错误未再出现，累计差额期间正确。
- CN真实run：4次settled、回放一致，但无补查；HK两次真实尝试共6次settled，补查无终稿新增引用；后续v3在发送前因旧ledger hash问题停止，已修复。
- 最终Python844项中843通过、1既有依赖skip，Go test/build/vet通过；敏感字段扫描无匹配。
