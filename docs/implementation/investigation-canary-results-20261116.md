# 冻结证据调查 Canary 实施与受控验证结果

日期：2026-11-16  
状态：实现与隔离验证完成；默认关闭，未部署、未启用生产灰度  
前置：[接入设计](investigation-production-canary-20261116.md)、[生产候选对照](investigation-comparison-20261115.md)

## 1. 交付边界

本轮完成独立 workflow 与 Runtime/Worker 控制链接入，但没有替换当前生产链：

- workflow：`finrun-investigation-agent.1.0`
- prompt：`investigation-nodes.1.0`
- reading：`investigation-reading.1.0`
- Worker protocol：15
- 每 run 最多 5 次模型发送、900 秒活动预算
- `FINRUN_INVESTIGATION_ENABLED` 缺省为关闭；服务脚本未写入私有配置来启用它
- 监测仍固定旧 workflow，公共研究提交结构不接受冻结原文或主机路径
- 未执行真实模型、真实 CN/HK/US canary、自动公告发现/下载或生产切换

新链路为：

```text
fetch/固定输入校验
→ planner gate/effect
→ 初次检索 gate/effect
→ analyst gate/effect（允许一次补查或一次修正）
→ reviewer gate/effect（纯 unresolved 跳过）
→ publisher gate/effect
```

每个 effect 均复用现有 attempt/epoch/permit、operation 账本、PostgreSQL checkpoint 和正式发布事务。模型不选择 Worker 入口，不拥有检索、数值、证据准入、预算或发布权限。

## 2. 主要实现

### 冻结输入与身份

新增 `investigation-canary-input.1`：包含 snapshot、documents、manifests、完整 identity 与 provenance。Runtime 内部受控入口先把规范化对象写入内容寻址存储，`HistoryRequest` 只保存 `investigation_input_ref` 的 hash/size。

snapshot.company 与每份 manifest 必须同时匹配 market/code/company/source_company_id；报告期、文档 hash、parser/retrieval profile 和 sample/online 也参与校验。来源注册表禁止请求头、Cookie、授权信息和响应正文。公开 API 不调用该内部提交入口。

真实实验包只能由 `scripts/adapt_investigation_canary_input.py` 在 operator 显式提供完整身份后适配；不根据公司名称猜测证券身份。本轮真实执行使用明确合成的 `contracts/fixtures/investigation_canary_input.json`。

另已离线适配三份保留公开冻结输入：CN/HK 各 1 份 bilingual PDF，US 2 份 SEC 比较期 HTML。三者的完整身份、文档 hash、parser/profile、OCR/几何字段和 provenance 均通过 `projection` 复核；US 比较期文档不要求与最新财务线索同日，但全部期间不匹配仍拒绝。证据：`artifacts/validation/canary-input-adaptation-20261116/manifest.json`。该步骤没有创建生产 run 或生成新报告；三份真实输入连同合成 fixture 均通过 Go/Python 完整 canonical hash 一致性测试。

### Go permit、预算与恢复

- `BudgetFor("history_investigation")` 为 5 次发送/900 秒，run 创建时持久化，恢复不重置。
- protocol 15 固定映射 `finrun_agent.investigation_v1`；protocol 14 与旧 approval 白名单保持独立。
- checkpoint 仅投影安全元数据，最多 5 个模型引用和 2 个检索引用，禁止旧 Interpreter 节点跨入。
- protocol 15 没有 metrics 阶段，候选 summary 允许空 `metrics_ref`；旧协议仍要求原引用，未使用伪 hash。
- 模型结果未落账继续按现有 unknown 规则禁止原 run 重发；只能由相同冻结输入创建新 run 和新预算。
- schema v14 仅允许带内部冻结输入引用的 `history_research` 使用 `sample`，其他来源约束不变。

### 固定 effect 与发布

固定输入校验、检索、节点接受、候选生成均在无网络 sandbox 中运行。Go 根据 operation 账本重新取回计划、实读集合、模型回复和父节点，不能由 Python 自带正文绕过。

Publisher 同时核对初次/补查检索链、全部模型 operation、内容 hash、run/workflow/prompt/reading 身份。独立报告没有旧四条财务规则投影；只有新 workflow 允许空规则投影，旧 history 仍严格校验。

报告为 `investigation-report.1` + `investigation-reading.1.0`，含问题、accepted Claim、未解决项、证据 refs、覆盖/OCR、工具与模型账本、content hash。API 支持 JSON/Markdown/ZIP，owner 检查不变。工作台复用现有 run 路由、控制与 trace，仅新增独立渲染，不冒充 reading5。

## 3. 验证证据

### 主机与离线合同

| 范围 | 结果 |
|---|---|
| Python investigation 新旧定向 | 33 项通过 |
| 新 workflow 语义/恢复/Schema/适配 | 13 项通过；含正常、一次补查、一次修正、9 节点逐一暂停恢复、二次补查拒绝、unknown 禁止重发、篡改、比较期、共享 Schema 与适配器边界 |
| Go protocol/sandbox/budget/report | 相关包通过；protocol 14 回归、protocol 15 独立入口、5 次 checkpoint 上限、schema14、独立 reading 与跨语言 hash |
| JavaScript | 7 个文件 `node --check` 通过 |
| 完整 Python/Go 全量 | 待最终汇总，见本文第 5 节 |

