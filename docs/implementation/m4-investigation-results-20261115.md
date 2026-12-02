# M4：调查型 Agent 离线垂直切片实施记录

日期：2026-11-15  
状态：离线原型验收完成；未接生产，真实模型与M5对照未执行  
前置：[M4施工设计](m4-investigation-20261115.md)

## 1. 实际交付范围

新增独立 `investigation-report.1` 原型：

```text
Planner提出最多2个问题
→ 程序执行主检索与反证检索
→ Analyst读取实读原文，可请求一次补查
→ 程序校验Claim、身份、期间与已读引用
→ Reviewer接受/修正/拒绝
→ 最多一次修正与复审
→ 保存可离线回放的报告与工具账本
```

该模块没有被 `research_v28`、Go Runtime、Worker、生产网页或监测引用，没有部署到8080，也没有真实模型调用。它证明的是离线控制与证据边界，不证明真实模型的语义研究质量。

## 2. 主要实现

- `python/finrun_agent/investigation.py`
  - 封闭 `investigation-plan.1`、`investigation-analysis.1`、`investigation-review.1` 合同。
  - 复用 `EvidencePack` 中的现有解析文档与 `RetrievalSession`，绑定公司、文档hash、parser版本和实际报告期。
  - Claim仅允许 `observation | company_explanation | unresolved`；只能引用本run实读的 `document_sha256:block_id`。
  - 模型正文和可选假设不得引入数字或URL；观察不得直接断言因果；公司解释必须有公司/管理层归属。
  - 补查前校验Analyst输入hash；补查只允许一次，第二次必须提交终稿。
  - Reviewer必须覆盖每个Claim且不得重复；reject不发布，revise必须变化并重新校验、复审。
  - 只有至少一条accepted且非unresolved的Claim时，报告才是 `succeeded`。纯unresolved不触发无意义的Reviewer发送。
  - 仅接受显式 `offline_mock = True` 的模型对象；未标记对象在任何发送前以 `OFFLINE_MOCK_REQUIRED` 拒绝。
  - 最多5次节点发送；保存请求/回复hash、模型回复、检索ledger和实际读取覆盖，可离线重建同一报告。
- `python/finrun_data/sec_retrieval_v4.py`
  - 既有检索器由固定两份文档扩展为1–2份；文档/索引/块hash、读取来源和32总工具/8搜索/12读取上限保持。
- `contracts/schemas/investigation-report.schema.json`
  - 固定 `investigation-report.1` 的状态、问题、Claim、未解决项、证据覆盖、工具ledger、模型步骤和各类内容hash。
- `scripts/run_investigation_demo.py`
  - 只生成显式Synthetic Co合成输入；本地脚本根据实际工具输出选择证据，不预置正确块ID。
  - 输出每例 `report.json`、`replay.json`、`report.md`，以及汇总和SHA-256清单。

## 3. 定向验证

`tests/python/test_investigation.py` 最终 **18/18通过**，覆盖：

1. 公司解释、实读证据、正常审查与离线回放；回复篡改拒绝。
2. Analyst一次主动补查及工具ledger中的实际query。
3. 假引用/未读引用、数字、URL、观察因果过强和公司归属缺失拒绝。
4. 重复问题、未知指标、未知文档、公司不匹配、无效期间拒绝。
5. 补查前hash不匹配拒绝；第二次仍要求搜索时拒绝。
6. 真实空检索与主动证据不足均输出unresolved；纯unresolved不调用Reviewer。
7. Reviewer reject不发布；缺失审查决定拒绝。
8. revise必须改变草案；反复revise在5次总发送内以 `REVIEW_EXHAUSTED` 停止。
9. 文档内指令文字不改变权限；保存文档块篡改拒绝。
10. 未显式标记的模型对象调用次数保持0；输出通过JSON Schema。
11. 测试脚本实际选中包含 `Management attributed` 的解释段，而不是仅检查引用非空。

这些是受控合同/程序测试。Reviewer接受不等于自然语言语义已被独立证明正确。

## 4. 离线演示

最终证据：`artifacts/validation/m4-investigation-20261115T022753Z/`。每例均在写盘并重新读取排序后的JSON后完成回放。

| 场景 | 状态 | 本地节点回复 | accepted Claim | 工具/搜索/读取 | 回放 |
|---|---|---:|---:|---:|---|
| normal | succeeded | 3 | 1 | 5/2/2 | 报告逐字段相等 |
| search_more | succeeded | 4 | 1 | 8/3/2 | 报告逐字段相等 |
| unresolved | unresolved | 2 | 0 | 2/2/0 | 报告逐字段相等 |
| reject | unresolved | 3 | 0 | 5/2/2 | 报告逐字段相等 |
| revise | succeeded | 5 | 1 | 5/2/2 | 报告逐字段相等 |

所有报告均通过 `investigation-report.schema.json`，`summary.json` 明确记录 `source_provenance=synthetic`、`external_model_calls=0`、`production_dispatch=false` 和 `real_model_quality_validated=false`。

首份中间演示 `m4-investigation-20261115T014030Z` 保留：当时脚本按排序首块引用到章节标题，不能作为语义支持证据。随后脚本改为根据实际 `source_text` 选择管理层解释段；最终正常例引用 `/html[1]/body[1]/p[3]`。这项修正只改善受控演示选择，不被包装成真实模型质量提升。

`m4-investigation-20261115T014305Z` 也不能作为最终回放证据：M5实际export发现其内存回放通过，但排序JSON写盘后请求文本键顺序不同，触发 `REPLAY_HASH_MISMATCH`。已将请求数据和输出Schema统一为排序、紧凑JSON，并把演示验收改为写盘重读；新 `022753` 工件五例通过。旧工件不修改，缺陷及修复均保留。

## 5. 回归与复现

```powershell
$env:PYTHONPATH = 'tests/python;python;scripts'
python -m unittest tests/python/test_investigation.py -v
python scripts/run_investigation_demo.py
./scripts/go.ps1 test ./...
./scripts/go.ps1 build ./...
./scripts/go.ps1 vet ./...
```

- Go全量test/build/vet已通过。
- 第一轮Python全量823项实际结束：821通过、1失败、1个既有依赖跳过。旧r8执行包唯一变化的pinned输入为 `sec_retrieval_v4.py`，因此在Approval检查前正确报 `FROZEN_PACK_INPUT_CHANGED`。
- 未修改旧包或放宽 `verify_pack`。现将真实旧包完整性拒绝单列为回归；Approval测试显式mock完整性函数，只隔离测试回执拒绝。审批/调查/检索相关30/30通过。
- 第二轮Python全量824项、599.188秒，823通过、1个既有依赖跳过、exit 0。首轮失败及修复均保留，不用最终结果覆盖历史。
- 后续M5实际导出发现并已修复排序JSON磁盘回放缺陷；真实评测合同加入后最新全量837项、913.997秒，836通过、1个既有依赖跳过，Go test/build/vet通过。

## 6. 未交付范围与M5门槛

- 没有真实模型、真实新研究、在线来源请求或生产部署。
- 没有接入LangGraph/Go checkpoint、运行权限、现有reading5或生产UI；本原型不替换当前M3链。
- 反证检索是有限BM25词项，不保证跨语言或语义完整性；读取覆盖也不等于整份公告语义覆盖。
- 尚未证明模板外问题、有效新发现、证据支持率、语义纠错或用户任务改善。

M5必须使用同一冻结输入，对比确定性基线、当前生产链和该调查回路，分别记录证据支持、补查贡献、正确拒答、语义false pass、成本与用户任务。没有实际增量收益时，保留当前更简单的生产链。
