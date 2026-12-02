# S3 持久任务验收与复现

日期：2026-10-15。阶段证据汇总见 [s3-20261015.json](../evidence/s3-20261015.json)，实现约束见 [S3设计](s3-design.md)。最终检查数量、镜像及原始证据路径以汇总文件为准。

## 本阶段做到哪里

已提供可运行的本机任务服务：登录、提交代码、排队、动态执行、查询状态/事件、下载有归属的不可变工件。Go将任务、attempt、operation和执行位保存在PostgreSQL，可信Python Worker通过内部接口串行完成取数、隔离指标计算和候选提交。

完成状态为 `checkpoint_ready`。它表示快照和指标候选已持久化、相关执行已退出并清理，候选中明确 `formal_report:false`。DeepSeek、LangGraph检查点、证据解释、正式研究报告和网页属于S4；公开暂停/恢复/取消属于S5。本阶段没有使用用户模型Key。

## 验证层次

| 层次 | 实际覆盖 | 证据边界 |
| --- | --- | --- |
| 完整主机回归 | Python工具/数据/Worker、全部Go包、go vet；数据库测试连接实际PostgreSQL16.14 | 外部源行为多数使用受控HTTP；Docker专用旧入口明确skip，另做实际集成 |
| 任务账本 | 并发幂等/准入、FIFO/唯一执行位、连接池重建、owner/部署隔离、不可变引用、预算水位、旧epoch、创建意图、重复迁移 | 11个顶层测试：1个纯代码＋10个真实数据库，无skip |
| 会话与HTTP | 两身份、Origin/CSRF/Host、输入边界、幂等与队列响应、详情/事件/下载隔离、会话重连/撤销/过期 | 10个HTTP合同测试＋1个真实数据库测试；实际进程重启另验 |
| Runtime副作用回归 | 回调凭据只在内存使用、错误token/epoch无工件副作用、快照重放不重复；ACK响应丢失仅重发回执；服务实例更换只过期终态回执；明确准入拒绝与未知执行分开收尾 | 实际数据库＋受控HTTP，无真实模型或Docker |
| 动态Worker/工具 | SDK创建/启动/等待/清理协议、未知创建/删除失败/所有权、按部署与attempt对账；Python固定driver | Go控制替身用于故障窗口，真实容器隔离由下一行与S1实验补充 |
| 实际Docker任务链 | 两用户sample和600519在线；候选下载/跨用户拒绝；实际Go重启后会话和任务保留；强制终止running任务后旧attempt变interrupted，新任务可执行 | 34项断言；强制中断在观察到running后发起，不声称一定击中某个HTTP请求中途 |
| 实际Compose部署 | 三常驻服务、只有Runtime发布loopback端口；sample与带SH标记的600519在线到checkpoint_ready；inspect实际Worker配置与退出清理 | 取数使用公开来源；原始配置/环境值/口令不进入证据 |
| 修复后的Linux数据镜像 | 生产镜像内运行数据模块控制测试、核对源码hash、无网非root只读、退出删除 | 交易所提示从HTTP准入保留到FinanceProvider，并由来源独立核验；受控响应不计为公开取数 |

任务容量是 **1个active＋最多20个queued**。容量测试直接并发验证20个queued；没有独立将“1＋20”整组端到端跑满。10分钟预算通过受控时间/预算设置验证水位和拒绝，无实际等待10分钟。六次模型预算验证数据库许可，没有真实模型发送。旧epoch负例由受控SQL提高epoch，不等同于S5同run恢复。

## 状态与对账依据

提交先取得数据库准入锁，按owner/request_key验证幂等、限制queued数量。调度按queued_at/id领取唯一执行位并创建epoch/随机attempt凭据摘要。Docker创建前保存名称、镜像和标签意图。Worker原始凭据只经stdin交付，不进容器环境、数据库、事件或工件。

Go控制进程持有独立数据库连接的部署锁，停止时取消子工作并等待有界清理结束，再释放控制锁。重启核对所属Worker和已登记operation；不能证明旧执行退出时保持不可调度。确认退出后本阶段将任务记为interrupted，不自动重跑或伪装恢复成功。

