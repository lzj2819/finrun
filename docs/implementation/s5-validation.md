# S5 暂停、恢复、取消与故障验收

日期：2026-10-15。**阶段结果 pass。** 最终汇总为 `docs/evidence/s5-20261015.json`，缺失项和校验错误均为空。125 份受检源码与最终回归一致，最终交付验证脚本/fixture 单列 16 份源码 hash；45 份原始文件 hash 包含浏览器附件、4 份历史失败及其日志、S4 原始索引和原 DOM。S4 原始记录保持原样。

## 验收范围

S5 交付持久控制意图、安全边界暂停、确认退出后同 run/thread 恢复、取消与资源清理、只读检查点诊断，以及冻结快照/版本/预算与已保存结果跨 attempt 的约束。恢复是重新排队后创建新 attempt，不保留进程内存，也不声称分布式自动接管。

公开控制由 owner、Origin、CSRF 与任务状态共同约束。已收到 pause/cancel 不等于资源已经停止；界面需要分别展示处理中和确认后的终态。模型本地等待被取消不表示供应商撤销了请求或费用。

## 已有组件证据

| 层次 | 当前结果 | 证明边界 |
| --- | --- | --- |
| 账本与 v3→v4 迁移 | 28 个顶层测试通过，0 skip，vet 通过 | 独立 PostgreSQL 16.14，2 个纯代码、26 个实际数据库；并发控制、FIFO/唯一恢复、pin、旧 token、模型/时间预算、UNKNOWN、候选/发布竞态 |
| Worker 与只读 helper | 最终源码 13 项受控 Go 测试通过 | SDK 替身验证七字段 paused 摘要、只读 helper、身份/代际/回包白名单、未知创建/退出/清理失败拒绝；实际 Docker 退出实验另列 |
| Agent 工作流 | Linux Agent 24 项实际执行通过，0 skip | 暂停 gate 与新 attempt 重授权、保存结果重用、只读检查、故障 profile；不计入真实 DeepSeek 成功 |
| 页面控制 | 受控 DOM 19 项、实际浏览器 28 项均通过 | 分别验证控制状态/竞态与真实页面点击、刷新、恢复、取消、owner/CSRF、桌面/手机；Node 替身不计为真实浏览器 |
| 全量主机回归 | Python 147 pass/1 skip；Go 90 pass/1 skip；vet 通过 | 148 个 Python 总测试，缺 saver 的 1 项由 Linux 实跑；33 个实际 PostgreSQL 测试通过，7 个强制项全部执行；Go 的 skip 为独立 opt-in Docker 探针 |
| Docker 控制与故障窗口 | 已选定 9 个 case/106 个断言，全部通过 | live 配置 2 个 case/20 个断言（只有在线研究任务有模型发送）；受控故障 5 个 case/58 个断言；受控执行中取消 2 个 case/28 个断言 |
| 秘密边界、退出与清理 | 6 项边界检查通过；3 个服务容器确认退出后移除，2 个卷保留 | 检查点扫描 1,470,072 字节；扫描结束晚于全部选定执行和浏览器验收；持久数据未删除 |

独立账本证据为 `artifacts/validation/s5-taskstore-20261015T090832Z/manifest.json`。更早准备失败 `s5-taskstore-20261015T090521Z/manifest.json` 是验证 fixture 漏过滤 S5 ALTER，尚未运行 Go 测试；容器已清理，失败记录保留。

首次完整主机回归 `s5-regression-20261015T091955Z/manifest.json` 的 148 个 Python 测试中有 1 项因主机缺少 `langgraph-checkpoint-postgres` 而报错，Go/vet 尚未执行。该错误出现在暂停退出摘要测试的 mock 导入环节；该项改为按缺失的精确依赖跳过，其他 Agent 控制测试继续运行，Linux Agent 镜像须实际运行这一项。后续成功记录不得覆盖这份失败证据。

最终主机记录 `s5-regression-20261015T092517Z/manifest.json` 通过，包含取消先提交、已退出的 data/tool 完成回包迟到时的跨层收尾测试。全部受检源码开始/结束 hash 相同，已有 2 个真实集成任务均保留。Linux 记录 `s5-agent-workflow-20261015T092345Z/manifest.json` 的 24 项均执行通过，覆盖主机未安装 saver 的上述单项。

