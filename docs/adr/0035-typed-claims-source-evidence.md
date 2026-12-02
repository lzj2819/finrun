# 0035：类型化 Claim 与哈希绑定的来源证据

日期：2026-11-14。状态：已实施、离线回归和本机部署完成；reading4真实在线任务未验收。施工见[M1记录](../implementation/m1-claim-evidence-20261114.md)。

## 背景

报告事实保存了 source_ref，但provider、公共请求URL和获取时间位于历史raw response envelope，未进入研究快照。报告只能显示笼统“已保存在线财务字段”，claim也没有事实/关系/解释/背景/限制类型。

## 决定

1. `BuildAnalysis` 从已验证history/analysis envelope生成按内容SHA256索引的 `source_registry`。仅复制provider、kind、公共request、时间、HTTP状态和bytes；不复制headers或body。
2. 注册表进入新分析快照和input hash。同hash冲突元数据拒绝；旧受控来源缺method/time/status可以回放，但不能被判为完整来源。
3. 新任务默认 `research-reading.4.0` / `reading-policy.4.0`：
   - claim增加 `fact | relation | interpretation | context | limitation`、fact_ids和derivation；
   - hypothesis与observation分字段保存；
   - evidence增加source_status、source_fields和source_records；
   - `research-evidence-manifest.1` 绑定fact hash、source refs、source status和关联claim IDs。
4. 来源状态分 `complete | incomplete | not_applicable`。缺registry时不猜provider；unknown缺失误导不到可用数值回源。
5. 旧reading1/2/3保持原构建器；Go、Python、网页、Markdown和ZIP同源识别4.0。
6. 本阶段不重排正文、不改图表、不做工作台布局或原文调查Agent。

## 后果

- 新报告可程序核对“结论—事实—原始字段—公开来源记录”。
- 旧来源身份不完整必须可见，不能用一个笼统“已校验”掩盖。
- M4原文证据必须使用新run/新版追加manifest，不能修改既有财务快照。
- 真实供应商在线reading4任务仍需单独授权和验收。

## 验证

- reading4定向7/7，M1相关Python56/56通过。
- Python全量796项，1个既有依赖跳过，其余通过。
- Go全量测试、build、vet通过；包含registry生成/冲突拒绝和Go/Python固定夹具Markdown/ZIP一致性。
- 新Runtime/Agent已部署8080；旧3.1/reading3报告列表/详情200，历史警告保留。
- 未提交新研究或调用真实模型。
