# Agent 链中段（附G）代价处置实施记录（2026-11-06）

依据 `docs/study/附G-Agent链中段代价与演进方案.md`，落地 P1×3 与 P2 两项；变体库按报告前置条件转为度量交付。决策见 [ADR-0026](../adr/0026-agent-mid-chain-quality-signals.md)。

## 1. `versions.metrics`（P1）

- [reporting.py](../../python/finrun_agent/research_v28/reporting.py)：versions 块新增 `'metrics': METRICS_VERSION`（单一来源 `finrun_tools.history_metrics.VERSION`）。
- 回放测试新增**完整报告构建**用例：从冻结 US 案例组装 candidate（文档/工具结果/metadata 均来自回放素材），断言 `versions.metrics` 与 `versions.prompt`——2.8 系首个不经 Docker 的全链路报告构建测试。

## 2. 质量信号（P1 + P2 度量）

- [agent_statement_quality.py](../../scripts/agent_statement_quality.py)：每市场 blocked 占比（missing_dependency/relation_unavailable）、每主题 analysed/blocked、谓词种类、同头句占比（前 10 字符）。实测复现附G：US 37% blocked（missing=9 unavailable=1）、CN 7%、谓词 CN 8/US 6 种、同头句 96–100%。
- 报告构建时 stderr `report quality: statements=N blocked=M predicates=K`；不进发布闸门。

## 3. 按节点请求字节（P1）

- [agent_send_metrics.py](../../scripts/agent_send_metrics.py) 按节点分组：planner p95=62,117（11.8%）／analyst 49,917（9.5%）／reviewer 129,856（24.8%），与附G 表一致。选项空间不优化。

## 4. 时点公式文本 + 版本升级（P2，合同变更）

- [semantics.py](../../python/finrun_agent/research_v28/semantics.py)：instant 区间渲染 `<end> 时点 / instant / <stage>`，区间不变（实测两种渲染各就各位）。
- 版本：`PROMPT_VERSION` → `research-nodes.2.9`（[research28.go](../../internal/runtimeapp/research28.go) 同步）；`presentation_version` → `research-presentation.2.9`。
- **附F 回放资产纪元化**：fixture 记录 `prompt_version: research-nodes.2.8`（源纪元）；回放测试同纪元全量字节钉住，跨纪元降级为纪元无关断言（planner 文档重校验＋工具重算）＋纪元重建（模型选择重绑当前目录哈希后经当代编译器重建 analyst/reviewer 并完整构建报告）。实测确认所有节点请求内嵌 prompt 合同 → 版本升级按设计移动全部 gate 哈希，planner 钉住亦属纪元锁定。
- 容量测试同步改为"重绑后的当代基线"（2.8 纪元实测 129,856 保留为注释）。

## 验证

- v28 相关 11 项测试（回放 3、容量 1、画像 3、图 1、live gate 3）全部通过；Go `build`/`vet` 与 research28 PG 测试通过。
- 时点渲染与区间渲染实测各就各位；版本升级后纪元降级路径按预期工作（3 项回放测试在 2.9 纪元全过）。
- 全量回归见 STATUS。

## 范围外（按附G）

谓词变体库（度量已交付，等读者反馈）、LLM 改写、NLG 引擎、Drools/OPA/DMN、动态主题、目录压缩、关系声明化（P3）、prompt cache。
