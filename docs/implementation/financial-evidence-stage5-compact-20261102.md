# 阶段5紧凑证据投影（离线）

2026-11-02。`scripts/compact_evidence_stage5.py` 使用既有 r7 开发集候选，递归字典化重复字段名和重复字符串，保留数组顺序与全部值；候选内提供解码说明。`unpack(pack(evidence))` 对四份完整证据逐项等值，表格单元格、跨度、表头、单位、期间、脚注、状态和出处均在此比较范围内。原始完整结构另存于各公司 `audit_original_structure.json`；原始文件及索引保持不变。

输出 `artifacts/validation/financial-evidence-stage5-compact-20261102-r1`。AAPL B/C canonical JSON 分别为 2,203,904 / 43,203 字节，MSFT 为 7,202,555 / 47,614 字节。B 均高于既有 524,288 字节限制，没有截断或扩预算。Token、供应商封装和实际容量未在本次实现中测量。字节与 token 不能互换。

`sections_analysis.json` 保留所有检出的物理范围及重复标题，重叠块按原候选身份去重；不能据此证明物理范围连贯或逻辑章节完整。历史 C 为模拟读取记录。模型能否可靠理解紧凑表示、章节是否完整以及真实请求是否可容纳仍待独立评测；本包不授权模型调用或生产接入。

验证：`python -m unittest discover -s tests/python -p test_compact_evidence_stage5.py -v`：2 项通过，无跳过。构建时对四份完整候选做展开等值验证。原始 r7 的独立校验可通过 `python scripts/prepare_evidence_stage5_comparison.py verify artifacts/validation/financial-evidence-stage5-preparation-20261102-r1/comparison-pack-r7` 复查。此投影没有独立防篡改封存机制，不能作为可执行付费包。