最终镜像的 live 配置记录为 `s5-runtime-live-20261015T092601Z/manifest.json`：在线 600519 任务安全暂停后以相同快照恢复，重复恢复保持幂等，最终只有一份正式报告；另一个 sample 活动任务在模型发送前取消成功。合计 20 个断言，其中在线研究任务有 3 次真实模型发送预留，取消任务为 0；不将两个 case 写成两次真实模型研究成功。更早 `091908Z` 的同类成功发生于取消迟到回包收尾修复之前，保留原记录，不作为最终镜像证明。

真实 Docker 故障记录为 `s5-runtime-faults-20261015T092813Z/manifest.json`，5 个 case、58 个断言全部通过，外部模型调用为 0：

| 受控窗口 | 恢复/处置结果 | 累计受控模型预留 |
| --- | --- | --- |
| model_saved | 旧 Worker 退出确认后新 attempt 复用已保存决定，只新增后续解释；一个正式报告/发布事件 | 1→2 |
| candidate_saved | 使用相同快照与候选完成，不额外模型调用；一个正式报告/发布事件 | 2→2 |
| graph_done | 已完成检查点经新 attempt 核对并发布，不额外模型调用；一个正式报告/发布事件 | 2→2 |
| cancel_queued | 排队任务直接 cancelled，epoch 仍为 0，没有创建 Worker | 0→0 |
| model_pending | 控制器中断后旧资源退出、释放名额；未知结果拒绝恢复且不退款/不重发，随后可取消 | 1→1 |

三个恢复窗口的 epoch 均为 1→2。该受控 suite 共 7 次账本预留，仅用于确定性故障实验，不计作 DeepSeek 调用或供应商费用。选定的 live 与故障记录覆盖全部 12 项必需实际覆盖。

执行中取消的补充记录 `s5-cancel-effects-20261015T093530Z/manifest.json` 有 2 个 sample/mock case、28 个断言，外部模型调用为 0。模型 pending 窗口保留预算 1，取消后 operation 为 failed/exited，旧 Worker 的实际 ID 与持久退出工件一致。固定 `financial_metrics` 工具的等待镜像先写入 stderr marker，再确认仍运行；取消后 SDK 记录该工具实际退出与清理，账本 failed/exited、预算仍为 0。两者均没有正式报告或发布事件，执行位释放，正常工具标签与正式 Agent 配置恢复。它们没有覆盖活动 source coroutine 的取消/ACK，不作该项成功声明。选定成功的受控 suite 合计 8 次预留，与真实模型预留分列。

## 实际浏览器、边界与历史记录

`s5-web-browser-20261015.json` 的 28 项实际浏览器断言通过。暂停发生在 fetch gate，尚无 snapshot/hash；刷新保留身份和 paused 任务，真实按钮恢复同一 run 至 epoch 2 后取得 complete 正式样例报告，消耗 3 次 DeepSeek 发送预留。冻结后输入不变由独立 online suite 证明，不用这次早期暂停代替。最终取消通过页面实际按钮处理 starting 任务并确认 cancelled，预算为 0。跨 owner 的列表/控制/检查点/报告隔离、错误 CSRF 403、终态 Resume 409、桌面与手机布局均通过；2 张截图和控制台原件的 SHA-256 均核对。

较早一次 Playwright 点击等待元素稳定期间，任务已完成，取消请求没有发送。原 run、正式样例报告和 4 次真实模型预留完整保留，随后对新 run 完成实际取消验收。最终取消点击使用 Playwright force 绕过布局稳定等待，执行了页面真实处理器和后端控制流程。控制台 8 条 HTTP 403/404/409 对应预期拒绝检查，未观察到 JavaScript 异常消息。

因此，选定最终证据的真实模型预留为 online suite 3 次加 browser 7 次，共 10 次；受控 suite 另有 8 次，外部调用为 0。该统计只涵盖显式选定的最终 suite 和浏览器记录，不是整个开发历史或供应商计费账单。

