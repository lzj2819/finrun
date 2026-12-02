# Apple/Microsoft 来源先行候选标注

状态：20题 **agent_candidate / human_review=pending**，不是人工金标、研究质量评测或正式报告。只读取已冻结开发集Apple/Microsoft四份10-K、原有事实对齐和问题清单；本轮没有网络、模型或生产调用，保留集未参与调参。

审阅入口为 `artifacts/validation/financial-evidence-candidates-20261028-r7/` 的 `review-cards.md`、`candidates.json`、`review-template.json`。JSON包含每题中文候选、类型、财年真实起止、范围、限制、禁止推断和完整必需证据集合；每项证据绑定申报号、原件/manifest hash、原文精确文本和哈希、DOM、作用、表头/单位定位或inline context。表外脚注关联仍标未完全核验。Markdown从同一对象生成，原文仅作为转义文本展示，不执行原HTML。

重点口径：Q01—03复用既有三个字段与Engine，归母净利润不替代缺失的 `ProfitLoss/net_profit`；Q03另给利润方向证据。Apple Q04合并产品类别及地区视角，不将服务代替总收入解释，也不将视角重复相加；Q06区分现金流调整/现金支付所得税净额与尚未证实的因果。Microsoft Q04保留三分部驱动，Q05保留成本与毛利率的抵消及范围，Q07/08的PPE附注限定说明净额变化不等于现金资本开支，Q09分部比较信息重列与合并报表是否受影响分开。Q07是公告披露引用，没有新增标准化资产负债指标。

r1—r5中间结果均保留。r6只按独立来源审阅修正Apple Q05“海外收益有效税率”和Q06“现金支付所得税净额”；与r5相比20题证据集合完全相同，不依据检索结果改标。r7仅增加Markdown的单位/DOM/期间展示，`candidates.json`与r6字节一致，SHA-256 `63ff4426b0bb5ed46568d1e1f213df5e04fc393860e5d8a5ff28420eaedf127d`。

冻结后诊断：原纯文本映射r6有28/82项唯一映射、54项未解决，已保留。新增DOM祖先+同文档SHA+引文核对诊断r7可映射74/82，8项文本不一致保留unresolved；逐题独立预算实际搜索和展开前5候选，20组完整必需集合中1组对应块均读到、15组未齐、4组有未解决映射；没有读取失败。表格单位和脚注语义仍未全部核实，映射/读取不等于证据语义完整，更不是正式Recall@5或研究质量。保留原始查询、排名、读取和未覆盖日志，不改BM25或回改候选。

v3补充：独立审阅确认上述8项来自lxml与索引表格单元格之间的空白表示差异。诊断CLI先对全部候选进行schema、真实来源DOM、hash与精确引文复核，通过后将已验证DOM路径转为同文件索引祖先，并仅消除空白进行文本比对，保留数字、正负和标点；不存在的DOM在映射前拒绝。82项均得到机械对应，逐题前5实际展开后2/20组对应块全部读到、18/20未齐，0读取失败。候选与检索查询/参数不变，v2统计及工件保留；“块已读”仍不证明单位、脚注或语义完整，也不作为正式Recall或质量分。新增真实CLI伪造DOM、同数字跨文档/表、不同符号及缺反证负例。

审阅表绑定候选、语料和schema三个SHA。`scripts/validate_candidate_review.py` 对题号全集、accept/edit/reject、复核者、含时区时间、修改细节及拒绝理由做格式校验；格式合法不认证人员、不自动批准金标。现有评分入口对 `agent_candidate` 明确拒绝，即便模拟强改complete/approved也输出 `not_evaluated`；真实未填写模板的检查结果为invalid_or_pending。原评分脚本按前轮索引hash精确恢复到 `artifacts/validation/financial-evidence-candidate-review-20261028-r1/prepare_evidence_comparison-pre-candidates.py`，4009字节/SHA `ef5f71c068cbda53348a4ad2bf0d92ff509b5ddfbdf0c6ac71fcbee69144d3cc`，旧索引不改。

后续须用户指定的复核者逐题审查并返回记录，单独确认审阅身份与证据变更，才能形成可用于评测的版本；本轮不发送材料给外部人员。阶段2表格/附注与来源覆盖、50题人工标注、真实模型质量和成本、阶段6接入均未完成。

收尾验证：生成器现以独占方式创建新输出目录和每个工件；对既有r7重运行在写入前拒绝，四个原工件前后hash一致，证据 `financial-evidence-candidates-20261028-r7/overwrite-protection.json`。候选/定位9项专项与评分入口3项通过；实际20题强改complete/approved但保留agent_candidate来源的合成输入仍得到not_evaluated。独立原文核对时曾因Windows GBK终端无法显示部分字符而打印失败，仅影响展示；对应UTF-8 JSON来源片段已保存。r1—r7候选、v1/v2/v3诊断及历史索引保留；所有候选均待人工复核，v3的2/20仅指必需证据对应索引块读取齐备，不能称语义质量通过。

## 主代理独立验证与交付

本轮开始时复核上轮证据索引189项，全部SHA一致，见 `financial-evidence-candidate-review-20261028-r1/baseline-audit.json`。独立源码审查后补齐了整体收入解释、分部重列与合并口径区别、原文单位及表头定位、数字精度来源、复核表版本绑定和拒绝覆盖等行为；原始候选及失败记录不改写。

主代理没有调用构建者的候选验证函数，而是从原始字节另建DOM路径映射，重放20题、82处引用、单位/表头/inline context及数值/实际期间：`financial-evidence-candidate-review-20261028-r1/independent-candidate-audit-r7.json`通过。这是独立程序重放与Agent来源审阅，不是人工金融准确率。

最终相关专项共59项，0失败/错误/跳过；含既有49项相关范围及新增候选、定位和评分门回归，不能与之前轮次相加。记录 `financial-evidence-candidate-review-20261028-r1/final-tests/result.json`；未运行全仓Python、Go、容器/数据库或生产测试。

[可交给指定复核者的完整审阅包](../../artifacts/validation/financial-evidence-candidate-review-pack-20261028-r1/evidence-candidate-review-20.zip)包含已填好的候选答案、同源Markdown、绑定版本的返回模板、四份原始HTML文本副本及索引/manifest。19个载荷成员从实际ZIP重读逐一核对hash（另含包索引）；包内候选与r7逐字节一致，未放入保留测试原件。说明书明确复核方式是人工复核Agent候选，不冒称盲标或独立双人标注。可分批填写返回表，未填部分保持pending；格式合法不代表已经批准金标。

下一依赖：指定复核者先核对这20题并返回意见；据真实原文及复核意见修正开发标注，后续再补NVIDIA开发题、章节过滤和跨期取证。当前单次关键词前5候选的证据读取不足，不以更复杂检索或增加模型预算掩盖。完整50题、人工金标、真实token计数、真实模型质量/成本与阶段6正式接入仍未完成。本轮新网络请求、付费模型发送和生产操作均为0。
