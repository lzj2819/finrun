# S4 Agent与正式报告设计

日期：2026-10-15；状态：已实施并通过本机真实验收，见[S4验收](s4-validation.md)。需求基线为PRD§6、实施方案S4；已有S3任务不被追认为正式报告。

## 增量流程

冻结财报 → 六基础指标 → DeepSeek有界工具决策 → 固定补充计算 → 结构化解释 → 证据校验 → 隔离工具再次确定性复核 → 候选落盘 → Worker退出清理 → Go事务唯一正式发布。网页只读取Go登记的正式报告。

图使用run_id作为thread_id，串行且durability=sync。每个副作用节点前均有固定interrupt gate，driver自动向Go申请当前step许可再继续；凭据与许可在执行context，不写图state或checkpoint。即使图next已越过gate，进入副作用前仍按当前attempt重新取得许可。图检查点由单独langgraph schema角色写入，Worker没有app业务表写权限。

模型使用官方DeepSeek Chat Completions非思考模式，显式max_retries=0。先在Go台账预留一次发送、再调用，结果经Go保存后才写checkpoint；传输失败也消耗本次预算。不把SDK调用成功当结构/证据正确；至多两轮决策、两个不同补充工具、总计六次发送。解释失败不降为partial或替换模拟结果。

## 权限与协议

S3协议保留；S4内部v2端点为`POST /internal/v2/attempts/{id}/actions/{action}`，校验Bearer、epoch和当前step token。动作包含permit/fetch/metrics/tool/model_begin/model_finish/model_error/propose。公开用户不能自选owner、任意工具、镜像、URL、快照或模型配置。

模型可选择cashflow_analysis/debt_analysis，参数只包含有限reason_code与已知evidence_ids；实际snapshot/hash由Go固定。来源文字仅作为数据。基础指标、数值表与关注规则由确定程序生成，解释限定为可核对observations与白名单条件假设，不接受无来源经营原因作为事实。

Go将Worker候选与已保存explain响应、模型/工具工件身份比对，再调用不向模型开放的validate_report固定工具重新生成JSON/Markdown。候选不对外充当正式报告；确认Worker及相关operation退出与清理后，同事务UNIQUE(run_id)插入报告、置succeeded、写发布事件并释放执行位。重复同结果幂等，旧attempt或不同结果拒绝。

## 金融与页面范围

现金流工具只使用已冻结现金流/利润/同比及绝对变化。负债工具只能使用现有总资产/总负债与同期数据；短借、长借、货币资金未获取时明确未覆盖，不能编造结构。选择该工具且关键结构缺失时报告partial；模型失败永远是failed。

本地轻量网页提供登录、代码/显式样例、任务列表/步骤事件、正式报告、JSON与Markdown下载；页面刷新从服务端恢复。暂停/恢复/取消仍在S5，监测在S6，不显示尚未实现的可操作按钮。所有文本通过安全DOM文本节点展示，来源链接有限协议且不在同源执行HTML。

## 验证门槛

先完成真实PostgreSQL固定gate/同步checkpoint/step许可与依赖锁定探针，才接入图副作用。随后验证预算、结果复用、两种真实模型工具轨迹、三公司在线模型报告、无Key/失效Key与错工具/参数/数值/方向/引用/原因负例、正式发布幂等/归属、实际网页与容器退出清理。受控测试和真实模型证据分别记录；不确定项不得标pass。

官方当前模型/SDK/图API在实现时重新核查，具体固定版本和原始证据见S4模块与验收记录；密钥仅本机配置，不进入共享工件、日志或示例文件。
