# S1 Go 固定工具执行：实施记录

日期：2026-10-14｜依据：[实施方案](../IMPLEMENTATION_PLAN.md)、[总体架构](../ARCHITECTURE.md)  
状态：初版记录保留；2026-10-15真实Docker闭环与七项资源实验已通过，当前证据见[Docker验收](docker-validation.md)。

## 本阶段完成范围

- `go.mod` / `go.sum` 锁定 Moby client `v0.6.2`、API `v1.56.1`，不使用旧 `docker/docker` SDK 接口。
- `internal/sandbox` 注册固定 `financial_metrics` 工具：镜像必须是本地 `sha256` image ID 或 repository digest；入口固定为 `python -m finrun_tools financial_metrics`。
- 输入为至多 1 MiB 的 UTF-8 JSON，拒绝重复键，保留字符串数值；仅移除 JSON 格式空白后补单个换行。snapshot hash 由 Python 工具验证。
- 先 attach 并开始读取输出，再注册 `next-exit`，再 start、写入 stdin；工具不依赖 EOF。
- Docker 输出帧在交给官方 `stdcopy` 前检查 8 字节头和总长度，stdout / stderr 共 1 MiB；超长声明不能先触发 SDK 大缓冲分配。截断帧、未知 stream、daemon stream error 均失败。
- 成功需要 Wait 与 Inspect 退出证据相符、exit code 0、无 OOM、唯一 JSON 对象和匹配请求身份；工具 error 只作为诊断。
- 默认禁网、只读根、UID/GID `10001:10001`、drop ALL、no-new-privileges、Docker 默认 seccomp、CPU 配额 1、内存/内存加 swap 上限 512 MiB、PID 64、`/tmp` 56 MiB＋shm 8 MiB、日志驱动 none、执行期限至多 30 秒。
- 取消/失败使用独立 15 秒清理上下文：确认归属，必要时 stop / kill，Inspect 实际退出，再非 force remove，最后确认容器不存在。清理阶段错误保留在返回值和记录中。
- create 响应丢失时保留随机确定资源名；无法核实创建结果返回 `creation_outcome_unknown`。S1 没有持久 intent 和重启对账，因此不能声称解决 Go 进程被杀死后的遗留资源问题。
- `cmd/toolcheck` 是本地工程实验入口，输出 Engine/API、镜像、声明策略、退出/清理证据和错误，不是公共产品接口。

## 编译与检查记录

项目工具链：`.tools/go1.27.2/go/bin/go.exe`，实际输出 `go1.27.2 windows/amd64`；模块最低语言版本为 Go 1.24。构建和模块缓存只写项目 `.cache`，`GOTOOLCHAIN=local`。

`go mod tidy` 首次默认代理连接失败，改用单次进程 `GOPROXY=https://goproxy.cn` 成功；没有关闭 Go checksum 验证或修改全局 Go 配置。下载曾出现 HTTP/2 警告，最终 exit code 0，依赖编译通过。

验证命令：

```powershell
$env:GOCACHE = Join-Path (Get-Location) '.cache/go-build'
$env:GOMODCACHE = Join-Path (Get-Location) '.cache/go-mod'
$env:GOTOOLCHAIN = 'local'
& './.tools/go1.27.2/go/bin/go.exe' test ./internal/sandbox ./cmd/toolcheck
& './.tools/go1.27.2/go/bin/go.exe' vet ./internal/sandbox ./cmd/toolcheck
```

当前两项 exit code 均为 0。测试验证了正常分流、超长帧头、累计流量、截断、完整 payload 与 EOF 同时返回、未知 stream、daemon 错误、严格请求/响应身份、重复键、注册等待顺序、期限回收、stop 失败后 kill 并保留错误、删除失败不得报清理成功。容器调用使用 fake Engine；这些测试证明本项目协调代码的行为，不证明 Docker 实际隔离生效。

