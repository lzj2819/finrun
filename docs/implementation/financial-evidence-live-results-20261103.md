# 2026-11-03 r8获批后的真实API验收记录

用户明确回复“批准”，授权冻结r8四个run、最多24发送、本地USD0.30。执行前重新核对pack及全部固定输入/依赖；live scope尚不存在。CIM进程查询受主机权限限制，不能据此断言没有进程；live目录不存在且冻结监督入口具有排他锁，执行未发现并发竞争。另建独立live批准回执，原pack和approved=false模板不改。

## 实际结果

完整分母4run，reviewed为0。Apple B Planner发送1次，供应商返回service_unavailable_error，原文“Service is too busy.”，无模型标识、用量或分析结果。其余Apple C、Microsoft B/C均在共享scope准入处停止，发送0次。四个worker全部由监督进程回收，无自动重试、补发或模型切换。没有生成真实研究报告。

首个请求实际wire为12,406字节，官方离线模板输入3,594tokens，低于批准门限；精确wire与transport语义请求一致。此结果仅证明一次较小Planner请求的本地容量准入，不能证明B Analyst/Reviewer真实容量或模型能够理解紧凑正文。

原始错误body已留存。冻结transport没有另外持久化HTTP状态码，因此本记录不猜具体状态码。request_id为5a8cc48c-d732-4e37-bde1-0315e5d40c6a。供应商未给usage，实际账单未知；本地confirmed_usage_estimate=0仅表示未确认用量，不能解释为实际费用为零。保守预留USD0.0121152保持pending，不退回、不清账，也不沿用旧余额继续发送。

## 结论与后续

这次受供应商可用性阻断，不能据此比较B/C的金融分析质量、证据召回、中文可读性、实际tokens或成本优势。28项离线测试及历史mock结果仍只是原验证层级，本轮不新增成功数量。

冻结代码、合同、原始日志、请求、响应、审批及旧证据均保留。没有Go/数据库/Docker/正式阅读页接入、生产任务或服务切换；生产即时健康未检查。阶段5真实研究质量/成本比较仍未完成，阶段6不因此启动。

若再次付费尝试，需要先准备保留本次未知预留的新独立scope与明确额度对象，确认供应商恢复后再批准执行；不修改终态run重新发送，不清除pending绕过门禁，也不更换模型或扩大来源。可在不付费的范围继续审查/准备，但不能把新scope当作本次自动重试。

证据：artifacts/validation/financial-evidence-live-20261103-r1/independent-result-audit.json；真实scope位于artifacts/acceptance/evidence-current-mda-bc-20261102-financial-evidence-executable-approval-20261102-r8。批准回执包含在独立审计中；私密凭据未复制。
