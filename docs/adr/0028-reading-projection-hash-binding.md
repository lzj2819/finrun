# 0028：阅读投影代价处置——Markdown 哈希绑定、三端规范化向量与身份澄清

日期：2026-11-07。状态：已实现并回归；`docs/study/附I-阅读投影代价与演进方案.md` P0×1、P1×2、P2×1 的落地。阅读树体积、前端哈希、图表数量按文档不做；`MERGE_PLANS`（P3）与 JCS 迁移（方案 A）不做。

## 决策

### 1. `reader_v3.html()` 身份澄清（附I #7，P0——文档前提修正）

核对发现文档前提部分有误：`html()` 并非零调用——[test_reading_v3.py](../../tests/python/test_reading_v3.py) 以它为甲骨文验证 HTML/Markdown/zip 三导出的叙述一致与证据锚点。按文档第二选项落地：**保留并写死身份**（docstring 明确"仅测试导出，生产网页渲染是 web/research-reading.js，禁止接入任何运行时路径"），消除"两套网页实现"的误导而不删除真实的跨格式一致性检查。

### 2. Markdown 哈希绑定（附I #1，P1，方案 B）

运行时从"Go 重渲染比对"改为"哈希绑定校验"：
- Python `candidate()` 在 Markdown 计算后写入 `report['markdown_sha256']`（在 reading 树构建之后，不进树、不进 `content_hash`）；
- 四处 parent-哈希重算点（Go `core` 循环、浏览器 parent 拷贝 ×2、Python `validate_reader` 重建时的 core 构建）像排除 `published_at` 一样排除该字段——全量回归实际抓到了第四处遗漏，Python 的 `source_report_hash` 在字段存在前已固化，排除保证新旧两端重算一致；
- Go `research28Bundle`：3.0 报告带字段 → 校验 `sha256(markdown)==字段`，不再运行时重渲染；**旧报告（无字段）保留独立重渲染回退**（expand/contract，跨语言测试的三市场旧产物自动覆盖回退路径）；
- `TestReader3PythonGeneratedExports` 默认指向 `reader-preview/` 归档三市场产物（env 可覆盖），跨语言一致性从"手动 opt-in"变为**默认门禁**。三态测试（有效绑定/篡改拒绝/旧回退）落地。

### 3. 三端 canonical 向量（附I #8，P1，方案 B）

- `contracts/fixtures/canonical-vectors.json`：12 类向量（整数/负数/零/非 ASCII/控制字符/引号反斜杠/U+2028/BMP 键序/嵌套/bool-null/空串/空容器），由 `scripts/build_canonical_vectors.py` 用 Python 实现生成；
- 三端各跑断言字节一致：Python `test_canonical_vectors.py`、Go `TestCanonicalVectors`（经 `agentJSON`）、`scripts/check_canonical_vectors.cjs`（node，实测 12/12）——"三端一致"从碰巧变成测过；
- **隐式保护显式化**：`reader_v3.assert_no_floats` 在 `content_hash` 计算前断言树内无浮点（Go `regexpInteger` 的 Python 侧前置镜像，浮点在构建时失败而非下载时）；reader3 schema description 写明"数字仅允许字符串与整数"。

### 4. 三代并存只读化（附I #2，P2）

生产仅产 3.0（既有事实）；fixtures 脚本标注"1.0 仅用于旧格式兼容样例"；1.0/2.0 渲染分支保留，回归覆盖核对确认已存在（Go `research28_reader_test` 覆盖 2.0 渲染与拒绝路径、Python `test_research_reading.py` 17 项覆盖 1.0），不新增重复测试。

## 明确不做（附I 判定）

CommonMark/Pandoc/自抽 AST（生成侧无标准可套）、去图表重复（8.8%）、放开图表数量（产品规则）、前端哈希优化（撤回）、`MERGE_PLANS` 表驱动（P3 提前抽象）、采用 JCS（所有现有哈希会变，需版本迁移）。
