# 调查Agent生产灰度：冻结证据Canary设计与验证

日期：2026-11-16  
状态：P6-C实现与受控验证完成；默认关闭，未部署、不自动获取公告、不替换生产链  
前置：[生产候选对照](investigation-comparison-20261115.md)、[ADR-0043](../adr/0043-human-and-market-gates-for-production-review.md)

## 1. 本轮范围

用户选择“冻结证据灰度”。本轮将已验证的CN/HK/US原文包接入一个**独立、默认关闭的生产canary workflow**，验证真实Runtime/Worker/PostgreSQL的预算、permit、checkpoint、暂停恢复、权限、回滚和旧报告兼容。

不做：自动最新公告发现/下载、任意文件上传、监测自动接入、默认生产替换。公开既有API不得接受任意原文对象或主机路径。

## 2. 版本与输入

### 新版本

- workflow：`finrun-investigation-agent.1.0`
- prompt：`investigation-nodes.1.0`
- reading：`investigation-reading.1.0`
- Worker protocol：15
- 每run最多5次模型发送、900秒累计活动预算；不超过现有生产7次上限。

### 冻结输入

新增 `investigation-canary-input.1`：

- `snapshot`：真实财务线索；若为unknown保持unknown，不伪造生产指标；
- `documents`、`manifests`：沿用已通过用户评价的原文块、parser/index、OCR覆盖与页码；
- `identity`：market/code/company/exchange/source_company_id；
- `provenance`：sample/online不可混用；
- 原文包在Runtime先以内容hash保存，run的HistoryRequest只保存 `investigation_input_ref`，不保存主机路径或秘密。

M4不能只按公司名称绑定生产输入。新合同同时校验完整身份、报告期、文档hash、parser/profile、manifest hash及来源provenance。

## 3. 新workflow与checkpoint

新增 `python/finrun_agent/investigation_v1/`：

```text
planner gate/effect（1次模型）
→ retrieval gate/effect（程序检索，记录实读集合）
→ analyst gate/effect（最多2次，允许一次补查）
→ reviewer gate/effect（最多2次，修正/复审有界）
→ publisher gate/effect（程序生成报告与Markdown）
```

- 使用LangGraph PostgreSQL同步checkpoint；thread ID=run ID。
- 每个effect前取得Go permit，绑定step/input hash/attempt/epoch。
- 检索无外部网络，结果、实读refs、工具ledger写入checkpoint；恢复时从保存的文档/读取集合重建，不扩大工具权限。
- 补查后修正预算耗尽时，相关Claim按现行安全降级reject；OCR质量说明程序拒绝。
- 模型结果未落账时unknown，不自动重发；恢复不复制未确认结果。
- 同一输入的终稿和报告均可离线重建。

## 4. Go/Runtime/权限

- `taskstore.HistoryRequest` 增加仅内部使用的 `investigation_input_ref`；现有公开提交结构不接受此字段。
- 新run仍使用 `history_research` 队列、owner、attempt、operation和正式发布事务；`BudgetFor` 对新workflow使用5/900。
- `versionsForRun` 根据run冻结请求选择新workflow/prompt/reading；已有run永远按自身pin恢复。
- `Runtime.execute` 对新workflow使用protocol15，并要求 `FINRUN_INVESTIGATION_ENABLED=1`；默认false，关闭时失败关闭且不调用模型。
- Worker protocol15固定映射到新Python模块，模型名和镜像仍由Go pin，模型不得指定入口。
- 监测自动研究仍固定旧 `finrun-history-agent.1.0`，新canary不参与监测。
- 现有Cookie、CSRF、Origin/Host、owner/deployment检查不放宽；公共写接口不能创建任意原文run。

## 5. 报告与兼容

- 新workflow生成独立 `investigation-report.1` 与Markdown，不冒充 `history-report.2.8` 或reading5。
- Go报告API按run自身workflow选择新合同；旧history-report 1.0/2.0–2.8和reading1–5不变。
- 新canary报告包含问题、accepted Claim、未解决项、证据refs、覆盖/OCR、预算、工具ledger和content hash。
- 不改写任何既有报告或历史错误警告。

## 6. 灰度、失败和回退

1. 默认配置不启用新workflow，现有研究无变化。
2. Canary只由受控验证入口创建冻结输入run，先Mock，不调用真实模型。
3. 暂停/恢复/模型unknown/失败重试/旧报告/权限全部通过后，才讨论进一步灰度。
4. 回退方式：停止新建canary，恢复保留的旧Runtime/Worker镜像；已有旧run不受影响，新canary若版本不兼容则停止恢复，不强行跨版本。
5. 没有独立自动rollback子命令时，部署记录必须列出旧镜像ID和显式restart命令，不能声称自动回滚已实现。

## 7. 现役漂移先修复

- `worker/checkpoint.go`：model_refs上限与7次生产预算不一致，Interpreter的next白名单缺失；加入对应回归，不影响旧checkpoint。
- `research_v28/prompts.py`：Planner可见limits仍写6/600；改为与生产权威一致的7/900。
- `runtimeapp/research_trace.go`：trace固定6/600改为从run/BudgetProfile投影真实上限。
- 这些修复不依赖新workflow，单独跑旧链回归。

## 8. 文件与验证矩阵

### 主要实现位置

- Python新模块、封闭schemas、prompts和mock/canary fixtures。
- `taskstore`：HistoryRequest、预算与版本pin。
- `runtimeapp`：输入冻结、版本选择、protocol、canary开关、报告读取。
- `worker`：protocol15、checkpoint白名单和镜像入口。
- 构建/部署：Agent/Runtime镜像输入与history服务配置。
- 文档与ADR、VALIDATION/STATUS。

### 必测场景

1. 默认关闭，现有公开写接口无法创建canary；模型0。
2. 正常Mock run：规划→检索→补查/不补查→审查→唯一发布，最多5次。
3. 每个节点前后暂停，恢复保持同一输入/hash/预算/工具实读集合。
4. 模型结果unknown禁止原run重发；失败重试仅新run且新预算。
5. 多进程/多epoch恢复不产生重复模型或重复报告。
6. owner/CSRF/Origin/Host与旧报告兼容；跨owner不可见。
7. OCR、来源、文档hash和期间篡改拒绝。
8. 关闭canary后现有生产链可运行，新canary不偷偷调用模型。
9. 回退到保留镜像后旧报告仍读，新canary不兼容恢复明确拒绝。
10. Go test/build/vet、Python全量、真实PG和实际Docker验证分别记录，不用host结果冒充容器证据。

## 9. 进入生产灰度的门槛

只有上述受控验证通过，才形成“可以在本机启用canary”的结果。若失败，默认继续关闭，保留当前生产链。自动公告获取仍是后续独立阶段，不在本轮。
