# 0024：隔离层加固——主仓配额、模型网关与测量优先

日期：2026-11-05。状态：已实现并回归；`docs/study/附E-隔离层六项代价与演进方案.md` 六项中需要代码解决的全部项（P0 配额、P1 网关、P2 两项测量）。P3（AppArmor/rootless/Podman/gVisor）不做。

## 背景

六项代价：Worker 持有真实模型 Key、Tool 1 MiB 输出上限未知是否够用、GC 单点、旧 Store 无配额、无静态加密、默认 seccomp 是否足够。

## 决策

### 1. 主 Store 配额（附E 第四节，P0，方案 A）

旧 Store 仍是主链活跃写入者（报告候选/快照/回执都经 `files.Put`），不能退役。配额机制从 HistoryStore 下沉为 Store 级共享方法（`.quota.lock`/`usedBytes`/`reserveQuota`/`putAdmitted`）：`NewWithQuota(root, quota)` 启用（cmd/runtime 经 `FINRUN_ARTIFACTS_QUOTA_BYTES` 配置，默认 2 GiB），`Put`/`Receipt` 全部先 reserve 后写；主仓 `usedBytes` 跳过嵌套 `history/` 子树避免双计；两仓锁文件不同路径互不阻塞。`/v1/storage` 与网页警告扩展为双仓（任一 ≥80%/≥90% 提示）。`New()`（无限额）仅供测试内嵌使用。

### 2. 本地模型网关 + per-run token（附E 第一节，P1，默认关闭）

真实 Key 只留在 Runtime 进程内。`FINRUN_MODEL_GATEWAY=1` 开启后：`execute()` 为每个 attempt 签发 32 字节随机 token（仅内存注册表，结算即撤销）；bootstrap 的 `model_key` 字段携带 token（满足既有协议校验，零版本变更），新增可选 `model_gateway_url`（`FINRUN_MODEL_GATEWAY_URL` 覆盖，缺省从 WorkerURL 推导 `/internal/v1/model`）。网关端点 `POST /internal/v1/model/chat/completions`：校验 token→活跃 attempt 匹配→请求体 ≤512 KiB→`model` 名必须等于部署固定名→以真实 Key 转发 DeepSeek→回传 ≤2 MiB；不记录请求/响应体。Worker 被攻破时拿不到 Key、token 随结算失效、只能经网关发受限请求。默认关闭时 bootstrap 字节不变，既有 S4–S7 证据链零影响。

Python 侧两个单点：`validate_agent_bootstrap` 接受可选网关字段并注入/清除 `FINRUN_MODEL_GATEWAY_URL` 环境变量；新增未绑定模块 `model_gateway.py` 的 `build_model` 工厂在网关环境变量存在时返回 `GatewayModel`（继承 `DeepSeekModel` 仅重绑传输客户端，凭据为 token），默认模式维持"仅 DeepSeek 官方端点"严格校验。11 个链入口机械替换为工厂调用。`model.py` 被付费审批包按字节绑定，保持零改动（首轮直接改它被 `FROZEN_PACK_INPUT_CHANGED` 防线正确拒绝后改为本方案）。

明确不做：Key 拆分/混淆、Envoy/Vault、K8s 级网关；egress allowlist 受 Docker Desktop 限制无法经 API 干净实现——网关已消除 Worker 的供应商直连需求，iptables 级限制以部署配方记录（见实施记录）。

### 3. 测量优先（附E 第二、三节，P2）

- Tool 输出：每次工具执行记录 `output_bytes`（实测 stdout 字节）与 1 MiB 上限的日志行；分页协议不做，若未来 p95 逼近上限再按"结果写文件、stdout 回引用"实施。
- GC：`GCReport.DurationMS`（对象数/回执数/耗时日志行）——mark/sweep 分离仅在测量证明需要后实施。

### 4. 静态加密（附E 第五节，P0 运维动作）

正确层级是操作系统全盘加密（BitLocker/LUKS/FileVault），不改代码；不对内容寻址对象做应用层加密（破坏去重）。本机查询 BitLocker 状态需管理员权限，作为部署待办记录。

### 5. seccomp（附E 第六节，P3）

维持 Docker 默认 seccomp（allowlist，随引擎更新），叠加既有非 root/只读/cap drop/禁网/资源限制；不引入 gVisor/Kata/Firecracker（固定代码 + 不可信数据的威胁模型不成立）。

## 后果

- 新增测试：主仓配额（拒绝/回执联合预留/双仓锁独立/无限仓兼容）、网关（token 生命周期/模型钉扎/体量上限/stub 上游转发与真 Key 注入/两态凭据）、Python 网关（bootstrap 可选字段与环境注入/端点契约/默认严格校验）。
- 配置新增：`FINRUN_ARTIFACTS_QUOTA_BYTES`（默认 2 GiB）、`FINRUN_MODEL_GATEWAY`（默认 0）、`FINRUN_MODEL_GATEWAY_URL`。
- 既有迁移与工件零变更；历史仓配额/锁语义与附B 轮完全一致（同一套共享方法）。
