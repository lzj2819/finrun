# 多市场历史接入交付

日期：2026-10-21，Asia/Shanghai。网页、确定性指标、Agent 报告与 B1 监测已接入；三市场真实模型验收已完成。此前阶段记录和失败实验保留，最新结论以本文件和末尾交付索引为准。

## 实际行为

- CN/HK/US 历史查看：最近 12 个实际期间、17 字段、原币、缺失原因和来源；最多 20 期计算依赖；JSON/CSV、强刷与显式旧版本。查看、版本与内部监测检查不派发模型。
- 非金融研究：逐期 M2 十项、五项 TTM 金额和各自同比；按实际财年、累计区间、币种、范围及字段定义严格核对。缺失或不可比保留 unknown，非正分母不出比率，利润变号另行记录。金融及行业未确认企业仅展示。
- 报告：固定注册工具及 LangGraph 控制流程；模型只能选择工具及引用程序证据。发布前禁网重算、验证数值/null、方向、期间与引用；mock 和 live 明确标记。暂停、检查点、恢复、取消和冻结输入的新 run 重试已接入。
- 监测：首次、启动和每日北京时间 09:00 检查；有效展示字段或实际依赖变化才研究；手动检查冷却 60 秒。B1 逐规则保存比较域及基准，整体 partial 中可独立更新可比规则；unknown/不可比/迟到不解除原基准。新版独立 10 个名额，暂停计额。
- K1：旧合同、旧入口、旧金融数据/报告/订阅/基准保留，不迁移财务内容。旧版历史监测政策也保留可读，新政策不静默接管旧基准；旧政策记录显示提示，可从新查询新建监测。

## 港股收入决定已落实

用户对较新问题选择“本轮修正映射并版本化”，作为本轮最终决定；同批较早的保留旧口径选项保留在历史记录中。

港股当前映射为 `hk-total-revenue.2`，只取直接存在、唯一匹配的“营运收入”`004001999`，不加总营业额和 Others，不回退到分项。缺失、代码不符或歧义时留空，依赖收入的分析 unknown。沪深、美股继续 `sdk-native-seventeen.1`。

真实腾讯 FY2025 新版本收入为 751766000000 CNY；旧版本仍为 743689000000 CNY。旧报告 JSON 逐字段相等，外层界面新增旧口径提示。从旧港股版本新建研究时，总收入未证实的相关计算 unknown。新旧缓存分区隔离，普通读取不会误命中旧映射，显式旧版本仍可读。

计算计划升级为 `source-fiscal-plan.2`；执行版本记录所支持的映射集合，每份冻结数据仍保存其确切金额映射版本。跨版本来源验证、重算 hash 伪装旧营业额为总额的拒绝、缓存及旧政策基准保全均有回归。

## 验证结果

| 验证 | 最终结果 | 证据（相对于 artifacts/validation） |
| --- | --- | --- |
| 主机全量 | Go build/test/vet 通过；Go 156 pass/64 skip，Python 224 项/1 skip | `i1-history-core-20261021T013035Z-cebcc6/manifest.json` |
| 真实 PostgreSQL | 三包 107 项，零 fail/skip；迁移、K1、B1、所有权、预算及旧政策保全 | `i1-history-pg-20261021T012038Z-0d13d3/manifest.json` |
| 固定 Linux 镜像禁网 | 数据侧 34 项，Agent/旧工作流/控制 49 项，全部通过 | `i1-history-container-20261021T012025Z-5ffbe9/manifest.json` |
| 新映射网页 | 三市场 12×17、导出、显式版本、owner/CSRF、桌面和移动通过 | `i2-history-web-20261021T012219093Z-eb21b8/manifest.json` |
| 三市场 mock | 真实冻结输入、12×20、报告/claims 和检查点通过 | `i4-history-mock-20261021T012247Z-88c764/manifest.json` |
| 新政策监测 | 三市场强刷、首次基准、同值不重建研究、冷却、owner、暂停计额及重启读回通过 | `i5-history-monitors-20261021T012504Z-70fb8f/manifest.json` |
| 三市场真实模型 | 全部发布成功，共 3 run/6 次发送预留 | `i4-history-live-20261021T012721Z-53f367/manifest.json` |
| 真实报告网页读回 | 三份报告、下载、检查点、B1 比较域及跳转，桌面和移动通过；读回不追加模型 | `i5-history-report-web-20261021T013034238Z-1ebe23/manifest.json` |

