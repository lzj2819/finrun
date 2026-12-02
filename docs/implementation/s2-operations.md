# S2 可信数据服务与 operation 生命周期

日期：2026-10-15；状态：模块实现与受控异步/HTTP验收通过，完整在线集成由根阶段记录。

## 交付与边界

`python/finrun_data/operations.py`管理本进程的有限异步来源操作；`app.py`提供FastAPI内部接口；`__main__.py`提供单进程入口。数据服务不写工件、不接触Docker或模型凭据，不持有业务任务终态。每个操作单独创建FinanceProvider，防止来源请求计数与原响应跨操作串用。

启动只读取`FINRUN_DATA_TOKEN`，要求32～512字符ASCII、无空白；未配置直接拒绝启动。测试通过显式构造参数注入专用token。内部端口8090只应在Compose业务网络使用，不向宿主发布。开发调用`python -m finrun_data`，`PYTHONPATH`指向项目`python`目录。不能给同一个服务进程启动多份uvicorn worker，因为短时内存状态不共享。

## HTTP 协议 0.2.0

`GET /healthz`无需认证，仅返回`schema_version`与随机生成的`instance_id`。其他请求必须携带`X-FinRun-Token`和`X-FinRun-Instance`。token按固定时间比较；服务代际不匹配返回409 `INSTANCE_MISMATCH`和当前`instance_id`，不执行操作。

| 端点 | 请求与结果 |
| --- | --- |
| `POST /v1/operations` | `{operation_id,kind,payload,timeout_seconds?}`；202新接收、200同输入幂等返回、409同ID不同输入 |
| `GET /v1/operations/{id}` | 返回OperationView；未知404 `OPERATION_UNKNOWN`明确`exit_confirmed=false` |
| `DELETE /v1/operations/{id}` | 请求取消并等待最多2秒；退出已确认返回200，否则202并保留未退出状态 |
| `POST /v1/operations/{id}/ack` | `{receipt_sha256}`；仅退出已确认的终态接受，重复同收据ACK幂等 |

输入示例：

```json
{"operation_id":"physical-op-001","kind":"bundle","payload":{"code":"600519","snapshot_id":"snapshot-001"},"timeout_seconds":120}
```

`kind`仅company、discover、bundle、check_version。company/discover的payload仅六位数字`code`；bundle/check_version可增加有界`snapshot_id`。不接受任意URL、源端点、日期或历史报告选择。最新财报日期基准由来源Provider处理，不由API调用方选择旧期替代。未知字段、重复JSON键、非有限值、错误UTF-8、隐式类型转换均拒绝。请求最多8192字节，限制在框架解析前生效。

OperationView字段为：`schema_version,instance_id,operation_id,kind,input_hash,status,cancel_requested,exit_confirmed,created_at,deadline_at,result,diagnostics,error,receipt_sha256`。status为queued/running/completed/failed/cancelled。终态以前不暴露候选结果；只有实际provider task结束后，done callback才设置`exit_confirmed`和终态收据。

`input_hash`覆盖`kind,payload,timeout_seconds`，不覆盖物理operation_id。规范JSON按键排序、UTF-8 Unicode原样、无额外空白、拒绝NaN/Infinity。终态`receipt_sha256`覆盖整个OperationView但排除receipt字段本身。此规范可包含布尔和整数，区别于S1仅约束快照的规范化规则。Go先持久化完整终态view再回传服务给出的收据；这证明受信Go的接收流程，服务不能独立检查Go文件是否落盘。收据不可替代S3持久operation台账或对象归属检查。

## 取消、限额与保留