`s5-secret-boundary-20261015.json` 的 6 个布尔检查通过，检查点扫描 1,470,072 字节，结束时间为 09:44:04 UTC，晚于所有选定执行与浏览器验收。`s5-cleanup-20261015T094427Z.json` 证明 3 个专属服务容器逐一确认退出后移除；PostgreSQL 与工件两个命名卷保留，当前演示服务已停止。

汇总保留 4 份失败：v3 fixture 准备错误、首次受控镜像 Docker 构建失败、主机缺 saver 的单测错误，以及首轮 cancel-effects 的 `actual_model_operation_pending_and_budget_reserved` 断言失败。最后一项是采样时点不同：先取得的 DTO 预算仍为 0，随后数据库 operation 已预留；刷新 DTO 后重跑通过，没有修改生产约束。它们的稳定错误码、原 manifest 和已有原始日志均纳入 hash；浏览器错过点击的经过另保留在成功浏览器 manifest 的 incident 字段，未改写成取消成功。

最终只读交付检查 `artifacts/validation/s5-delivery-check.json` 通过：125 个生产源码 hash、16 个交付源码 hash、45 个原始文件 hash、4 份历史失败，以及 S4 原始索引/DOM/45 个原始 hash 均吻合；84 份 Python 文件 AST、19 份文档/122 个本地链接与 669 份共享文件秘密扫描通过，示例 Key 为空。交付检查不调用模型。

## 必需实际覆盖

最终 Docker manifest 已逐项给出实际 case、模式、前后任务状态、检查点与断言，覆盖以下要求：

- 安全边界暂停后新 attempt 恢复，沿用原 run/thread/快照/版本与累计预算。
- 活动任务取消、queued 取消与重复恢复的唯一状态转换。
- `MODEL_SAVED`：模型响应已由 Go 保存、图检查点尚未保存时退出，恢复复用结果，不额外发送。
- `CANDIDATE_SAVED`：已验证候选已保存、图仍未完成时退出，恢复采用相同候选，不重新模型解释或生成多份正式报告。
- `GRAPH_DONE`：图 done、正式报告发布前退出，恢复仍要核验资源与候选，正式发布保持唯一。
- Runtime/Worker 中断与重启，对旧执行实际退出做独立确认；旧 token/epoch 不得改变新 attempt。
- 模型已开始但有效响应未记录的窗口：确认本地执行结束后释放名额，持久标明 `MODEL_RESULT_UNRECORDED`，拒绝静默重发。
- 跨 owner 拒绝、执行位释放、所属 Worker/工具资源清理。

故障 profile 属于单独的受控测试镜像，必须记录 `model_mode=mock`、镜像内容 ID 和故障触发位置；不能写成真实供应商推理中断。真实模型恢复 case 单独记录，发送预留次数与供应商计费统计区分。

## 回归与汇总入口

`scripts/check_stage5.py` 从 S5 私有验证配置仅取得生成的 DSN，注入 `FINRUN_TEST_DSN/FINRUN_S3_TEST_DSN`。它剔除测试子环境继承的模型配置，不读取 `.env`，不调用模型；使用项目 Go 缓存、临时目录与 GOPROXY=off，保留脱敏原始日志、源码开始/结束 SHA-256 和既有集成任务保留证明。

除原有真实 PostgreSQL 模型收据测试外，完整回归强制以下关键数据库测试通过：当前步骤暂停收尾/取消清理、并发 Resume/FIFO/六次预算重用、未知模型结果拒恢复、候选采用与取消/发布竞争、propose 已许可后暂停的候选收尾窗口，以及取消后迟到成功回包转为已退出失败账目的跨层收尾。任一数据库测试 skip 都不能验收；独立 Docker 资源探针的显式 opt-in skip 与实际 Docker 故障记录分列。

