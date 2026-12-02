# 对照层与本地栈数据修复实施记录（2026-11-08）

两件事：修复研究链本地栈的数据采集（finrun-data:s6 旧镜像不支持 history 操作）；落地对照层（附J 象限：可枚举+可验证 → 程序做）。决策见 [ADR-0032](../adr/0032-position-layer.md)。

## 1. 研究链本地栈数据采集修复

**现象**：`POST /v1/history/runs`（CN·600519）在 fetch_history 17ms 内失败（CONTROL_REJECTED，0 次模型发送）。

**定位链**：operation 工件（`app.artifacts` 表 → `history/objects/` 目录，124 字节 `history_admission_rejected`）→ `{"code":"INVALID_INPUT","http_status":422,"execution_dispatched":false}` → 数据服务 schema 拒绝 → 栈内 `finrun-data:s6` 镜像的 `OperationInput.kind` 白名单**没有 history 系列**（旧构建）→ `history_services.py restart` 只重建 runtime 不重建 data 容器，改配置无效。

**修复**：`build_history_data_image.py`（58 个缓存 wheels 离线构建，akshare 1.19.1/edgartools 5.62.0 核对）→ `finrun-data:history-f52caf7054bd` → cleanup+start 整栈替换。

**结果**：CN·600519 研究任务全程成功（queued → running → **succeeded**，3 次真实模型发送），报告 `versions.prompt = research-nodes.3.0`——公平性审查（ADR-0031）首次在容器栈内 live 运行。27 条结论、12 期、阅读树 3.0。

## 2. 对照层（research-reading.3.0 / policy 3.1）

| 文件 | 变化 |
| --- | --- |
| [positions.py](../../python/finrun_agent/research_v28/positions.py)（新增） | `position_claims(report, latest)`：时点比率（debt_ratio/current_ratio）+ TTM 四家族的跨期位置；Decimal 比较、整数排名、封闭模板、≥3 期才生成 |
| [reader_v3.py](../../python/finrun_agent/research_v28/reader_v3.py) | build_projection 追加「对照与位置」节（position claims：空 source ids/空锚点）；notes 补位置声明；policy 3.1 |
| [research-reader3.schema.json](../../contracts/schemas/research-reader3.schema.json) | policy const 3.1；sections maxItems 3→4 |
| [test_reading_positions.py](../../tests/python/test_reading_positions.py)（新增） | 6 项：排名与序列一致、可比家族纪律（无累计金额跨期）、短序列静默、三市场 round-trip+markdown、篡改拒绝 |
| [test_research_reader_v3.py](../../tests/python/test_research_reader_v3.py) | 守护测试语义收窄：复述型 claims 仍须为空，position claims（程序计算、无结论复述）豁免并断言空引用 |

**三端零渲染改动**（Go 3.0 渲染器/网页 JS 通用迭代 sections；空数组通过 JS 准入校验与 Go anchor 正则）。

## 验证

- 新增 6 项 + reader_v3 11 项 + reading 5/17 项 + reading workflow 8 项 + 回放 3 项全过；Go Reader3/Bundle 归档测试过；
- 三市场归档 12 期报告全部生成对照节（6/6/5 条），validate_reader 重建比对闭环；
- Python 全量与 Go 全量回归见 STATUS。

## 范围外（按 ADR-0032）

同业对照（无冻结数据来源）、趋势外推、解读层（不可枚举+可验证，需另立合同）、S7 网页默认入口仍是 legacy claims 链的标注问题。