2026-10-15 补充：增加显式启用的 `docker_integration_test.go`，五种受控实验先通过 policy 安全门才运行负载。timeout 验收要求错误阶段为 `execution_deadline`、有效 Docker StartedAt，以及 stderr 中当前 timeout workload 的 `load_started` JSON；create/attach/start 超时不能算执行超时实验通过。异常路径关闭 attach 后最多一秒收尾 collector，保留 stderr，并在 context 截止与读流关闭竞态时保留截止分类；真正的输出超限仍可独立判别。相应 fake Engine 回归与普通测试/vet通过，真实实验由根验证流程另存证据。输出与内存实验中 2 MiB / 640 MiB 只记录为负载上限或目标，不是已实际输出或分配的测量值。

## 真实验证入口（2026-10-15已通过）

确认 Docker Desktop Linux Engine 可达后，构建工具镜像，使用构建后的固定内容地址：

```powershell
$finrunImageID = docker image inspect finrun-tools:s1 --format '{{.Id}}'
./scripts/go.ps1 build -o .cache/toolcheck.exe ./cmd/toolcheck
& './.cache/toolcheck.exe' `
  -image $finrunImageID `
  -input contracts/fixtures/tool_metrics_sample.json `
  -docker-host npipe:////./pipe/dockerDesktopLinuxEngine
```

镜像标签仅用于定位已构建镜像，实际传入 image ID。Linux/WSL 环境可使用 `unix:///var/run/docker.sock`；Docker SDK不会自动读取 Docker CLI 的 context，需要明确 endpoint 或配置 `DOCKER_HOST`。本示例中的 Engine endpoint 须由当前环境核对。

验收要求：工具输出身份/hash与 fixture 一致；真实数值与 Python 受控计算一致；退出确认和清理确认均为 true；不存在此次记录的容器。受控 fixture 必须保留 `source_mode=sample`，不得计入真实联网研究任务。

禁网、UID、只读写入失败、CPU/内存/PID/tmpfs/输出限制和超时已在本机受控负载实际验证；Inspect确认每容器cgroup namespace为private。清理失败逻辑另有fake Engine测试，当前没有真实恢复成功率或吞吐基准。具体范围和原始结果见Docker验收记录。

## 暂未实现

任务状态机、PostgreSQL事务、Worker管理、持久预算、业务权限、暂停与同thread恢复、监测、原始财报抓取、真实 DeepSeek、报告发布和 UI 均不属于这个 Go 子模块的完成范围。S1 工具结果的金融结构由 Python 固定实现/共享契约校验；Go本阶段只核对传输、JSON/envelope和身份，不把类型校验升级成金融真实性证明。

## 一手源码依据

采用公开 SDK API，未复制 SDK 或 OpenSandbox 内部实现。主要依据：

- [Moby SDK create options](https://github.com/moby/moby/blob/client/v0.6.2/client/container_create_opts.go)、[attach](https://github.com/moby/moby/blob/client/v0.6.2/client/container_attach.go)、[wait](https://github.com/moby/moby/blob/client/v0.6.2/client/container_wait.go)。
- [hijacked connection](https://github.com/moby/moby/blob/client/v0.6.2/client/hijack.go)、[stdcopy](https://github.com/moby/moby/blob/client/v0.6.2/api/pkg/stdcopy/stdcopy.go)、[资源配置](https://github.com/moby/moby/blob/client/v0.6.2/api/types/container/hostconfig.go)。
- [stop](https://github.com/moby/moby/blob/client/v0.6.2/client/container_stop.go)、[kill](https://github.com/moby/moby/blob/client/v0.6.2/client/container_kill.go)、[inspect](https://github.com/moby/moby/blob/client/v0.6.2/client/container_inspect.go)、[remove](https://github.com/moby/moby/blob/client/v0.6.2/client/container_remove.go)。

源码核对使用 agent-reach 推荐的 GitHub CLI，只读访问。浏览器前置检查显示 Chrome 未连接，公开源码使用静态 GitHub API，无需登录浏览器操作。
