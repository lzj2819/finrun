# 0025：Agent 链（上）代价处置——live 回放样例、观测与版本化 profile 注册表

日期：2026-11-06。状态：已实现并回归；`docs/study/附F-Agent链代价与演进方案.md` 优先级表中 P0×2、P1×1、P2×2 的落地（strict tool calling 实验因需真实付费发送不做；按行业 profile 因需数据合同升级不做）。

## 决策

### 1. 2.8 live 回归样例（附F 第八节，P0）

`contracts/fixtures/research-2.8-live-regressions.json`（1.4 MB）固化 2026-10-26 三市场 live 产物：冻结输入、三份编译文档、模型引用/节点引用、逐发送 usage 与请求 gate 哈希。由 `scripts/generate_research28_regressions.py` 从验证目录再生成。

回放测试（`test_research28_live_replay.py`）验证四层稳定：
- **编译器**：三份编译文档经 `validated_documents` 重校验（内部从内嵌 selection 重编译并要求相等），model_dump 往返逐字段一致；
- **钉住哈希**：`catalog_hash`/`plan_hash`/`findings_hash`/`review_contract_hash` 从冻结输入重新生成并等于固化值；
- **请求字节钉住**：CN/US 的 planner 请求与三市场 analyst 请求经 `build_node_request` 重建，其 gate `digest({snapshot_hash, request})` 与 live 审计记录的 `input_hash` **逐字节一致**——把 prompts/profile_for/catalog_for/compiler 钉死到线上真实字节（HK planner 为第二次尝试、含未归档的返修上下文，不可重建，仅做编译稳定性校验）；
- **工具确定性**：冻结 tool intents 重算的工具结果通过 `validate_results`。

原始线级回复不在仓库；fixture 明确标注为回放（非新模型质量证据）。任何对提示词/目录/编译器的改动都会先于此测试的请求哈希断言失败。

### 2. 观测（附F 第五、六节，P0）

- 工作流每次模型发送记录 `model send <phase>: request_bytes=<n>`、每次 accept 结算记录 `accept <phase> #<attempt>: ok|<error_code>`（stderr，与附E 测量同模式，零合同变更）。
- `scripts/agent_send_metrics.py` 汇总归档 live 运行：request_bytes p50/p95/max（实测 55,174/125,369/129,856，24.8% 上限）、planner 第二次使用率、失败码分布。

### 3. 容量回归（附F 第五节建议 2，P1）

`test_research28_capacity.py`：以真实 US findings（27 条）为基线，克隆至 `MAX_STATEMENTS=192`，经真实编码器 `model_findings` 外推最坏 reviewer 请求 = 261,300 B（49.8% 上限），断言 < 512 KiB。不实现分页/文件引用（报告判定余量充足）。

### 4. Mermaid 图自动生成（附F 第一节，P2）

`scripts/generate_research_graph.py` 从 `build_graph(None).get_graph().draw_mermaid()` 导出 `docs/design/research28-graph.mmd`；`test_research28_graph.py` 锁定图与代码同步；`CURRENT_ARCHITECTURE.md` 引用生成图。不做 Functional API 迁移（会拆掉 `saved.next == [node_for(state)]` 的恢复锚点合同）。

### 5. profile 注册表（附F 第三节，P2，最小版）

`profile_for` 改为按 `ACTIVE_PROFILE_VERSION` 从 `PROFILES` 注册表分派（`research-profile.1.0` 为唯一条目，输出与重构前逐字节一致——由回放测试的请求哈希钉住证明）。五必需槽位仍是产品合同；新槽位集必须注册新版本；不发明尚无消费者的管线 profile，不做按行业分派（`analysis_input.company` 仅四字段，属数据合同变更）。

## 明确不做（附F 判定）

Functional API 迁移、合并 gate/effect、提高引用/题数上限、Planner 3 次尝试、prompt cache 重排、strict tool calling（需真实付费发送的单市场对照实验，另需批准）、按行业 profile。
