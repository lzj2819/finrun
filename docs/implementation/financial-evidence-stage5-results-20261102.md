# 阶段5离线准备：实现、结果与剩余条件

2026-11-02。最终候选：`artifacts/validation/financial-evidence-stage5-preparation-20261102-r1/comparison-pack-r7`。这是对照验收输入准备，不是阶段5研究质量验收通过。

## 已实施

用户指定的GPT-6.1 Terra/high负责首版脚本与初步构建；主代理审查、修正并用独立脚本重放。旧人工比较入口、旧工作流、财务公式、SDK限制及生产代码均未改动。没有联网、付费模型、Go/PostgreSQL/Docker或生产验证，也没有重新探测生产即时健康。

新增`prepare_evidence_stage5_comparison.py build|verify DIRECTORY`，仅使用冻结开发原文和r4模拟工件。新目录独占创建，原失败不覆盖。输入包含实际事件链/anchor、文档、数值/计算快照、索引、源代码、合同与问题文件hash。输出seal、文件清单和输入hash可重算；改内容、加文件、改输入、越界路径或把live_allowed改为true均拒绝。它是本地完整性检查，不能替代生产授权或防御拥有整个目录写权限的用户。

A只列共同数值Q01—Q03范围，未执行旧模型。B保存两份公告Item7/8的全部检出物理范围、所有相交完整块及原文片段；Microsoft的重复页眉不再被忽略，也不挑其中一段冒称完整章节。C保存历史模拟流程真正读取的块；不把模拟选择或回复当作未来真实模型的结果。两者使用同一任务、问题、数值与输出合同候选，以及同一证据表示。完整原始结构另保留在证据供给工件中。

模型候选省去原HTML重复副本；保留块原文、真实定位、表格结构、表头候选、单位、期间、脚注和unknown。跨范围块完整保留并去重，不截断。候选不是供应商wire请求，尚未含真实系统提示/供应商schema封装；其字节数不能称最终请求大小。

50题全部保留ID、公司拆分和未尝试状态。20题只是Apple/Microsoft离线候选范围，NVDA十题未准备数值对齐，AMZN/COST二十题保持保留未尝试；没有使用保留答案或证据调参。为核对元数据解析了完整问题JSON，不能声称完全没有读取该文件。历史pending未改为通过，人工评测不作为前置门。

## 实际结果

| 公司 | B物理范围/去重块 | B候选canonical字节 | B仅原文字节诊断 | C实读块 | C候选canonical字节 |
| --- | --- | --- | --- | --- | --- |
| Apple | 4 / 718 | 4,283,737 | 154,296 | 20 | 64,811 |
| Microsoft | 115 / 1,694 | 12,379,201 | 604,164 | 27 | 64,920 |

既有请求字节上限524,288；当前B候选超过该上限，完整内容仍保存。两臂tokens都为null/unknown，不用字节估算替代；未冻结真实tokenizer与供应商上下文。B较大程度来自全表格格网、定位和重复上下文元数据；表中纯文本数只用于诊断，不是可替换的合法请求，不能据此推断“整章不可能”或“C质量更优”。Microsoft完整逻辑章节还存在重复标题/continuation解释缺口。

独立`audit_evidence_stage5_preparation.py`未导入构建器，重新核对原文片段、全部标题范围、B完整相交块集合、C实际读取集合、去重、全文hash、关键上下文、同一任务/数值底座、50题完整分母与canonical字节，通过。仅证明源与输入一致，未验证语义支持或解释准确性。

最终本轮9项相关测试通过，0失败/错误/跳过（新工具6项及旧比较入口3项），包括超限不截断/未知token、表格上下文、重复标题、源索引错误、输入篡改、输出不可覆盖、额外文件、假授权和路径越界。先前90项是阶段2—4历史记录，本轮未全量重跑、不与9相加。最终r7源码/测试在运行前冻结；最终同源码verify再次通过。

## 保留的失败与修正

Terra的首次问题解析失败目录、r2—r4中间候选和交接文档全部保留；这些中间版本的源码hash已过期，不作为当前通过对象。主审发现依赖JSON排版、只认带点标题、原HTML与解析证据表示不一致、未核对输入hash、遗漏上下文及数值来源的问题，均在新候选修正。

主代理r5构建因读取错误的bundle根claims键失败；真实claims位于checkpoint.state。r6因循环计数器覆盖candidate函数名失败。两个失败目录保留build-failure.json，r7重新构建通过，没有把失败追认为成功或删除分母。

## 下一步与执行边界

1. 从原始审计结构投影更紧凑的模型表格/定位表示；保留全部原文、必要表头、单位和脚注，压缩重复元数据而非删证据。仅在开发集调试，不能为了适配容量悄悄改选章节或扩大预算。
2. 解决完整逻辑章节的重复页眉与continuation范围，或明确B无法完整供给的原因。B/C相同候选格式不等于已建立公平真实实验。
3. 冻结同模型、tokenizer、系统提示/响应schema封装及真实请求容量；把每公司十题诊断清单与运行时三基础问题+最多三补充问题的映射说清楚，不能直接冒称十题已经适配工作流合同。
4. 然后准备可执行的独立真实验收scope及具体tokens/金额上限。包里“两个开发公司×B/C=4run，最多24发送”只是未批准建议：每run仍6发送、600活动秒、32总工具、8搜索、12读取，未授权、未执行、不能复用旧scope，不能当作用户额度批准。
5. 实际模型运行后分别报告程序数值、引用/实读一致性、错误版本、拒答、遗漏与可读性的测量边界；没有独立真值的语义指标保持未测量，模型自评不能替代准确率。只有质量和成本证据支持才进入阶段6正式集成。

当前`live_execution_allowed=false`、`strict_pair_ready=false`。可审阅对象已经落盘，但尚不是可批准即执行的付费验收包；因此本轮不请求支付批准，不绕过旧scope保护，也不启动生产新任务。

复现：

```powershell
python scripts/prepare_evidence_stage5_comparison.py build NEW_DIRECTORY
python scripts/prepare_evidence_stage5_comparison.py verify NEW_DIRECTORY
python scripts/audit_evidence_stage5_preparation.py NEW_DIRECTORY NEW_AUDIT_JSON
python -m unittest discover -s tests/python -p test_prepare_evidence_stage5_comparison.py -v
```
