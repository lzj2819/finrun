# 数据层优化实施记录（2026-11-04）

依据 `docs/study/附B-数据层代价与演进方案.md` 的判定，落地七项修复：孤儿 GC + 配额指标、双指纹、Decide 纯函数、zstd 压缩、Rapid 状态机、跨语言黄金样例、MONITOR_STALE。TLA+ 与 MinIO 按该文档"不做"清单不实施。合同决策见 [ADR-0021](../adr/0021-signal-fingerprint-dual-hash.md)。

## 1. 孤儿 GC 与配额指标

- `internal/artifacts/gc.go`：`HistoryStore.CollectGarbage(minAge, dryRun)` 全程持 `.quota.lock`；可达集＝扫描 `receipts/**` 解析回执，收集 `Dataset/Envelope/RawResponses/AnalysisEnvelope/AnalysisMetadata/SourceOperation.Evidence/ParentReceipt`（父回执递归，深度上限 64），回执字节自身的对象副本计入；删除 `objects/**` 中不可达对象与超过 24h 的 `.pending-*` 崩溃残留。失败即中止（fail closed）：不可解析回执、objects 内出现非 SHA 命名文件、有对象但零回执的库均拒绝回收。
- 触发点：Runtime 启动后与每日 09:00 定时（`monitor_loop.go`），失败记入指标不致命。
- 指标：`GET /v1/storage`（taskapi 会话鉴权，`StorageStatsProvider` 可选接口，无实现则 404）返回 `artifact_bytes_total/quota_bytes/quota_used_ratio/last_gc`；网页登录后拉取，≥80% 警告、≥90% 错误提示（`web/index.html` + `app.js`）。
- 配额语义：`reserve` 按未压缩逻辑字节保守预留；`Usage()` 计磁盘实际字节（压缩后）。

## 2. 双指纹（signal_hash）

- Python：`history_model.signal_hash()`（数据集级，写入封套可选键）；`history_metrics.signal_projection()`（观测级，`calculate()` 与 `observation()` 输出）。信号键集见 ADR-0021。
- Go：`internal/history/signal.go` `SignalHash` 镜像重算；`Validate` 接受并校验可选 `signal_hash`；`Envelope/FrozenHistory` 透传。
- 判重（`FinishHistoryCheck`）：`(signal_hash, state)` 相同 → 复用版本；`effective_hash` 不同 → `data_revision_no_signal` 事件（不建版本、不派发分析）。旧行空 signal 时按 effective 回退判重并在相同数据时回填，升级窗口不重铸版本。
- 迁移 v11：`history_monitor_versions.signal_hash text NOT NULL DEFAULT ''` + 索引。
- 规则投影与报告链（`history_reports.py`、research v2x reporting、Go 双处 marshal）同步携带 signal，发布比对一致；事件中文名进网页。

## 3. Decide 纯函数

`internal/taskstore/history_decide.go`：`DecideRulePublication(RuleDecisionInput) RuleDecision`，`publishHistoryMonitor` 的 8 分支全部抽出，SQL 事务只读写。表驱动测试覆盖 首见×2 × 异域 × unknown×基线 × disabled/removed/late × 全部规则态 × 旧版本 组合。

## 4. zstd 冷对象压缩

- 新依赖 `github.com/klauspost/compress v1.20.3`（go 指令 1.24→1.25，本地工具链 1.27.2 兼容；经 goproxy.cn 拉取）。
- 对象格式 `"FZ1" + 1B 版本 + 8B 未压缩长度 + zstd 帧`；**内容地址与 Ref.Size 仍按未压缩字节**，全部既有 SHA/回执/跨语言校验不变。小于 64B 或不可压缩载荷保持原样；旧对象原样可读，不迁移。
- `publish` 拆为 `publishEncoded(target, logical, disk)`：不可变性比较按逻辑字节，磁盘写压缩字节。损坏帧（magic 误报、截断、解压后长度不符）统一 `ErrCorrupt`。
- 回执 `receipts/**` 不压缩（小 JSON，GC 直接读取）。

## 5. Rapid 状态机测试

`internal/taskstore/history_rapid_test.go`（真实 PG，`FINRUN_TEST_DSN` 门控）：操作集 observe/late/unknown/publish/pause/resume/remove，每步后校验不变量：(1) 基准 (period_end, period_seq) 永不倒退；(2) 每版本至多一个分析 run；(3) `rule_resolved` 事件必出自 triggered 基线；(4) 基线状态只含 triggered/not_triggered（unknown 不推进）；(5) 发现水位永不倒退（同期更高修订序号允许推进——生产语义）；(6) 重复 signal 不铸新版本。默认 100 条随机序列约 30s。新依赖 `pgregory.net/rapid v1.2.0`。

## 6. 跨语言黄金样例

- `scripts/generate_history_golden.py` 再生成：三个市场受控封套写入验证过的 `signal_hash`；`contracts/fixtures/history-rule-golden.json` 固定分析输入（`history-analysis-plan-controlled.json`）的规则投影（rules/effective_hash/signal_hash/quality）。
- Python `tests/python/test_history_contract_golden.py` 与 Go `internal/history/golden_test.go`、`internal/taskstore/history_golden_test.go` 读同一文件：Python 重算须逐字段等于黄金；Go `Validate` 重算数据集 signal 须等于黄金值；黄金投影须通过 `ParseHistoryRules`。任一侧改规则语义，不重新生成黄金即两侧失败。

## 7. MONITOR_STALE

`Store.ReconcileHistoryMonitorStaleness`：启用中的监测 `latest_discovered ≠ latest_successful` 且发现后已完成 ≥2 次检查 → 记 `monitor_stale` 事件（事件键按版本去重，幂等）。只可见不自愈；暂停/移除不告警。启动与每日定时触发；网页事件名已映射。

## 验证

- Go：`build`、`vet`、`test ./...` 全过（taskstore 51s 真实 PG 全套，含新增 signal 判重、legacy 回填、Decide 矩阵、Rapid 100 序列、stale 对账、GC/编解码）；PostgreSQL 16 临时容器 `finrun-pg-opt`（127.0.0.1:55432）。
- Python：`unittest discover` 725 项全过、1 项缺 PostgreSQL saver 明确跳过（前次另有一次 Windows 临时目录清理文件锁偶发，与本次改动无关，复跑未再现）。
- 未运行：Docker 镜像、浏览器端到端、真实来源与真实模型。旧回执/对象零迁移；升级后首个检查按"相同数据回填"路径处理，不产生额外分析。

## 范围外（按附B"不做"）

lakeFS/DVC、Temporal、Pact、按时间删被引用数据、TLA+ 进 CI、MinIO 分层、Python 缓存逐出（缓存现状只进不出，风险已由本页记录，待单独决策）。