`scripts/summarize_stage5.py` 使用 `--component ROLE=PATH`、`--experiment NAME=PATH` 显式选定各组件与故障记录。三种故障镜像与额外的 `pending_image` 都须关联相同的正式 Agent 基础镜像；实际 case 的模式与镜像逐项核对。缺失覆盖只能保持 pending；选定失败记录会 fail，不自动改选旧 pass。`--draft` 不生成阶段通过结论。汇总保留 S5 历史失败索引及其原始日志 hash、当前源码/镜像关联、最终交付验证脚本/fixture 源码、实际 case 断言和原始附件 hash。另将 S4 原始汇总与原 DOM 加入原始证据 hash，固定核对旧 index 的 SHA-256 和其登记的 DOM hash，不修改或用 S5 兼容测试覆盖 S4 记录。秘密扫描时间还必须晚于选定的实际执行与浏览器验收结束时间。

以下命令只读既有证据，不启动容器、不读取模型配置、不调用模型。它会重新核对当前源码、镜像关联、历史链和附件，并显式重建最终索引；不能用自动选择 latest 替换这些参数。

```powershell
C:/Python314/python.exe scripts/summarize_stage5.py `
  --component regression=artifacts/validation/s5-regression-20261015T092517Z/manifest.json `
  --component runtime_image=artifacts/validation/s5-runtime-image-20261015T092358Z.json `
  --component agent_image=artifacts/validation/s5-agent-image-20261015T090710Z.json `
  --component tool_image=artifacts/validation/local-image-build-20261015T075949Z.json `
  --component agent_linux=artifacts/validation/s5-agent-workflow-20261015T092345Z/manifest.json `
  --component taskstore=artifacts/validation/s5-taskstore-20261015T090832Z/manifest.json `
  --component worker=artifacts/validation/s5-worker-controlled-20261015T091707Z/manifest.json `
  --component web=artifacts/validation/s5-web-dom-20261015.json `
  --component web_compat=artifacts/validation/s5-web-compat-20261015.json `
  --component fault_images=artifacts/validation/s5-controlled-images-20261015T091449Z.json `
  --component pending_image=artifacts/validation/s5-pending-image-20261015T092207Z.json `
  --component controlled_tool_image=artifacts/validation/s5-wait-tool-image-20261015T092627Z.json `
  --component services=artifacts/validation/s5-services-20261015T091606Z.json `
  --component experiments=artifacts/validation/s5-runtime-live-20261015T092601Z/manifest.json `
  --experiment faults=artifacts/validation/s5-runtime-faults-20261015T092813Z/manifest.json `
  --experiment cancel_effects=artifacts/validation/s5-cancel-effects-20261015T093530Z/manifest.json `
  --component browser=artifacts/validation/s5-web-browser-20261015.json `
  --component secret_boundary=artifacts/validation/s5-secret-boundary-20261015.json `
  --component cleanup=artifacts/validation/s5-cleanup-20261015T094427Z.json
```

最终 Runtime 为 `sha256:1883daac0bed27018322430664e4b4923d768fbb40acd974a1ea3522aac26ea6`，正式 Agent 为 `sha256:5df4a8632bdfb50f1c7942d44ebb9f4495e0636737809e9b63052301b1ba3ece`，正常工具为 `sha256:86029ada9b5f37536374e8521bb6116a33af025239a89f2019825a5b6030e548`。故障 Agent 与等待工具作为独立镜像列入索引，不覆盖这些正式内容 ID。

若重做真实验证，需要先按 S5 服务脚本准备本机私有配置/数据库和镜像，再运行 `check_stage5.py`、受控及 live/browser 验收、秘密扫描和清理；这些操作会生成新证据，live 会消耗模型预留。当前已清理的服务不能直接运行数据库回归。`stage5_services.py` 管理独立 S5 归属，不能复用或覆盖 S4 私有配置。

## 当前明确边界

“失败后重试冻结版本”需要创建关联的新 run、继承已冻结工件并保持真实快照身份，属于独立合同；当前 Resume 只接受 paused/interrupted，不将 failed 偷换成恢复。功能实现和验收完成前不提供其成功结论。

模型结果未知时允许拒绝自动恢复；拒绝需要稳定原因和可操作的重新研究入口，不能伪称请求未发生。资源退出无法确认时保持占位/处理中，不能为了让队列继续就删除退出证据。

实际浏览器、Node DOM、数据库受控竞态、SDK 故障替身、真实 Docker 与真实模型属于不同证据层次，数量分别展示。数据库与工件命名卷默认保留；清理容器不表示持久数据已删除。