主机数据库 skip 不是数据库通过依据，真实 PostgreSQL 单列。Python 主机唯一 skip 缺少 `langgraph-checkpoint-postgres`，固定 Linux Agent 已执行通过。三市场在线来源和真实模型仅使用所记录的样本，不代表任意证券、行业或所有历史期均可取得；缺失按严格政策处理。

此前暂停→重启→恢复、强刷失败不回退/显式旧版本离线、取消和故障后冻结输入重试证据继续保留，见 [上一阶段实施记录](history-integration-implementation.md)。Worker 退出实验确认的大 JSON 回写阻塞已通过计算后起算的 10 秒写期限修复，真实 TCP 反例及 Docker 离线冻结重试通过。

已测试 32 请求、12MiB raw、24MiB 封套、32MiB HTTP 外层的含边界/超限情况；配额回归覆盖崩溃遗留文件计费、并发不可超售、拒写与旧对象保留。未声称完成生产规模 3GiB 满卷后的 Runtime 全链路恢复压力实验；不删除历史证据，终态诊断未持久化时不 ACK、不伪造成功。

## 真实模型与预算

用户分别明确批准沪深/美股样例及修正后的港股样例发送至 `https://api.deepseek.com/chat/completions`，配置模型 `deepseek-flash`；原自动审批拒绝记录保留，补充明确批准后执行，没有绕过。

| 市场 | live run | 发送预留 | 分析质量 | 来源质量 |
| --- | --- | --- | --- | --- |
| CN | `h_b8a3e4e7773fc0ce00d96620ccef4c8d` | 2 | complete | partial |
| HK | `h_90f73e2448e76be88ff604b5936c7db5` | 2 | partial | partial |
| US | `h_c169e221887c19c0ed8bea2fa865f873` | 2 | partial | partial |

三份报告均通过数值和引用重放验证。complete 仅表示已声明计算范围，不代表 17 字段全部可得或财务审计；HK/US 的 partial 如实保留缺失。每 run 仍为 6 次发送/10 分钟累计活动预算，验收全轮最多 3 run/18 次发送预留，失败和 unknown 计入，不退款、不补量。实际 3 run/6 次预留已持久化，未追加第 4 个 run；余下发送额度不构成追加 run 的授权。

## 当前应用

入口：`http://127.0.0.1:8080`，选择“多市场历史”。三份真实报告已保存，可从研究记录查看；当前服务恢复 **mock 演示模式**，测试订阅均暂停，活动位空闲。当前 13 次内部历史检查均零模型预算和模型操作，数据 ACK 无待送。数据库、报告工件和缓存卷均保留。

登录使用既有私有 `.cache/history-services.json` 中所属用户 token；密钥、DSN、token 不写入公开证据。暂停的测试订阅仍按既定政策计额，旧记录和基准可读。

```powershell
python scripts/history_services.py status
python scripts/history_services.py restart --model-mode mock
# 仅清理此专属部署的容器和网络；三类持久卷保留
python scripts/history_services.py cleanup
```

如果已经 cleanup，可沿用保存配置与持久卷重新启动：

```powershell
python scripts/history_services.py start --port 8080 --data-image sha256:7b9dcdbb2208fab35778df64f55de4c2aa59f69a6b381a56754794312fc62f40 --worker-image sha256:2aaa05294c87b2ae7fc4ea7ff913e1975315fc7a3bacd917ac5488bc3506050b --runtime-image sha256:68d43e3ac4baad4a9e74214fd91a67f4c5d968120d0485f633fa7156f21d8d49 --model-mode mock
```

本轮真实验收已结束；上述命令不会自动开启新的真实模型验证。后续修改需新建证据，不覆盖现有报告、原始响应、旧阶段验证或失败实验。


交付索引：`docs/evidence/history-integration-delivered-20261021T013801Z-9ea45d.json`，包含各证据文件SHA256及最终源文件/镜像对应核对。
