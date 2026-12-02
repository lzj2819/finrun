# 多市场历史接入实施记录

更新：2026-10-21（本阶段证据采用 UTC 2026-10-20 时间戳）。状态：主要链路已实施并完成 mock 验证；港股收入新口径和真实模型外发待用户决定，整轮尚未最终验收。

原始批准及设计以 [实施合同](history-integration-contract.md) 和 [批准记录](../evidence/history-integration-approved-20261020T125331Z-b8317a.json) 为准。此前 D1、S2～S7 记录保留，本文件不追认旧证据为当前源码的验收。

## 已实施内容

| 链路 | 实际行为 |
| --- | --- |
| 网页历史查看 | CN/HK/US 独立入口；原币 12 个实际期间、17 字段、缺失原因、来源、强刷、显式旧版本、JSON/CSV；不派发模型 |
| 确定性指标 | Go 从冻结原始来源验证身份、行业和逐字段财年计划；Python Decimal 逐期计算 M2 十项、五 TTM 金额及各自同比；缺失或不可比保持 unknown |
| 新版研究 | 独立固定 LangGraph 工作流、注册工具和 claims 合同；模型只能选择工具及引用确定性证据；发布前禁网工具重算并验证；mock/live 明确标记 |
| 控制与恢复 | 暂停、只读检查点、恢复、取消；失败研究可从原冻结输入创建新 run，预算和检查点不复制；显式版本不依赖 Python 缓存 |
| B1 监测 | 首次、启动及每日北京时间 09:00 检查；实际有效变化才研究；逐规则独立基准，unknown/不可比不解除，partial 中可独立更新证据完整的规则 |
| K1 兼容 | v7/v8 增量迁移和独立合同；旧入口、旧行、旧冻结内容与旧基准不迁移；所有新查询按 owner 隔离 |
| 预算与存储 | 来源共享 32 请求/120 秒/12MiB，封套 24MiB、Go 外层 32MiB；Python 缓存 2GiB，Go history 工件 3GiB；拒写保留旧对象；验收预算 3 run/18 发送预留持久化 |

源码入口包括 `internal/history`、`internal/artifacts/history.go`、`internal/taskstore/history*.go`、`internal/runtimeapp/history*.go`、`python/finrun_data/history*.py`、`python/finrun_tools/history*.py` 和 `python/finrun_agent/history*.py`。计算输入和工具请求共享 schema/受控 fixture 已加入 `contracts`，实际来源和计算语义仍需 Go 重放及禁网重算校验。

## 验证依据

| 证据 | 结果及范围 |
| --- | --- |
| `i1-history-core-20261020T160939Z-b2804b/manifest.json` | 最终源码 Go build/test/vet 全通过；主机 Go 155 pass、63 skip（包含未配置真实 DB 的集成项）；Python 221 项，1 skip |
| `i1-history-pg-20261020T160935Z-66a0fb/manifest.json` | 本机真实 PostgreSQL 三包 106 项，零 fail/skip；v6→v8、旧行保全、所有权、B1 事务及 3/18 持久预算 |
| `i1-history-container-20261020T155535Z-7e8514/manifest.json` | 固定 Linux 镜像、禁网；数据侧 31 项、Agent/旧图/控制/监测上下文 49 项，全部通过；包含主机缺少的 PostgreSQL 检查点包依赖 |
| `i2-history-web-20261020T161154637Z-c06fce/manifest.json` | 最终部署真实 Chromium 三市场查询、12×17、导出、旧版本、owner/CSRF/旧入口隔离及移动页面，零模型 |
| `i5-history-report-web-20261020T161211925Z-44b743/manifest.json` | 已有报告 12×20、四规则、下载、检查点、B1 比较域/基准报告跳转和移动截图；HK 仅证明界面，不证明总收入口径正确 |
| `i2-history-faults-20261020T161310Z-99d6a9/manifest.json` | 最终部署强刷失败不回退、显式旧版本离线读取、取消退出及重启读回 |
| `i4-history-controls-20261020T161117Z-23a9c6/manifest.json` | CN 真实 Docker 暂停→Runtime 重启→恢复→mock 发布，冻结输入及累计预算保留 |
| `i4-history-retry-20261020T160359Z-da2606/manifest.json` | 仅杀死本次新建 Worker 后正确失败；数据服务停止时，新 run 仍从原冻结输入发布 mock 报告；重复重试返回同一子 run |
| `i5-history-monitors-20261020T150534Z-801cb7/manifest.json` | 三市场真实强刷→mock 自动研究、同值不重建研究、冷却、owner、暂停计额与 B1 重启读回；HK 保留旧映射限制 |
| `history-final-state-20261020T161335Z-54230b.json` | 最终专属部署 mock、空闲、订阅全暂停；8 次内部检查均零模型预算/操作；live run 与发送预留均 0 |

