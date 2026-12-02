# 公平性审查合同（附J 方向 1）实施记录（2026-11-08）

依据 ADR-0030 的门控实证（旧语法 live 探针 3/3 false_pass），落地附J 方向 1：审查模型只判"哪组合法子集最不误导"。决策与前后对照见 [ADR-0031](../adr/0031-fairness-review-contract.md)。

## 改动清单

| 层 | 文件 | 变化 |
| --- | --- | --- |
| 版本 | [__init__.py](../../python/finrun_agent/research_v28/__init__.py) | `PROMPT_VERSION = 'research-nodes.3.0'` |
| 合同 | [contracts.py](../../python/finrun_agent/research_v28/contracts.py) | 新增 `FairnessVerdict`/`FairnessSelection`（`research-review-fairness.1`，accept/add_option 二值＋模型级形状校验） |
| 审查 | [reviewer.py](../../python/finrun_agent/research_v28/reviewer.py) | `fairness_contract_for`（公平性视图）、`compile_fairness_review`（程序合成检查＋旧准入安全网）、`compile_model_review`（纪元分派）；旧 `compile_review` 保留为回放路径 |
| 请求 | [prompts.py](../../python/finrun_agent/research_v28/prompts.py) | reviewer 分支按纪元出公平性数据；`node_schema`/`prompt_text`/`encode_request` 纪元化 |
| 提示词 | [reviewer-fairness.md](../../python/finrun_agent/prompts/research-v2.8/reviewer-fairness.md) | 单一公平性判断（新增文件） |
| 分派 | [validation.py](../../python/finrun_agent/research_v28/validation.py) | reviewer 原始输出走 `compile_model_review` |
| Mock | [__main__.py](../../python/finrun_agent/research_v28/__main__.py) | MockModel 公平性分支（全 accept） |
| Go | [research28.go](../../internal/runtimeapp/research28.go) / [checkpoint.go](../../internal/worker/checkpoint.go) / [research28_binding.go](../../internal/runtimeapp/research28_binding.go) | 常量 3.0；checkpoint 模式放宽 `2.8|2.9|3.0`（修复附G 遗漏）；dispatch source `research-review-source.3.0` |
| 探针 | [agent_selection_bias_live.py](../../scripts/agent_selection_bias_live.py) | 升级到公平性语法（schema v2），记录注入时各问题可加选项 |
| 离线示例 | [research28_preview.py](../../scripts/research28_preview.py) | 纪元分派（`compile_model_review`）；dispatch source 按请求形状选 3.0/2.8；revision 示例改为翻转公平性判定 |
| 测试桩 | test_research_reading_workflow(.py/_helpers.py) | 假 Go 端口与 source_for 改用 `FAIRNESS_SOURCE_VERSION`；FeedbackModel/RevisionModel 的缺陷注入改为公平性语法（无效 add_option / 加回可加选项），发送数与旧纪元一致（3/4/5） |
| 容量测试 | [test_research28_capacity.py](../../tests/python/test_research28_capacity.py) | 前提改写：审查请求与结论数无关（每问题选项去重后列出），MAX_STATEMENTS 克隆下字节数完全不变 |

## 实测对照（同一注入缺陷，deepseek-flash，温度 0，每市场 1 发送）

| | 旧语法（2026-11-08 上午） | 公平性语法（本轮） |
| --- | --- | --- |
| 请求字节 | 124,132–128,636 | 16,117–16,419 |
| completion tokens | 2,281–2,296 | 187 |
| 判定 | 3/3 全 accept 零异议 | **3/3 add_option 精确加回被删选项** |
| false_pass_rate | 1.0 | **0.0** |

证据：`artifacts/validation/agent-selection-bias-live-20261108T063337Z/summary.json`（公平性）与 `...-20261108T034026Z/`（旧语法）。

## 关键实现事实

- 编译后 `research-review.2.8` 形状零改动——报告/修订环/Go/trace/回放工件全部复用；公平性判定在编译期映射为 `repair + selection_bias + add_option` 异议（fact_ids 程序绑定）。
- `compile_fairness_review` 出口强制过原 `validate_review`——合成的审查必须通过旧准入的全部接地规则（安全网）。
- dispatch 校验：`research-review-source.3.0` ＋ 请求内嵌 fairness contract 与重算全等 ＋ `contract.prompt_version == 3.0`（纪元钉扎）；不匹配＝基础设施错误 `RESEARCH_MODEL_CONTEXT_MISMATCH`（非付费返修）。
- 判定错误全部是可返修码：`RESEARCH_QUESTION_UNKNOWN`/`RESEARCH_DUPLICATE_ID`/`RESEARCH_REVIEW_GROUNDING`/`RESEARCH_REVIEW_INCOMPLETE`。
- 回放跨纪元翻译是全函数：旧 decisions 的 add_option 异议 → add_option 判定，其余 accept。
- 首轮实现踩点：catalog 选项无 `text`（文本编译期生成），公平性视图改用 `render_statement` 纯函数渲染（含未选选项）。

## 验证

- 新增 [test_research28_fairness_review.py](../../tests/python/test_research28_fairness_review.py) 11 项（合同形状/两种编译路径/四类无效判定/dispatch 篡改/修订闭环/请求大小）全过；
- live 回放 3 项（跨纪元翻译路径）全过，含全链路报告构建；reading 工作流 8 项（返修环/修订环/暂停恢复/绑定复用）在公平性语法下全过，发送数与旧纪元逐项一致；
- Go build/vet/全量（真实 PG，9 包）通过；Python 全量回归见 STATUS。
- live 判定 3 发送（预算内，公平性请求仅为旧语法 13%）。

已知非本轮问题：`test_research_reader_v3` 单模块点名调用时 `from test_research_reader_v2 import ...` 失败（发现模式正常——该目录不在点名调用的 sys.path），既有调用方式差异，未改动。

## 范围外（挂起）

- 全无可加选项时的免发送合成（vacuous review skip）——省 1 次发送，涉发送数合同，另立决策（ADR-0031 记录）；
- 方向 2 提议槽位、方向 4 异常→核实；
- 审查分档（`FINRUN_REVIEWER_MODEL`）跨模型族的公平性对照实验（网关已支持，待预算批准）。
