# 隔离层加固实施记录（2026-11-05）

依据 `docs/study/附E-隔离层六项代价与演进方案.md`，落地其优先级表中全部需要代码的项；P3 不做。决策见 [ADR-0024](../adr/0024-isolation-hardening-quota-gateway.md)。

## 1. 主 Store 配额（P0，附E 方案 A）

- [store.go](../../../internal/artifacts/store.go)：配额机制（`quotaLock`/`usedBytes`/`reserveQuota`/`putAdmitted`）下沉为 Store 级共享方法；`NewWithQuota(root, quota)` 启用，`Put`/`Receipt` 先 reserve 后写（回执文件与对象副本同一事务联合预留）；主仓 `usedBytes` 跳过嵌套 `history/` 子树（防双计）。
- [history.go](../../../internal/artifacts/history.go)：HistoryStore 全部委托共享方法，语义与附B 轮逐字节一致；两仓 `.quota.lock` 路径不同，互不阻塞。
- [cmd/runtime/main.go](../../../cmd/runtime/main.go)：`FINRUN_ARTIFACTS_QUOTA_BYTES`（默认 2 GiB=2147483648）启用主仓配额。
- `/v1/storage` 增加 `main_store` 用量/配额/占比；网页存储警告改为"任一仓 ≥80%/≥90%"。

## 2. 本地模型网关 + per-run token（P1，默认关闭）

- [model_gateway.go](../../../internal/runtimeapp/model_gateway.go)：内存 token 注册表（32B 随机/attempt）；`POST /internal/v1/model/chat/completions`（Bearer token→活跃 attempt→模型名钉扎→512 KiB/2 MiB 体量上限→真实 Key 注入转发→原样回传；不记录体）。
- [runtime.go](../../../internal/runtimeapp/runtime.go)：`FINRUN_MODEL_GATEWAY=1` 时 bootstrap 的 `model_key`=token、新增可选 `model_gateway_url`（`FINRUN_MODEL_GATEWAY_URL` 或从 WorkerURL 推导）；token 随 attempt 结算撤销；网关路由仅在启用时注册。
- [manager.go](../../../internal/worker/manager.go)：Bootstrap 新增可选 `ModelGatewayURL`（http(s) URL 校验；数据管线禁带）。
- Python：`finrun_agent/__main__.py` `validate_agent_bootstrap` 接受可选 `model_gateway_url` 并注入/清除 `FINRUN_MODEL_GATEWAY_URL`；新增 `finrun_agent/model_gateway.py`（未绑定新文件）：`build_model(config)` 工厂在网关环境变量存在时返回 `GatewayModel`（继承 `DeepSeekModel`，仅把传输客户端重绑到网关 URL，凭据为 token；请求/响应契约与错误映射全部继承），否则返回直连 `DeepSeekModel`。11 个链入口把 `DeepSeekModel(ModelConfig(` 机械替换为 `build_model(ModelConfig(`；mock 模式不受影响。
  **冻结包约束**：`python/finrun_agent/model.py` 被审批包 `financial-evidence-executable-approval-20261102-r8` 按 SHA256 绑定。首轮曾直接在 model.py 内加网关分支，全量回归被 `FROZEN_PACK_INPUT_CHANGED` 正确拒绝（源码稳定性防线生效）；已将 model.py 恢复到与包哈希完全一致的字节（sha256 复核通过），网关逻辑全部移入未绑定的 `model_gateway.py`。既有付费审批绑定不受影响，无需重冻结。
- egress 说明：网关启用后 Worker 无需供应商直连；iptables 级 allowlist 在 Docker Desktop 上无法经 API 干净实现，受限网络配方——为 Worker 建独立 `--internal` 网络，容器经 `extra_hosts: host.docker.internal:host-gateway` 仅达宿主（Go 回调/网关/检查点库均在宿主），示例如下（compose 片段，运维自行评估 DNS/时钟需求）：

  ```yaml
  networks:
    worker_net:
      driver: bridge
      internal: true   # 无外网路由；宿主服务经 host-gateway 可达
  services:
    runtime:
      networks: [worker_net]
      extra_hosts: ["host.docker.internal:host-gateway"]
  ```

## 3. 测量（P2）

- Tool 输出：每次执行日志 `tool <name>: output_bytes=<n> limit=1048576 exit=<bool>`（无体内容）；据此可算 p50/p95/max。分页协议按附E 不做。
- GC：`GCReport.DurationMS` + 回收日志 `history gc: receipts=… reachable=… orphans=… reclaimed=… pending=… in <ms>ms`；`/v1/storage` last_gc 含耗时。mark/sweep 分离留待测量证明需要。

## 4. 运维待办（非代码）

- **全盘加密（附E P0）**：本机为 Windows，正确层级是 BitLocker。查询状态需管理员权限（本轮以普通权限尝试 `manage-bde`/`Get-BitLockerVolume` 均被拒），请以管理员运行 `manage-bde -status` 确认 C:/E: 卷保护状态；未开启则开启（含恢复密钥备份）。
- 保持 Docker Engine 更新（默认 seccomp profile 随引擎演进）；不修改默认 profile。

## 5. 验证

- Go：`build`/`vet` 通过；artifacts 全套（含新增 4 项主仓配额测试）通过；runtimeapp 网关 3 项测试（token 生命周期/钉扎/体量/stub 上游转发）通过；全量 `test ./... -count=1`（真实 PostgreSQL 16 临时容器）见 STATUS。
- Python：新增 `test_model_gateway` 5 项（bootstrap 环境注入/URL 契约/网关端点/默认严格校验）通过；全量回归见 STATUS。
- JS `node --check` 通过。
- 网关转发以 stub 上游受控验证；真实 DeepSeek 调用仍受既有 live 审批边界约束，本轮零新增外发。

## 范围外（按附E）

Key 拆分/混淆、分页协议、lakeFS/DVC、应用层加密、gVisor/Kata/Firecracker、AppArmor（P3）、rootless/Podman 评估（P3）。
