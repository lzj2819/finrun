# M0：Interpreter 数值与期间正确性止损施工设计

日期：2026-11-14  
状态：已实施并通过离线回归及本机部署；3.2真实模型链未重新验收  
上位方案：[真实财报研究与 Agent 工作台重构](research-product-reform-20261114.md)

## 1. 本阶段具体要做什么

只修复当前四角色研究链中 Interpreter 自由文本可以引入错误派生数值、错误方向和 TTM/YTD 混用的问题。

本阶段不做：报告整体重排、新图表、页面改版、公告原文读取、新调查型 Agent、真实模型调用或新研究提交。

## 2. 已复现的问题

使用既有 HK 冻结回归夹具和当前 `compile_interpretations`，将实际 Tencent 报告第71行作为模型 observation 输入，旧合同返回：

- `current_contract_accepted = True`
- `schema = research-interpret.1`

该句把 TTM 经营现金流 3058.48 亿元、TTM 合并净利润 2414.01 亿元与差额 366.92 亿元放在一起；正确 TTM 差额是 644.47 亿元。366.92 亿元和 1.313 倍属于半年累计口径。

根因不是缺少引用，而是模型 observation 为自由文本，现有校验只检查 statement ID、重复组合和因果措辞，不拥有数值关系。

## 3. 目标合同

### 3.1 新模型选择 `research-interpret-selection.2`

模型每项只提交：

- `relation_id`：程序提供的合法关系 ID；
- `hypothesis`：可选的待核实假设，不允许数字或 URL，不构成研究结论。

模型不再提交 `statement_ids` 或 `observation`；额外字段由封闭 Pydantic 模型拒绝。

### 3.2 程序关系目录 `research-interpret-contract.2`

程序根据已获准 findings 生成：

- `relation_order`；
- `relations[]`，每项包含 `relation_id`、`kind`、`statement_ids` 和程序生成的 `observation`；
- 原有 statement 文本视图与 findings hash；
- 选择任务和 catalog hash。

第一版只允许两类程序关系：

1. `question_profile`：组合同一研究问题下的两条及以上已获准 statement，逐字保留各 statement 的期间、口径、数值和 unknown，不生成新的算术关系。
2. `growth_order`：对同一问题、同一实际期间、同为 TTM 同比且单位一致的两个可用事实，用 Decimal 比较原值；程序生成两项同比及“高于/低于/等于”方向。模型不能自行选择方向。

程序对过长、重复、缺少至少两条 statement 或包含不可用比较事实的候选不生成合法关系。

### 3.3 新编译文档 `research-interpret.2`

每项由程序生成：

- `relation_id`；
- 从目录复制的 `statement_ids`；
- 从目录复制的 `observation`；
- 经检查的可选 `hypothesis`；
- 程序分配的 `item_id`。

无模型复核必须重新构建目录，并逐项拒绝未知 relation、重复 relation、篡改 statement IDs、篡改 observation、篡改 hypothesis 或 findings/binding 漂移。

## 4. 兼容与版本

- 新任务使用 `research-nodes.3.2`；workflow 仍为 `finrun-research-agent.2.8`，角色和7次发送上限不变。
- 旧 `research-interpret-selection.1` / `research-interpret.1` 保留独立历史校验分支，用于旧工件回放；不能作为新模型输出编译。
- 不修改旧 JSON/Markdown 工件，不把旧报告冒称已经通过新版关系校验。
- 新 prompt era 的 checkpoint 白名单加入3.2并保留2.8/2.9/3.0/3.1；旧纪元字节钉住测试继续按既有降级语义执行。
- 阅读投影、Markdown/ZIP 结构不变：新版编译项仍含程序生成的 observation，因此无需在本阶段修改报告 Schema。

## 5. 修改文件清单

生产代码：

- `python/finrun_agent/research_v28/contracts.py`
- `python/finrun_agent/research_v28/interpreter.py`
- `python/finrun_agent/research_v28/prompts.py`
- `python/finrun_agent/prompts/research-v2.8/interpreter.md`
- `python/finrun_agent/research_v28/__main__.py`
- `python/finrun_agent/research_v28/__init__.py`
- `internal/runtimeapp/research28.go`
- `internal/worker/checkpoint.go`

