# ADR-0009 冻结版本重试创建关联新任务

日期：2026-10-16。状态：已采纳。

## 决策

依照PRD，failed且已有冻结快照时允许显式重试，创建新run与新图线程，公开retry_of。模型和执行预算从零开始，原预算/操作/检查点不重置。Resume仍只接受paused/interrupted并沿用累计预算。

API只接收request_key，owner由会话派生；同key重放返回同一child，不同parent或普通提交复用key拒绝。admission→parent锁顺序串行化，同parent尚有queued/starting/running/paused/interrupted子任务时，不同key请求返回冲突。满队列拒绝；幂等重放先于容量检查。

可信Runtime先确认旧Docker资源已退出、读取并验证owner原冻结对象；数据库事务再次检查failed、账本无未退出/unknown执行、快照归属和容量。新run保存原快照ref/size及原任务关系，继承快照和来源证据的artifact归属；artifact上的原attempt身份作为来源审计保留，不复制旧模型回复/候选。

新run首次fetch读取原对象、校验公司/来源/父任务身份，仅重绑定snapshot_id。新snapshot hash因此不同，有效金融数值/口径保持相同，不发来源operation。新分析使用当前可信镜像/版本，不承诺复制框架内部checkpoint，也不复用指标结果；原输入在界面和事件中明确说明。监测任务的用户主动重试是manual独立研究，不推进监测基准。

## 影响

新任务可能重新发送模型请求并产生独立费用，网页明确新预算。未知旧模型结果不能通过Resume盲发；用户显式新run重试仍须确认原本地操作退出，旧请求是否已由供应商计费不能撤销。冻结前失败无版本可重试，仅重新查询最新。当前入口仅failed，partial成功的主动再研究仍可重新查询，不将其伪装成同版本重试。

## 验证

真实PostgreSQL覆盖owner、并发同key唯一、不同key活动child冲突、普通提交key冲突、满队列与重放、独立预算及来源归属。真实Go→Docker→Agent重试在改变可信样例来源配置后使用原数值，新身份/线程完成且没有新增来源operation。实际浏览器与最终结果见[S7验收](../implementation/s7-validation.md)。
