# S0/S1 真实Docker联调与隔离验收

日期：2026-10-15｜结果：S0/S1阶段通过｜下一阶段：S2在线来源服务与快照  
精简可分享证据：[s1-20261015.json](../evidence/s1-20261015.json)；进度：[STATUS](../STATUS.md)

## 环境与构建

Windows11/WSL2，Docker Engine29.8.2、API1.56、Linux/amd64；Go1.27.2。主机Python3.14.3，实际工具镜像Python3.12.13。基础镜像固定内容地址见[base-image.json](../../deploy/base-image.json)与[ADR-0003](../adr/0003-verified-python-base.md)。

生产镜像只包含`finrun_tools`；独立probe镜像用于固定实验，不进入生产工具注册表。实际SDK使用构建后固定image ID。实验镜像可以通过Dockerfile构建，也可从已核查本机base离线复制源码、commit并清理未启动的builder；两种构建的实际ID与源码hash分别记录。

## 实际通过的检查

| 检查 | 实际证据 | 结果 |
| --- | --- | --- |
| Go→Docker→Python | 固定样例经JSON输入，六指标/四规则及身份/hash完整结果与主机参考计算一致；API协商1.56 | pass |
| 基础隔离 | 实际UID10001；根写入失败EROFS；仅lo、无默认路由、固定外部TCP连接未成功；无敏感环境变量名/固定Docker socket | pass |
| 权限设置观察 | 进程CapEff/CapPrm/CapBnd为0，NoNewPrivs=1，Seccomp=2 | pass，证明当前设置，非完整系统调用攻击面验证 |
| 超时 | 实际负载开始后2秒截止；执行阶段错误、有效StartedAt、stderr load_started三项同时确认；exit137且OOMKilled=false | pass |
| 输出上限 | 固定负载目标至多2MiB，Go在累计1MiB处拒绝，ErrOutputLimit可识别 | pass；不是声称实际接收了2MiB |
| 内存上限 | 512MiB容器中有界640MiB目标负载触发OOM，Inspect.OOMKilled=true、非零退出 | pass；不只凭exit137判断OOM |
| 临时空间 | `/tmp`实际写入58720256字节、`/dev/shm`8388608字节，各自ENOSPC；合计64MiB | pass |
| CPU配额 | 四个busy worker约4秒，实际nr_throttled/throttled_usec增长，用量/时长在1核配额容差内；精确数值在JSON | pass，当前单次受控负载，不是吞吐/成功率基准 |
| PID上限 | 实际创建63个child后fork遇EAGAIN，pids.events:max增加1；63个全部回收、剩余0 | pass，结合cgroup事件判断而非只看fork失败 |
| 容器清理 | 七项均实际退出确认、删除确认；结束后按项目标签查询无剩余容器 | pass |
| 离线回归 | 28项Python检查、10项Go顶层检查通过，离线入口明确跳过实际Docker实验 | pass；真实七项另有独立证据 |

七case的Docker Inspect均确认`cgroup_namespace=private`，CPU/PID统计使用每容器视图；切换后端/namespace配置时须重新确认归属和限制。网络实验是受控默认禁网配置，不声称覆盖所有生产多租户攻击方式。当前结果不代表持久任务、恢复或完整金融Agent已完成。

## 原始记录

- 环境：`artifacts/validation/environment-docker-ready.json`。
- 正常工具：`artifacts/validation/tool-container-20261015T021319Z.json`。
- 七项实验：`artifacts/validation/container-isolation-20261015T021330Z.json`，包含原始测试输出、每case预期/观测、镜像ID、退出与清理证据。
- 离线回归与22个源码/契约hash：`artifacts/validation/stage1-offline-20261015T021312Z.json`。
- 最终项目容器零遗留：`artifacts/validation/project-cleanup-final.json`，只读查询返回0个。
- 构建记录：`local-image-build-20261015T015320Z.json`及仅重建probe的`local-image-build-20261015T020606Z.json`。

精简JSON汇总引用原始文件hash；原始运行文件留在本机`artifacts/validation`，精简证据可随项目版本管理。

## 故障与修复记录

1. Docker未启动：用户确认Engine running后，实际API检查通过。
2. Docker Hub auth网络超时：使用已核查的本机固定Python3.12内容，记录版本选择；不改全局代理。
3. 临时Go运行/联网模块等待：验证入口分离编译与运行，已准备的依赖用项目缓存离线校验；成功路径与旧失败记录都保留。
4. PowerShell把`-o`误认为通用参数：包装器改为原样转发Go参数，编译验证通过。
5. deadline错误可能被attach关闭竞态覆盖、stderr丢失：管理器有界收尾collector，保存诊断并保留输出限额优先分类；实际timeout实验通过。
6. 超时测试可能只验证了创建阶段：增加执行阶段、启动时间和负载事件三重断言，避免假阳性。
7. CPU跨语言字段名与容差不一致：统一`cpu_children_remaining`、wall3～6秒和配额0.5～1.2范围，再重建并实测。

## 本机复现

先确保Docker Linux Engine运行，且固定base已存在。以下全部针对本机项目镜像：

```powershell
python scripts/build_tool_images.py
python scripts/check_tool_container.py --skip-build
python scripts/check_container_isolation.py
python scripts/check_stage1.py
```

可用网络环境也可先用`docker compose -f deploy/compose.tools.yaml --profile tools build`构建生产镜像。检查脚本不会自动下载缺失Go依赖；变更依赖后先通过项目工具链准备并锁定。

下一步S2：完整公司/行业支持集合、全部定期报告的latest/修订选择器、原文口径映射、异步operation取消/ACK、不可变快照及工件；S3再接PostgreSQL持久任务。模型Key仍未使用。
