# 0026：Agent 链（中）代价处置——引擎版本可见、质量信号与时点公式文本

日期：2026-11-06。状态：已实现并回归；`docs/study/附G-Agent链中段代价与演进方案.md` P1×3、P2 中两项（时点公式文本 + 重复度度量，后者并入质量信号工具）的落地。谓词级变体库按报告自身前置条件（"有反馈再做、先测再改"）转为度量交付；关系声明化（P3）、动态主题、目录压缩、LLM 改写、规则引擎不做。

## 决策

### 1. `versions.metrics`（附G 第 7 节，P1）

报告 `versions` 块新增 `metrics: history-metrics.1.0`（引自 `finrun_tools.history_metrics.VERSION` 单一来源）。引擎版本从"藏在每条事实的 formula_id 里"变为报告头部可见。纯增量字段，无消费者做严格键集校验，不影响任何哈希。配套测试成为 2.8 系首个**完整报告构建**测试（从冻结 US 案例组装 candidate：文档、工具结果、metadata 全部来自回放素材）。

### 2. 质量信号（附G 第 8 节 P1 + 第 1 节度量 P2）

- `scripts/agent_statement_quality.py`：读归档三市场报告产物，输出每市场 blocked 占比（missing_dependency / relation_unavailable）、每主题 analysed/blocked 比例、谓词种类数、同头句占比（前 10 字符）。实测复现附G 数字：US blocked 37%（missing=9 unavailable=1）、CN 7%、谓词 CN 8 种 / US 6 种、同头句 96–100%。
- 报告构建时 stderr 记录 `report quality: statements=N blocked=M predicates=K`——质量信号进验证证据与运行日志，**不进发布闸门**（N 无依据，硬闸门会逼模型凑数）。

### 3. 按节点请求字节（附G 第 4 节 P1）

`agent_send_metrics.py` 增加 planner/analyst/reviewer 分组 p50/p95/max。实测：planner p95=62,117（11.8% 上限）、analyst p95=49,917（9.5%）、reviewer p95=129,856（24.8%）——与附G 表格一致。选项空间维持"不优化"。

### 4. 时点公式文本 + prompt/presentation 版本升级（附G 第 9 节，P2）

`formula_text` 的依赖区间在 `basis == 'instant'` 时渲染为 `<end> 时点 / instant / <stage>`（原为 `None..<end> / instant / <stage>`），区间字段不变。该文本经 `semantic_catalog` 同时进入模型请求（`input_hash`）与编译文档（`semantic_hash`/目录哈希），按报告要求随版本升级整体落地：

- `PROMPT_VERSION` `research-nodes.2.8 → 2.9`（Python `__init__.py` 与 Go `research28Prompt` 同步）；`presentation_version` `2.8 → 2.9`；
- 旧暂停检查点按既有兼容语义判为不兼容（版本门的预期用途）；
- 附F 回放资产引入**纪元语义**：fixture 记录源纪元 `prompt_version`；同纪元做全量字节钉住（文档、目录/合同哈希、planner/analyst 请求 gate 哈希——实测确认每个节点请求都内嵌 prompt 合同，版本升级本身即移动全部哈希，planner 也不例外）；跨纪元自动降级为纪元无关断言（planner 文档重校验、工具结果重算）＋**纪元重建路径**：把固化的模型选择（selection/decisions，绑定派生 ID 跨纪元稳定）重绑当前目录哈希后在当代编译器下重建 analyst/reviewer 并完整构建报告——报告合同在每个纪元都有测试覆盖，直到下一轮 live 验证重生成 fixture 进入新纪元。

## 明确不做（附G 判定）

谓词级变体库（先测再改：度量已交付，等读者反馈）、LLM 改写、Arria/Wordsmith 类引擎、Drools/OPA/DMN、动态主题、目录压缩、关系规则表声明化（等第三条关系）、prompt cache（附F 已判）。
