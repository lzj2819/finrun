# S7 本机启动与验证（历史文档）

日期：2026-10-16；2026-11-14 标记为历史入口。

> 当前生产统一使用 `python scripts/history_services.py`。`stage7_services.py` 仅作为 history 的基础模块保留，不应再单独启动 S7 与 history 争用 8080。当前研究链为 3.2 / reading-policy 5.0、四角色、每 run 最多 7 次发送、15 分钟活动预算。

## 使用

Docker Desktop Linux Engine 运行后，当前生产先检查状态，再按需变更：

```powershell
python scripts/history_services.py status
```

> 校正（2026-12-01）：本文其余 `stage7_services.py start/restart/cleanup` 及「独立验收」中的 S7 脚本均为已归档的历史命令，不应再执行；新环境 `start` 需显式传入数据、Worker、Runtime 三个内容寻址镜像及 `--model-mode mock|live`。历史事实不作改写。

网页地址http://127.0.0.1:8080。打开后直接进入研究主界面，不需要输入用户访问口令；服务端自动建立本机身份 A 的会话。模型配置保留在`.env`，`.env.example`密钥为空。当前 history research 每 run 最多 7 次发送、15 分钟活动预算；S7 旧流程的六次发送说明仅作历史记录。

脚本使用finrun-runtime:s7和未改变的S6正式Agent、数据及工具镜像。新建独立PostgreSQL/工件卷，schema v6向后兼容旧任务。Runtime受信任并持有Docker socket；动态Worker/工具不持有该socket，固定工具禁网。数据源不开放到宿主；验证数据库仅loopback随机端口。

## 重试与控制

failed任务已有快照时，“重试该数据版本”创建关联新run、新图线程和独立预算，只重绑定冻结输入身份；不重新查最新，也不复制旧模型操作。原任务没冻结快照时，只有“重新查询最新数据”。恢复保持原run/预算，二者明确分开。

已有活动retry时不同key请求冲突；同key重放返回同child。退出/旧来源状态无法确认时拒绝创建，不假造退出。暂停/恢复/取消及监测操作沿用[S6说明](s6-deploy.md)。

```powershell
python scripts/stage7_services.py restart
python scripts/stage7_services.py cleanup
```

restart仅在没有排队/活动任务、未完检查和动态资源时复用当前卷；暂停任务可在版本一致时恢复。cleanup确认退出后移除本组容器/空网络，保留两个命名卷。再次start创建另一组环境，不自动恢复旧卷；验收原始结果在artifacts中独立保留。

## 独立验收

```powershell
python scripts/build_runtime_image.py --stage S7
python scripts/build_stage7_fixtures.py
python scripts/check_stage7.py
node scripts/check_stage7_web.cjs
python scripts/check_stage7_migration.py
python scripts/check_stage7_runtime.py --suite fast
python scripts/check_stage7_runtime.py --suite long
```

只在独立验证环境顺序执行，fast/long会替换Runtime使用明确受控镜像。所有S7受控case外部模型发送0；long真实等待十分钟，使用固定等待Worker，不修改数据库预算/时钟。正式Agent与数据/工具生产源码沿用S6，经源码hash核对复用Linux33/81项证据；主机依赖缺失的skip不计pass。实际浏览器、秘密检查、资源审计和清理另见[S7验收](s7-validation.md)。
