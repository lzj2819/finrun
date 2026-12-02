# ADR-0005：先持久任务检查点，再接模型报告

日期：2026-10-15；状态：已实施，S3。

## 背景

本项目需要展示Agent Runtime生命周期与副作用管理。模型解释和正式报告仍在S4，不能为了跑通S3将固定指标候选称为正式Agent成果。已有S2数据服务的取消/ACK协议还需要与持久账本集成。

## 决策

1. PostgreSQL保存run、attempt、operation、事件、工件归属及唯一执行位。Go处理用户API和调度；Python Worker按attempt动态启动，只能调用当前epoch/token授权的固定内部步骤。
2. S3终态使用checkpoint_ready，要求快照/候选已登记以及Worker和副作用退出证明；候选明确formal_report:false。S4再加入模型图状态、claim校验和唯一正式报告发布。
3. queued容量20不包含active；FIFO使用queued_at/id。控制进程持有数据库部署锁，资源退出未知时保留执行位。重启确认退出后记interrupted，S5再提供显式恢复。
4. 两组本地口令映射稳定用户；会话/CSRF只保存摘要。权限按owner+run+digest检查，不允许请求正文声明owner。
5. 原响应和终态持久化后再ACK，另存回执outbox。重发回执不重发来源请求；同实例输入边界拒绝可证明首次请求未派发，404或实例丢失不能证明执行退出。
6. schema版本已完成时跳过重复DDL，迁移由共享事务锁串行；不在每次启动对正在使用的任务表重复申请ALTER锁。

## 结果

S3可以独立验证持久化、幂等、队列、归属和容器生命周期，且保留S4/S5扩展位置。代价是此阶段尚无网页、模型研究报告和完整暂停恢复；简历与演示应明确这个范围。实现与真实证据见[S3验收](../implementation/s3-validation.md)。
