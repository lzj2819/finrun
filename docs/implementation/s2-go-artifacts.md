# S2 Go 工件模块：Linux 分支实际验证

记录日期：2026-10-15｜结果：**3 个包、14 个顶层测试与 8 个子用例全部通过，无 skip**。

Windows 单元测试不能证明 Linux 下 `install_unix.go` 的 `os.Link` 发布逻辑已经执行。本次将当前源码交叉编译为 Linux/amd64 测试二进制，再在本机 Docker 的真实 Linux 容器内执行，补齐该平台分支的验收。

## 实际环境与边界

| 项目 | 本次实际值 |
| --- | --- |
| 编译工具链 | 工作区 Go 1.27.2 windows/amd64，`CGO_ENABLED=0 GOOS=linux GOARCH=amd64` |
| 模块与缓存 | 只使用工作区 GOCACHE/GOMODCACHE，`GOTOOLCHAIN=local GOPROXY=off`；仅对子进程生效 |
| Engine | Docker 29.8.2，API 1.56，Linux/amd64，WSL2 内核 6.18.54.1 |
| 固定镜像 | Python 3.12.13，内容 ID `sha256:57cd7c3a7a273101a6485ba99423ee568157882804b1124b4dd04266317710de` |
| 执行身份 | 真实 Linux x86_64，UID 10001；配置用户 `10001:10001` |
| 隔离 | network none、只读根目录、cap drop ALL、no-new-privileges、private cgroup namespace |
| 资源 | CPU 1、内存及 swap 总限制 256 MiB、pids 64、`/tmp` 128 MiB tmpfs |
| 文件输入 | 3 个可信 ELF64 测试二进制和 2 份合同 fixture；通过 stdin 的 base64 JSON 注入，约 30.6 MB；没有宿主 bind mount |

为运行 Go 测试二进制，只有该验证容器的 `/tmp` 显式允许 exec。这里执行的是已编译、已记录源码与二进制 hash 的项目测试，不是 Agent 生成代码的生产沙箱策略。没有向容器传入模型 API key、数据服务 token、任意外部数据或宿主路径。

## 三个包验证了什么

| 包 | 顶层用例 | 实际覆盖 |
| --- | ---: | --- |
| `internal/snapshot` | 4 | Go/Python 共享规范化字节与 hash 向量；中文和转义两个子用例；重复键/非法代理字符拒绝；有效值 hash 忽略来源身份但保留金额变化 |
| `internal/artifacts` | 5 | 当前在线 envelope 的 hash/来源证据校验与归属冻结；6 个损坏/未绑定负例；12 并发写入同内容；同 owner/run 不可覆盖、不同 owner 隔离；损坏文件拒绝；发布后无 pending 文件残留 |
| `internal/dataapi` | 5 | 同代际 404 不代表退出；代际变化/重复 JSON 拒绝；终态与身份门控 ACK；可信服务地址边界；明确 admission 冲突与未知发送状态区分 |

Linux 测试使用各包工作目录 `/tmp/finrun/internal/<包>`，对应 fixture 位于 `/tmp/finrun/contracts/fixtures/`，没有通过修改相对路径规避实际读取。三个测试二进制均通过 ELF64 小端格式检查，并在 runner 写入前验证内容 hash 与字节数。

上述验证覆盖的是本次记录的 Go 代码及 Linux 文件系统分支，不是全项目端到端验收；在线数据源的可达性、用户身份权限、数据库事务和断电恢复分别有自己的验证阶段。容器资源配置来自实际 inspect，未将这次无负载的单元测试当作额外的 CPU/OOM 攻击实验。

## 退出、清理与证据

实际 inspect 确认容器 `exited`、退出码 0、`OOMKilled=false`。随后按唯一验证 label 与固定 image ID 核查归属，删除本次容器；再次查询该 label 为 **0 个残留容器**，按名称 inspect 也确认不存在。

- [执行入口](../../scripts/check_go_data_container_tests.py)
- [本次完整验收 JSON](../../artifacts/validation/s2-go-linux-tests-20261015T025219Z-34d248f0.json)：工具版本、Engine/镜像 ID、17 份源码/合同/配置/脚本 hash、3 个二进制 hash、stdin 内容 hash、真实配置、逐包完整测试输出、退出与清理证据。
- 当前运行引用的 Linux 文件发布实现：[install_unix.go](../../internal/artifacts/install_unix.go)；工件与快照校验分别在 [store.go](../../internal/artifacts/store.go)、[freeze.go](../../internal/artifacts/freeze.go)、[validate.go](../../internal/snapshot/validate.go)。

脚本在编译前后、容器执行后检查源码 hash 一致性，避免并发编辑后仍把旧二进制算作当前代码通过。全部预期顶层用例必须实际开始且通过，任意 skip、缺失用例、非零退出、OOM 或无法确认清理都会失败。发生执行超时时，独立进行本次容器的检查、停止/必要时 kill、确认退出与删除；无法证明清理时保存错误，不宣称完成。

## 复现

本地 Docker Linux Engine 已运行、固定基础镜像与工作区 Go 缓存已准备后，在项目目录执行：

```powershell
python scripts/check_go_data_container_tests.py
```

没有外部下载与全局设置修改。编译产物位于 `.cache/s2-linux-test/`，每次验收在 `artifacts/validation/s2-go-linux-tests-<时间>-<随机尾缀>.json` 保存独立记录。若缺少镜像、依赖或本地 Engine 权限，先查看保存的失败步骤；脚本不会自动联网安装或改 Docker 配置。