以上相对证据路径均位于 `artifacts/validation`。Python 主机唯一 skip 为 `test_pause_main_closes_model_and_returns_only_seven_safe_summary_keys` 缺少 `langgraph-checkpoint-postgres`，已在上述固定 Linux Agent 镜像执行通过。主机未配置数据库的 skip 不作为数据库通过依据。

边界回归真实解析了 12MiB raw、24MiB 封套及 32MiB HTTP 外层的含边界输入，分别拒绝再多一字节；请求数 32 接受、33 拒绝。配额测试覆盖崩溃遗留文件计费、并发不可超售、整批冻结拒写和既存对象可读。未声称已做 3GiB 满卷后 Runtime 全链路恢复实验；尚未持久化终态诊断时禁止 ACK，不能因容量问题伪造成功或删除旧证据。

## 实验发现与修复

强制退出 Worker 实验最初出现 Docker 已退出、运行状态仍为 running。前两轮假设退出通知/attach 问题，受控实验未通过；失败记录保留。采集专属 Runtime 的 Go 栈后，确认真正阻塞在持有执行锁的 HTTP 大 JSON 响应回写。最终仅加入计算完成后起算的 10 秒写期限；不缩短来源/工具执行预算。真实 TCP 停止读取反例及上述离线冻结重试通过；未被证实的 Wait/Inspect 改动和对应测试已撤回。原始栈只留私有缓存，证据记录 SHA256，不输出凭据。

`i4-history-controls-20261020T160937Z-c01826` 曾出现未定位具体路径的 503，未计为通过；增强脚本诊断后，`161117Z-23a9c6` 复验通过。其他失败证据也保留，不覆写。

## 两项待决定内容

1. 港股收入：腾讯 FY2025 原映射“营业额”743689 百万元，官方总收入751766百万元；原 raw 的“营运收入”004001999直接匹配总收入。是否本轮版本化修正、保留旧映射但收入分析 unknown，或港股先只展示，等待用户选择。[正式抽查](../evidence/history-formal-spot-check-20261020T151816Z-e002dc.json)。在决定前未改变金额映射，旧 HK mock 报告不作为总收入口径正确证据。
2. 真实模型：自动审批审查拒绝切换 live 并向外部目的地发送当前数据，要求明确授权具体 payload/目的地。未绕过、未发送；[本机准备的字段清单与具体 JSON](../evidence/history-live-payload-review-20261020T160714Z-b474a3.json) 指向 DeepSeek `/chat/completions`、配置模型 `deepseek-flash`。原 3 run/18 次预留上限不变，失败或 unknown 不退还预算。HK 样例待口径确定后补充。

收到决定后仍需完成相应映射/独立版本/报告及 B1 复验，以及获批的真实模型验收或用户明确选择仅 mock 的范围记录。本阶段不能宣布全轮完成。

## 当前使用与维护

本机应用：`http://127.0.0.1:8080`，选择“多市场历史”。登录使用既有私有 `.cache/history-services.json` 中所属用户 token，勿复制到报告或版本库。当前 mock 报告明确标记“仅用于验证”；测试订阅暂停，暂停仍占名额。

```powershell
python scripts/history_services.py status
python scripts/history_services.py restart --model-mode mock
# 仅清理该独立部署的容器和网络；数据库、工件、缓存卷保留
python scripts/history_services.py cleanup
```

如已 cleanup，用下列固定镜像重新启动，沿用保存的配置和持久卷：

```powershell
python scripts/history_services.py start --port 8080 --data-image sha256:0b68ef44204fa26e2162057e422f11b58a2a97922a4200e59a0cb7718dcef945 --worker-image sha256:f654b0314dab99a5161fcfa2f4bf4eaf876f3c0e3a1d84c8fea788db055202bb --runtime-image sha256:6a8b9664043abb15fc21cc211e7c7eff39195fd06c91875a570421b815af6565 --model-mode mock
```