数据请求先登记物理ID及服务实例，终态和原响应持久化后ACK。回执另有持久outbox：响应丢失可重发ACK，不重取财报。相同实例明确422输入拒绝只证明本次新POST未派发；404、实例不一致、传输失败和模糊服务错误仍为UNKNOWN，不能释放执行位。

## 本机复现

需要Docker Desktop Linux引擎运行、项目内Go工具链/模块缓存、固定Python基础镜像及数据依赖wheel缓存。可联网构建也可使用deploy目录Dockerfile；本机已验证的构建路径仅使用现有固定内容，不修改系统代理或Docker设置。

```powershell
python scripts/build_worker_image.py
python scripts/build_data_image.py
python scripts/build_runtime_image.py
python scripts/check_stage3_compose.py
```

最后一个入口使用完整Compose部署，临时生成两用户口令与内部凭据，执行验收后停止/删除本次容器，保留本次数据库和工件命名卷。若已有同名项目/网络，它会拒绝覆盖。构建记录保留实际内容地址；部署文件要求注入sha256镜像ID，禁止隐式拉取。

需要持续保留服务供开发时，参照 [Compose操作说明](s3-compose.md) 设置自己保存的两用户口令并使用 `--keep`。S3尚无网页，接口合同见 [用户API](s3-api.md)。启动凭据不要复制到共享文档或聊天。

完整数据库/故障验证使用另一组随机标签资源，不影响Compose的三个服务：

```powershell
python scripts/start_stage3_services.py
python scripts/check_stage3.py
python scripts/check_stage3_runtime.py
python scripts/cleanup_stage3_services.py
```

准备脚本把本次生成的验证配置保存在忽略目录 `.cache/s3-validation.json`，不读用户.env；后续三个入口依赖该文件。清理只处理标签匹配的本次资源，发现Worker/工具未对账则拒绝擦除，默认保留命名卷。重复准备会生成新的一组资源，须先完成当前组验收和清理。

## 失败与修复记录

失败原始证据保留，最终pass不能抹去首次失败。

1. PostgreSQL初始化阶段pg_isready短暂通过，但目标数据库尚不可查询；改为目标库实际SELECT就绪，Compose健康检查同样使用SELECT。
2. 数据库认证返回的attempt只含凭据摘要，首轮内部回调未把已验证原始token留在内存执行上下文，导致工件写入失败；修复并补真实数据库回归，库中仍只保存摘要。
3. 静态检查发现控制连接取得前的错误路径未取消context；补入口defer，原有等待资源清理再解锁的顺序保留。
4. 全包并发测试暴露重复迁移ALTER TABLE与任务写入争锁，出现40P01；迁移在共享锁内查schema版本，已完成版本跳过DDL。新增另一连接池持有活动任务写锁/部署行锁时重复迁移仍可完成的回归，没有串行化业务来规避。
5. 带SH标记的代码通过用户API后被旧数据operation边界拒绝；统一受控格式并保留提示到来源核验，增加从HTTP到实际FinanceProvider的受控回归。明确同实例准入拒绝现在记录未派发证明，避免随后Cancel/404将它变成UNKNOWN；不确定响应仍保留执行位。
6. Compose验证脚本曾生成带点的deployment而被Runtime正确拒绝；另曾把固定Python基础镜像公开GPG_KEY误算运行凭据，改为与固定base的公开值精确比较。这些属于验收脚本修复。

## 仍未完成与限制

- 没有LangGraph同步checkpoint/step许可、模型调用或正式发布事务；不将本阶段candidate作为简历上的完整研究报告成果。
- 没有公开恢复/取消控制。已有未知operation且旧数据实例消失时，S3保留执行位；后续S5需要明确的退出证据和人工处置流程。
- 当前是单部署、单机受控Runtime；容器不等同于MicroVM或生产多租户隔离。Go控制进程是可访问Docker socket的可信组件，Worker无socket/密钥/工件挂载。
- 最新报告以取数当次固定来源、有界窗口与口径核验为准。三公司原文核对沿用S2；S3实际新增验证600519任务链，不声称所有A股逐份审计。
- 数据库和工件卷在测试后保留；容器清理成功不能被解释为持久数据已删除。
