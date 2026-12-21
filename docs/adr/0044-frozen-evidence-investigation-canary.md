# 0044：调查 Agent 以独立、默认关闭的冻结证据 Canary 接入控制面

日期：2026-11-16。状态：实现与隔离验证完成；默认关闭，未部署生产灰度。结果见[实施与验证](../implementation/investigation-canary-results-20261116.md)。

## 背景

M4/M5 已证明调查 Agent 在受控样本上具有候选价值，但独立原型不能直接替换生产链。生产接入需要同时解决新 prompt/workflow era、PostgreSQL checkpoint、permit/预算、owner/CSRF、失败恢复、旧报告兼容与显式回退。CN/HK 自动公告获取尚不完整，因此不能把它伪装成一键全市场生产功能。

## 决定

1. 使用独立 `finrun-investigation-agent.1.0` / `investigation-nodes.1.0` / `investigation-reading.1.0` / protocol 15，默认 `FINRUN_INVESTIGATION_ENABLED=0`。
2. 本轮只接受 operator 显式提供完整身份的冻结证据，不开放公共上传、主机路径或自动公告发现。监测继续固定旧 workflow。
3. 每 run 固定 5 次发送、900 秒活动预算；复用现有 Go permit、operation、checkpoint、owner/deployment 和正式发布事务，不另建平行控制面。
4. snapshot 与 manifest 同时绑定 market/code/company/source_company_id；文档 hash、期间、parser/profile 和 sample/online 不可混用。
5. 检索与 Claim 准入由固定程序执行；一次补查或一次修正共享总预算。纯 unresolved 不调用 Reviewer，预算耗尽只安全降级，不追加发送。
6. 新报告不冒充 `history-report.2.8` 或 reading5，不使用旧四条财务规则投影；旧 run 永远按自身 pin 恢复。
7. 模型 unknown 禁止原 run 重发；失败重试只创建新 run/新预算。回退保留旧镜像和显式 restart，不声称自动 rollback。

## 备选方案

- **直接替换现有 2.8**：拒绝。会混淆报告合同、checkpoint 和回滚边界。
- **先做自动公告全接入**：拒绝。当前 CN/HK/US 获取能力不一致，扩大本轮风险。
- **公共上传原文**：拒绝。会扩大任意内容、主机路径与权限攻击面。
- **绕过 Go operation 直接由 Python 发布**：拒绝。无法证明预算、父节点、模型回复和唯一发布。

## 验证与后果

- 离线完成正常、补查/修正、逐节点暂停恢复、unknown、篡改和 Schema 测试。
- 真实 Docker/PostgreSQL Mock 完成正常发布、暂停恢复、unknown 新 run 重试和默认关闭 0 operation；外部模型/来源调用均为 0。
- 现役 2.8 在隔离验证 Worker 镜像上完成 4 发送/reading5 的真实兼容回归。
- 默认配置与现有生产没有变化。真实模型、真实市场 canary、新报告浏览器视觉验收和 P6-D 灰度决策仍需另行批准与记录。

## 2026-12-02 报告内现金流核查

新增 owner 范围内的 `GET/POST /v1/runs/{id}/investigations`。用户选择既有正式报告中的 R-03 问题，服务端从已发布报告取得财务事实，并按市场、证券、实际财期和主报告快照哈希查找已登记公告。派生任务继续使用 protocol 15、独立预算、既有运行与发布事务。公开请求只接受问题标识与幂等键。

冻结输入以 `report_anchor` 记录主报告与快照。新增 `investigation-report.2` 和 `investigation-reading.2.0` 表达问题覆盖、原文证据与核查范围，保留旧独立调查工件的读取和发布兼容。默认关闭，独立的证据目录以只读方式挂载。准备与启动流程见[报告内原文核查指南](../implementation/cashflow-investigation-guide.md)。