镜像构建脚本使用独立 HISTORY 标签及固定本地基础镜像，不覆盖 S7 镜像。后续源码变更需要重新构建并记录新镜像；本文件固定 ID 仅对应上述已验证实现。`check_history_live.py` 未获指定外发授权前不得运行。清理脚本不删除上述三个持久卷；任何历史证据容量整理需另行明确授权。


### 最终证据索引（追加）

最终共享 schema 校正后的主机验证为 artifacts/validation/i1-history-core-20261020T161558Z-0d27e9/manifest.json；全量检查通过，源码 hash 与当前文件逐项一致。统一索引 docs/evidence/history-integration-progress-20261020T161828Z-a9336a.json，包含证据文件 SHA256、最终镜像/部署状态及两项待决定内容；状态仍为 pending_user_decisions_not_final_acceptance。自动审批拒绝记录 docs/evidence/history-live-approval-rejection-20261020T161828Z-a9336a.json，live 命令未执行，未外发模型数据。


## 2026-10-21 I1～I5 最终交付与有界验收完成

- 本轮网页、M2/逐期五TTM及同比、三市场非金融Agent报告、B1监测及K1已实施；金融/行业未确认只展示。最新说明 docs/implementation/history-integration-delivery.md。
- 港股依用户较新决定采用 hk-total-revenue.2，仅直接“营运收入”004001999；旧版本金额不改、旧报告JSON逐字段相等；原sdk-native-seventeen.1港股数据显式保留，新研究相关总收入分析unknown。CN/US映射不变；财年计划source-fiscal-plan.2。
- 用户分别批准CN/US和修正HK具体样例发送到api.deepseek.com/chat/completions，仍共用原3run/18次发送预留；批准 docs/evidence/history-live-approved-20261021T012604Z-7f684c.json。此前自动审批拒绝保留，补充明确授权后执行，未绕过。
- 真实模型三市场全部成功：CN h_b8a3e4e7773fc0ce00d96620ccef4c8d、HK h_90f73e2448e76be88ff604b5936c7db5、US h_c169e221887c19c0ed8bea2fa865f873，各2次预留，合计3run/6发送；分析质量CN complete、HK/US partial，来源均partial。完整claims/数值引用校验通过。证据 i4-history-live-20261021T012721Z-53f367。未追加第4run，未补预算。
- 最终Go build/test/vet通过，主机156 pass/64 skip；Python224项、1依赖skip，Linux数据侧34项及Agent/旧图/控制49项全通过。真实PG107项零fail/skip，包含旧监测政策/基准保全；主机skip不冒充真实DB通过。主机 i1-history-core-20261021T013035Z-cebcc6，PG i1-history-pg-20261021T012038Z-0d13d3，Linux i1-history-container-20261021T012025Z-5ffbe9。
- 新映射真实浏览器查询 i2-history-web-20261021T012219093Z-eb21b8；三市场mock i4-history-mock-20261021T012247Z-88c764；新政策强刷/B1/冷却/同值/重启 i5-history-monitors-20261021T012504Z-70fb8f；真实报告和B1桌面/移动读回 i5-history-report-web-20261021T013034238Z-1ebe23。港股真实跨版本保全 docs/evidence/history-hk-upgrade-20261021T012941Z-b7b642.json。
- 本机127.0.0.1:8080已恢复mock演示；三份live报告保留，测试订阅全暂停，活动位空闲，ACK无待送。13次内部检查的模型预算和操作均0。最终状态 history-delivery-state-20261021T013150Z-ed46de.json；数据/Agent/Runtime镜像前缀7b9dcdbb2208、2aaa05294c87、68d43e3ac4ba，三类持久卷保留，旧S7镜像不覆盖。
- 验证边界如实保留：每市场仅一个非金融live样本，不保证任意证券均可得；缺失/不可比不填数；未宣称做生产规模3GiB满卷后Runtime全链路压力恢复。容量拒写/保留/并发及12/24/32MiB边界已有有界回归。所有旧阶段/失败实验/原始响应不重写。

统一交付索引 docs/evidence/history-integration-delivered-20261021T013801Z-9ea45d.json：20份证据SHA256、最终源码hash核对、固定镜像、预算和限制。当前无待决业务项；前文待答/未完成状态均为对应时间的历史记录。
