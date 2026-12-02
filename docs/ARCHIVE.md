# 历史内容归档说明

日期：2026-11-14；2026-12-01 补充第二轮清理。

## 2026-12-01 第二轮清理归档

按用户确认的清理清单，以下非可再生成内容已移到项目外归档（保留原相对路径）：

`E:\pythonproject\finrun-cleanup-archive-20261201`

- `artifacts/validation/` 下 36 个无具名引用的验收与人工评价目录（2026-11-15/16）。
- `docs/research/`、`docs/RESUME.md`、`docs/study/`、`history-report/`：岗位调研、求职、学习与旧样例报告材料。ADR-0021~0031 与部分实施记录中引用的 `docs/study/附A~附J` 依据，按本归档路径定位。
- `docs/design/report-generation-20261025/CN-report-reading-design-initial-draft.md`：未批准初稿；`docs/evidence/report-design-proposal-20261025T104203Z.json` 中冻结的 SHA256 仍以归档件为准。
- `deploy/requirements-history-sdk-windows-py314.txt`：Windows Python 3.14 主机依赖快照；`docs/evidence/d1-history-20261020.json` 的哈希记录以归档件为准。
- `.taste-skill/`、`docs/presentation/`、`.git/`，以及 M6/M7 两组历史脚本（重复实现组 24 个、失效悬空引用脚本 11 个）。
- 例外保留 `scripts/evidence_bc_fixed_runner_v3.py`：被 `python/finrun_agent/recompiled_review_v1.py:83` 与 `scripts/prepare_recompiled_review_v1.py:50` 运行时 import。

完整清单、逐项动作与 SHA256 核验见归档中的 `migration-plan.json`、`migration-actions.jsonl`、`migration-verification.json`、`deletion-actions.jsonl`、`deletion-result.json`。核验结果：归档 476 文件哈希全部匹配，删除 128 项、0 失败，现役红线路径全部保留。

可再生成内容（`.cache/go-build/`、`.cache/go-mod/`、Runtime 构建上下文与二进制、Chrome 临时 profile、空临时目录、351 个 `.pyc`）直接删除，未归档；Go 模块缓存已确认可通过网络重新下载。

### 回归验证与已知边界（2026-12-01）

- Go：`go build ./...` 在模块缓存清空后联网恢复依赖并通过；`go vet ./...` 通过；`go test ./...` 仅 `TestHistoryQuotaSerializesIndependentStores` 出现 Windows `.quota.lock` 并发访问拒绝，单独复跑 `go test ./internal/artifacts -count=1` 通过，属宿主瞬时文件锁竞争。
- Python（项目验证所用的 Python 3.14）：全量 865 项、1 项既有依赖 skip；关闭测试临时目录删除拦截后仅 `test_independent_instances_cannot_oversubscribe` 报 Windows 临时 `.quota.lock` 并发 `PermissionError`。最小复现（不涉及任何被删文件）在同一宿主环境 8 并发中出现 2 次同类错误，确认与本次清理无关。用 WorkBuddy 内置 Python 3.13 运行会因缺少 httpx/pydantic/jsonschema 等主机依赖产生大量导入错误，不是项目回归。
- 24 项现役测试夹具、37 项红线路径全部复核存在；`history_services.py status` 仍返回配置就绪。注意该 `status` 只读取 `.cache/history-services.json` 标志，不探测服务健康；本次验证时 Docker daemon 未运行、8080 不可达，与清理前状态一致，未启动任何服务。
- 已知退化（不影响生产运行，但影响历史复现）：4 个保留脚本中的 7 处冻结哈希清单字符串仍指向已归档文件——`prepare_evidence_bc_corrected.py`、`prepare_evidence_bc_corrected_v2.py`、`prepare_evidence_bc_fixed_v3.py` 与 `validate_history_delivery.py`。原样执行需先按本归档路径把对应文件放回原相对位置。另有 ADR-0021~0031、`PROJECT_BLUEPRINT.md`、`docs/history/`、`STATUS.md:170`、`task_plan.md:4` 等文档链接指向已归档材料，按上文两个归档根目录定位即可；未改写冻结设计记录。
- 验证过程中重建的 Go 缓存、临时目录与测试新生成的工件已再次清除，项目最终状态与删除完成时的状态一致。

## 归档位置

本次深度清理将历史验证证据、报告工件、模型账本、旧配置备份、调研材料和历史脚本移到：

`E:\pythonproject\finrun-cleanup-archive-20261114`

归档保留原项目相对路径。例如原 `artifacts/validation/...` 现在位于：

`E:\pythonproject\finrun-cleanup-archive-20261114\artifacts\validation\...`

历史文档中的工件链接可按上述规则定位。私有配置和模型账本可能含敏感信息，归档目录仅作本机保存，不应公开分享。

## 完整性记录

- `migration-plan.json`：执行前审核的 318 项迁移清单。
- `migration-actions.jsonl`：逐项执行记录，支持中断恢复核对。
- `migration-verification.json`：迁移后的源路径移除和归档文件数/字节数独立核验。
- `active-test-fixtures.json`：因当前 Go/Python 测试依赖而恢复到项目内的夹具清单。

归档采用同一磁盘卷内移动，未覆盖已有文件。长路径校验使用 Windows 扩展路径支持。

## 项目内保留内容

- 当前 history 生产源码、共享合同、测试、构建输入和现役文档。
- 当前 Go/Python 测试实际读取的夹具；这些夹具见 `active-test-fixtures.json`，不能再次按普通历史工件清理。
- `.cache/history-services.json`：当前 history 服务配置，已删除废弃的用户口令键。
- `.env`、`.env.sec.local` 等私有配置；示例配置仅保留空占位符。
- `stage7_services.py`：仅作为 `history_services.py` 的基础模块，不再单独作为生产入口。
- Go 工具链；可再生成缓存已在深度清理后移除，后续构建可能需要联网恢复。

## 不处理的内容

Docker 容器、镜像和命名卷不属于项目目录。S7 容器已清理，但所属数据库、报告等命名卷保留，没有删除。当前 `http://127.0.0.1:8080` 由 history Runtime 提供服务。

## 离线演示

版本固定的 2.8 / reading3 真实演示和模拟预览仍在归档中，启动方式见 [启动与演示](DEMO.md)。这些材料不代表现行 3.2 / reading-policy 5.0 四角色生产链的验证结果。
