# 阅读投影（附I）代价处置实施记录（2026-11-07）

依据 `docs/study/附I-阅读投影代价与演进方案.md`，落地 P0×1、P1×2、P2×1。决策见 [ADR-0028](../adr/0028-reading-projection-hash-binding.md)。

## 1. `html()` 身份澄清（P0，文档前提修正）

- 核对修正：`html()` 有测试调用（跨格式叙述一致甲骨文），非纯死代码；按文档第二选项保留并写死身份（docstring：仅测试导出，生产渲染是 `web/research-reading.js`）。

## 2. Markdown 哈希绑定（P1）

- [reporting.py](../../python/finrun_agent/research_v28/reporting.py)：`report['markdown_sha256']`（Markdown 计算后写入；端到端验证字段与 Markdown 字节一致）。
- [research28_bundle.go](../../internal/runtimeapp/research28_bundle.go)：`core` 排除新字段（与 `published_at` 同列）；3.0 带字段 → 字节校验、不重渲染；无字段 → 保留重渲染回退。
- [research-reading.js](../../internal/runtimeapp/web/research-reading.js)：两处 parent 拷贝同步排除字段。
- [reading.py](../../python/finrun_agent/research_v28/reading.py)：第四处重算点（`validate_reader` 重建时的 core 构建）同步排除——全量回归抓到的真实遗漏点，验证了"漏一处即误报"的风险预判。
- [research28_reader3_test.go](../../internal/runtimeapp/research28_reader3_test.go)：默认指向 `reader-preview/` 三市场归档产物（env 可覆盖）——跨语言一致性测试从默认 Skip 变为默认执行，三市场全过。
- 新增三态测试（有效/篡改/旧回退），全部通过。

## 3. 三端 canonical 向量（P1）

- [canonical-vectors.json](../../contracts/fixtures/canonical-vectors.json)：12 类向量（`build_canonical_vectors.py` 生成，源码用 chr() 构造、无字面控制字符）。
- 三端断言：Python 2 项、Go 1 项、node cjs（12/12）全过。
- [reader_v3.py](../../python/finrun_agent/research_v28/reader_v3.py) `assert_no_floats`：`content_hash` 前置断言树内无浮点（Go 整数白名单的 Python 显式镜像）；schema description 声明契约。

## 4. 三代只读化（P2）

- fixtures 脚本标注 1.0 为旧格式样例；渲染分支保留；旧版回归覆盖核对确认已存在（Go 2.0 渲染/拒绝、Python 1.0 ×17），不新增重复。

## 验证

- Go：`TestCanonicalVectors`、`TestResearch28BundleMarkdownHashBinding`（三态）、`TestReader3PythonGeneratedExports`（默认执行三市场）全过；build/vet 通过。
- Python：canonical 2 项、reading_v3 5 项、live 回放 3 项（含全链路报告构建写出新字段）全过；node cjs 12/12。
- 全量回归见 STATUS。

## 范围外（按附I）

CommonMark/Pandoc/AST、图表去重/放量、前端哈希优化（撤回）、`MERGE_PLANS`（P3）、JCS（方案 A）。