其中三项 JSON Schema 测试只在宿主机执行；验证镜像未安装 `jsonschema`，没有为测试安装新依赖。Linux 镜像内其余 30 项调查测试实际执行通过，无 skip。

### 真实 Docker/PostgreSQL Mock 验收

最终验证 Worker：`sha256:f49287c3195c677bdba7d02abff05bb637ec7987081fe3e1dc92c38e36c13e6d`。  
证据：`artifacts/validation/agent-a1-acceptance-20261116T121659Z-48628b/manifest.json`。

| 场景 | 实际结果 |
|---|---|
| 正常合成冻结输入 | 3 次 Mock 发送，独立 JSON/Markdown/ZIP 正式发布，最终 checkpoint=done |
| Analyst 前暂停并恢复 | 真实 PG checkpoint 保持同一输入与预算；新 epoch 继续，无重复模型或重复报告 |
| model_finish 回调丢失 | 原 run 保留 1 次 unknown/未确认结果，禁止恢复重发；只通过新 run/新预算重试成功 |
| 默认关闭 | 真实 PG 中 failed，0 operation、0 模型、0 报告，不创建 Worker |
| owner/资源边界 | foreign owner 不可读；Worker/tools 清理完成，独立网络/PG/容器全部清理 |
| 外部请求 | 外部模型 0、外部来源 0；没有真实公司语义质量声明 |

### 现役 2.8 兼容

现役 2.8 使用 `sha256:2eb5945b7d4ae65904bcb35f5c3590a3e772433da7d8c54f421cde1053e6e209` 完成真实 Docker/PostgreSQL Mock 验收：4 次发送、reading5、暂停恢复、unknown 与 cancel 均通过。  
证据：`artifacts/validation/agent-a1-acceptance-20261116T115343Z-6f1b9b/manifest.json`。

这证明新增代码未破坏现役链的受控执行，不等于生产环境已升级，也不证明真实模型质量。

## 4. 失败与修复记录

所有失败工件均保留，未以最后一次通过覆盖历史：

1. TypedDict 漏声明 `planner_calls`，补齐状态字段后恢复测试通过。
2. protocol 批量扩展一度影响 protocol 14 live 条件，拆成独立 14/15 校验并新增回归。
3. 首个 overlay 漏复制新提示词，Linux 测试暴露后修复；`jsonschema` 依赖明确列为 host-only。
4. 冻结输入使用旧 `snapshot.Canonical` 不支持数组，改用支持数组/整数的 `agentJSON`，增加 Go/Python hash 向量。
5. `sample` 被旧数据库约束拒绝，增加仅限内部冻结研究的 schema v14。
6. 工具 deadline 误传 60 秒，恢复既有 30 秒上限。
7. Publisher 初版漏传 `model_steps`，Go metadata 补齐。
8. 独立报告被旧财务规则投影和 metrics summary 拒绝，分别增加 workflow 限定规则与 protocol 15 空 metrics 语义。
9. 默认关闭 PG 测试漏初始化 historyFiles，修正测试并增加依赖缺失拒绝。
10. 2.8 验收历史证据挂载和期望存在漂移：使用只读 `/tmp` 归档；现役实际为 4 发送/reading5，更新验收期望而不改旧 pin。

## 5. 最终回归汇总

- Python 全量：865 项，864 通过、1 个既有依赖 skip，483.282 秒，exit 0。
- Go：`test ./... -count=1`、`build ./...`、`vet ./...` 全部通过。
- JavaScript：7 个文件 `node --check` 全部通过。
- 最终源码对应的真实 Docker/PostgreSQL canary 与默认关闭验收通过；现役 2.8 兼容验收通过。
- 新文档及 ADR 本地链接检查通过；三份最终证据 manifest 均复核为 `pass`。

因此 P6-C“默认关闭的实现与受控验证”已完成。该结论不包含真实模型 canary、浏览器视觉验收或生产启用。

## 6. 灰度与回退状态

当前 8080 仍使用既有生产配置，未部署 canary。最终验证镜像只用于隔离测试，没有写入 `history_services.py` 的私有配置。

保留的现役镜像：

- Runtime：`sha256:77ec09256ff75548d2df0d3c7d6f3566408458ebaeb88a1da70366f4199c56bf`
- Worker：`sha256:cddd53a667885753f111f750bc407145343fab2dd52445ce6ef1fc5e79fe03c3`

若未来经单独灰度决策部署后出现兼容问题，显式回退命令为：

```powershell
python scripts/history_services.py restart --runtime-image sha256:77ec09256ff75548d2df0d3c7d6f3566408458ebaeb88a1da70366f4199c56bf --worker-image sha256:cddd53a667885753f111f750bc407145343fab2dd52445ce6ef1fc5e79fe03c3
```

这只是保留镜像与显式回退路径，不是自动 rollback，也未在本轮对 8080 执行切换/回切。新版本不兼容的旧 Runtime/Worker 会拒绝恢复，而不是强行跨版本执行。

## 7. 尚未完成

- 真实模型与真实 CN/HK/US canary 未执行；现有证据仅为 Mock/合成运行与此前独立语义评价。
- 新报告的实际浏览器视觉/交互验收未执行，当前只有后端/API 与 JS 语法验证。
- 自动最新公告发现/下载不在本轮范围。
- 生产灰度决策 P6-D 未开始；只有用户明确选择后，才讨论受控启用。