测试：

- `tests/python/test_research28_interpretation.py`
- 视实际失败补充 prompt/workflow/reader 测试；不预先修改不相关测试。

文档：

- 本施工设计；
- `docs/STATUS.md`、`docs/VALIDATION.md` 仅记录实际完成与验证结果。

## 6. 必须先通过的测试向量

1. **Tencent 实际恶意文本不可表达**：包含自由 observation 和 statement IDs 的输入被 `.2` 选择模型拒绝。
2. 合法 relation ID 可编译并无模型重放。
3. 未知 relation ID 拒绝。
4. 重复 relation ID 拒绝。
5. 模型额外提交 observation 或 statement IDs 拒绝。
6. 编译后篡改 observation、statement IDs、hypothesis、findings hash 或 binding 拒绝。
7. `growth_order` 的高于/低于/等于由 Decimal 原值决定；显示舍入不能改变方向。
8. `question_profile` 只拼接程序 statement，不生成跨 TTM/YTD 的差额或覆盖率。
9. hypothesis 中数字/URL 拒绝；待核实因果假设仍按既有标识渲染。
10. 旧 `.1` 合法文档仍可历史校验；新编译结果只能是 `.2`。
11. Mock 工作流选择首个合法 relation，报告阅读与 Markdown 导出保持有效。
12. prompt Schema 的 relation_id enum 与当前目录完全一致。

## 7. 验收命令与边界

先运行 Interpreter 定向测试，再运行 research prompt/workflow/reader/导出相关 Python 测试，随后运行 Go 相关测试和必要的全量回归。

不调用真实模型，不提交新研究，不修改既有报告数据库或历史工件。若没有实际重建并启动新镜像，不得声称生产服务已使用3.2；只报告源码与离线验证结果。

## 8. 实际实施与验证结果

- 已按第3节实现 `.2` 关系目录、封闭选择、程序渲染、无模型重放和旧 `.1` 分流校验。Mock 使用合法 relation，prompt era 为3.2。
- 新增12项 Interpreter 测试。实现前为3失败/9错误；实现后定向12/12通过。相关 prompt、graph、live replay、reader3、reading workflow 合计50/50通过。
- Python全量：789项，1个既有依赖跳过，其余通过。Go最终全量测试、build、vet通过。
- 首次部署发现旧报告详情400：根因是 `boundResearchReport` 使用当前3.2而非run的冻结prompt pin。新增3.1/3.2兼容回归，先失败后修复；新Runtime下旧3.1列表/详情均恢复200。
- 旧 `.1` 报告不改写；网页实际显示“未经过3.2程序数值关系校验”的历史警告。页面无登录控件。
- Runtime标准镜像构建通过。Agent标准构建因清理后wheel缓存为空失败，失败证据保留为 `history-agent-image-20261114T130318Z.json`；随后以当前已验证Agent镜像为依赖基座制作源码overlay，并在禁网容器内确认 `research-nodes.3.2` / `research-interpret-selection.2`。
- 当前本机8080已绑定 Runtime `sha256:70888133fe61656ae248e28e5ed008cbb5216dee9c2a1b3023908289ce19d343` 和 Agent `sha256:fa792133d5998da20e58a4c036428aab1977a9c35a98bd42ee7549d150ac33b4`。
- 最终镜像证据：`history-runtime-image-20261114T131205Z.json`、`history-agent-m0-overlay-20261114T130457Z.json`。构建临时容器均已清理，数据库和命名卷保留。
- 修改前源码备份位于项目外 `E:\pythonproject\finrun-cleanup-archive-20261114\m0-source-backup-20261114`。
- 未提交新研究、未调用真实模型；不得据此声称3.2真实供应商输出质量已验收。旧进行中任务也不因checkpoint白名单扩大而自动获得跨prompt恢复承诺。
- 设计决策见[ADR-0034](../adr/0034-program-owned-interpretation-relations.md)。
