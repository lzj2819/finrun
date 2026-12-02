# 财报原文研究：首批可审阅产物

2026-10-28。状态：阶段性交付，阶段0—6尚未全部完成。GPT-6.1 Terra/high负责构建，主代理负责调度与独立源码、来源及数值审查。没有部署、修改生产配置或执行付费模型验收。

## 可直接审阅

- [人工审阅包](../../artifacts/validation/financial-evidence-human-review-20261028-r1/financial-evidence-review-pack.zip)：十份真实原件、50题及其实际期间、八条来源参考、预注册规则，35个成员逐项重读核对hash。用户已明确由其指定复核者；未收到复核结果，不能写成人工金标或独立双审通过。包内原HTML使用`.source.txt`后缀，字节不变，不默认执行原页面。
- [Apple离线中文候选](../../artifacts/validation/financial-evidence-parser-20261028-r5/apple-evidence-demo-v6.md)及同目录实验阅读JSON：程序计算收入、parent_net_profit及经营现金流变化，公司服务收入/税率解释与未知项分开，有真实期间、SEC元素锚点、DOM及hash。它由实验模板和来源复核组成，不是运行中的新Agent或真实模型报告，也不是正式reading合同。
- [冻结语料清单](../evaluation/financial-evidence-20261028/document-corpus.v1.json)：五公司各两份10-K，2024/2025财年；Apple、Microsoft、NVIDIA开发，Amazon、Costco保留测试。原文共29,024,711字节，十份identity/period/form/hash独立核对通过。保留集只做来源冻结，没有参与调参。
- [源码差距核对](financial-evidence-source-audit-20261028.md)、[逐阶段实施/失败记录](financial-evidence-execution-20261028.md)。历史失败、审批和索引保留。

## 已验证与尚待完成

| 阶段 | 本次证据 | 仍未完成的门 |
|---|---|---|
| 0 | 样本、公司级拆分、50题、标注规则、预注册阈值、独立合同草案 | 人工答案、支持/反证集合及独立复核 |
| 1 | 独立受限采集，十份原件及实际申报版本；旧SDK入口限制保持 | 新操作尚未接入Go正式权限/operation生命周期；慢流网络攻击未实测 |
| 2 | 六份开发原件定位索引及草案schema；两公司三个字段24条事实与原件核对 | 全部420表仍partial；章节、表外脚注、CSS隐藏及更广字段覆盖尚未语义验收 |
| 3 | 受限关键词搜索、章节/上下文/表格读取、候选排名与逐块覆盖日志 | 仅八条开发来源诊断，未做人工题的正式召回与完整性评测 |
| 4 | 独立实验版本，开放Claim、基础及最多三额外问题、逐题覆盖、补查、返修、程序审查绑定、模拟预算及恢复 | 真实模型语义/抗注入未验；事实和catalog信任仍依赖调用方；真实tokenizer和Go权威账本尚未接入 |
| 5 | A共同数值题、B/C配对协议，有限检索评分程序与缺失拒绝 | 无人工金标或真实模型结果，语义质量、成本等全套评分未完成，状态not_evaluated |
| 6 | 未接入 | 必须在阶段5支持质量与成本后推进；再准备独立付费scope/精确载荷/额度及候选、备份、回滚和即时生产核查 |

阶段7监测不在本批；`finrun-history-agent.1.0`不变。

## 独立验证结果

- [最终专项](../../artifacts/validation/financial-evidence-independent-tests-20261028-r2/result.json)：49项通过，0失败/错误/跳过；涵盖采集、解析、检索、对齐、实验工作流、监督器、比较及既有财务指标。包含真实阻塞模拟进程的短时限终止；没有全仓Python、Go、Docker、PG或生产验收。
- [数值原文独立重放](../../artifacts/validation/financial-evidence-parser-20261028-r5/independent-numeric-audit-v3.json)：24条三字段事实、70处inline数值、6个既有同比结果通过。原始companyfacts经未修改的旧SDK取得；按accn、披露时间、单位和实际起止核对，不以row.fy推断比较数所属年。ProfitLoss缺失时net_profit仍unknown。
- 原始八片段严格匹配7/8；商标符号前空白的敏感性核对8/8，原失败保留。这是检索诊断，不是研究准确率或正式Recall@5。
- [历史实现保护](../../artifacts/validation/financial-evidence-takeover-20261028/historical-implementation-audit.json)：原发布冻结324个实现文件全部hash相同。接手时原最终索引94项也全部匹配；随后仅在STATUS/VALIDATION追加本轮记录，旧报告/失败/审批/索引不改写。
- 所有新验证中的付费模型发送为0，没有复用历史scope、余额或通过普通生产任务绕过审批；未探测当前生产健康，不宣称当前服务正常。

## 下一依赖

把审阅包交由用户指定复核者，先完成独立标注和来源/语义复核，再冻结开发检索与研究合同，补齐真实token计数和完整质量/成本评价。只有候选、具体请求、新scope及额度已可审阅时才申请付费执行。阶段5未通过前，不进行阶段6正式接入或生产切换。