- 每个操作从提交起默认最多120秒，参数仅接受1～120的整数，排队时间包含在内。截止计时仅发出task.cancel，不把截止本身视为退出。deadline按单调时钟计算；任务完成时再次校验，不能因事件循环忙碌导致watchdog迟调度而发布过期成功。
- 最多16个未ACK记录、同时最多2个活动来源操作。完成或失败但未ACK的记录继续占容量；饱和返回429，绝不静默驱逐。
- 来源协程是native async。DELETE取消协程、等其退出；若provider正在清理HTTP流，2秒等待耗尽后仍`exit_confirmed=false`。重复DELETE不会向清理阶段再次注入取消。DELETE客户端断开不会取消后台清理任务。
- 取消前完成并已有终态收据的结果保持不变；已收到停止请求后的迟到结果丢弃，退出确认后才形成cancelled。operation deadline导致最终failed/OPERATION_TIMEOUT，同样要求task结束。
- 成功结果最多16MiB；失败/取消时仅保留可信Provider的`raw_responses,announcement,request_count`白名单诊断，也最多16MiB。两者不会同时对外占用结果预算，完整HTTP view低于Go的32MiB上限。来源原响应另外受Provider单次/累计上限约束。
- 原响应证据有意保留公开来源的base64原文；异常`str`、堆栈、任意details不进入响应。无法在限额内保存诊断时明确标记`evidence_unavailable_reason`。
- ACK释放大结果，只保留输入hash与收据tombstone。同ID不能再用，GET/相同POST返回410；不同输入仍409。进程一生最多4096个ID，饱和后拒绝新ID，不能通过清理tombstone重新允许复用。新进程必须使用新instance_id。
- 服务重启丢失短时状态时，404/代际变化不构成旧协程退出证据。Go必须在S3持久台账记录原代际，并独立核查原进程/容器退出后才能恢复。

## 本次验证

2026-10-15，Python3.14.3、FastAPI0.135.3、Pydantic2.13.4、httpx0.28.1，在本机主机权限下完成**30项受控测试**，耗时1.428秒。测试不访问真实公开来源、不读取.env或模型Key；该结果不冒充Python3.12容器依赖兼容或三家公司在线验收。

实际验证覆盖：相同请求仅执行一次；kind/payload/时限冲突；每操作Provider独立；调用方输入冻结；终态前ACK拒绝；错误收据拒绝；ACK重入与ID复用拒绝；终态保留导致容量拒入；tombstone饱和；启动前取消；清理尚未结束时不确认退出；重复取消；DELETE等待方断开；截止后有界清理；排队取消不进入Provider；已完成结果晚取消保持；重启代际与UNKNOWN；异常密钥文本/任意details不反射；失败和取消证据保留；结果/诊断超限；认证、请求字节上限、重复键、非有限JSON、UTF-8及类型/字段白名单。

复现（项目根目录，已具备锁定依赖）：

```powershell
$env:PYTHONPATH='python'
& C:/Python314/python.exe -m unittest discover -s tests/python -p test_data_operations.py -v
```

初次沙箱内测试在创建asyncio事件循环时阻塞。独立faulthandler定位到Python Windows `_fallback_socketpair → accept → ProactorEventLoop._make_self_pipe`，尚未执行应用请求；中止三个对应测试/定位进程后，在主机权限重跑通过。没有修改全局网络配置或应用逻辑来绕过这个环境限制。

## Python 3.12 Linux 镜像实测补验

2026-10-15，新增`scripts/check_data_container_tests.py`，对已经构建的生产镜像按实际内容ID运行，不改镜像、不安装测试依赖。测试文件仅通过stdin注入`/tmp/finrun/tests/python`，生产代码仍从镜像`/opt/finrun/python`导入，启动时校验生产模块hash与当前源码一致。

`--suite operations`在镜像`sha256:2ed84c8bdccc83150f56597a1cb7cc63116c42c2eb55223be8ad7db2948e65f4`、Python3.12.13中实际执行30项测试，全数通过，0失败/错误/跳过，容器exit0。运行身份实际UID10001，network=none、rootfs只读、cap_drop ALL、no-new-privileges、512MiB内存/不增加swap、64 PID、1 CPU、64MiB `/tmp` tmpfs。未注入任何凭据、项目目录或宿主网络。

容器带项目标签与随机唯一validation标签，使用`--rm`；退出后再次按唯一标签查询，确认0遗留。脚本失败或超时也只在image/name/两个标签均匹配后停止并清理，不能删除其他项目容器。

证据：`artifacts/validation/data-container-tests-operations-20261015T024829Z.json`，包括镜像ID、Python版本、实际计数、stdout/stderr、测试和生产源码hash、退出与清理结果。

复现：

```powershell
& C:/Python314/python.exe scripts/check_data_container_tests.py --suite operations
```

`--suite all`用于来源选择/归一化/HTTP生命周期的完整受控测试，需先冻结对应金融模块并重建镜像。该运行保持禁网，真实公开来源仍需单独记录。
