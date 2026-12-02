# FinRun 财报研究 Agent Runtime

> 2026-10-21 当前默认工作台已统一使用多市场历史数据和完整 Agent：沪深/港股/美股非金融研究、逐期指标/TTM、报告校验发布和 B1 监测。当前本机入口为 http://127.0.0.1:8080 ，使用 `.cache/history-services.json` 中本机访问口令。运维入口为 `scripts/history_services.py`；下文 S0～S7 命令及单市场范围保留为历史基线，不是当前推荐启动方式。设计、迁移及最新验证见 [默认主流程统一](docs/implementation/history-primary-integration.md)。

面向 2028 届、深圳 Agent Runtime / Agent Infra 实习岗位的财报研究与风险监测项目。

当前阶段：S0～S7项目基线已完成，按验收台账保留实际实验范围。可在本地网页输入股票代码，自动联网取最新定期财报，由DeepSeek选择受限分析工具，生成通过数值与证据校验的正式报告，并下载JSON/Markdown。Go管理持久任务、预算、动态Worker和禁网计算容器；网页支持安全边界暂停、同快照恢复、取消、失败任务冻结版本关联重试与只读检查点；财报监测支持订阅、当前版本检查、去重、完整基准和风险变化事件。验收范围与后续扩展边界见最终台账。

- [产品需求文档：功能范围、用户流程、数据口径与验收](docs/PRD.md)
- [总体架构：模块、容器、协议、持久化与恢复](docs/ARCHITECTURE.md)
- [逐功能GitHub复用：FR-01～17、源码入口、许可与自主边界](docs/OPEN_SOURCE_REUSE.md)
- [架构决策：本机Docker与SDK管理模块](docs/adr/0001-local-docker-runtime.md)
- [逐步实施方案：阶段、产物、验证与记录方式](docs/IMPLEMENTATION_PLAN.md)
- [当前进度：已做、正在做、限制与下一步](docs/STATUS.md)
- [验证台账：未决项、AC状态与证据](docs/VALIDATION.md)
- [项目方案、一个月计划、招聘要求映射与验收](docs/PROJECT_BLUEPRINT.md)
- [开源 Runtime 工具核查](docs/research/runtime-tools.md)
- [金融业务与工作流工具选型](docs/research/finance-tools.md)
- [BOSS 相关岗位与证据边界](docs/research/jobs-public.md)

产品确定为：输入沪深A股非金融公司股票代码，自动联网获取最新定期财报，使用DeepSeek选择分析工具，生成带证据的报告，并监测后续财报更新。历史方案与PRD范围不同时，以PRD为准。

计划核心栈：自主Go运行管理层 + Python/LangGraph财报工作流 + DeepSeek + PostgreSQL + Docker。OpenTelemetry、Kubernetes / MicroVM为核心验收完成后的扩展。

部署基线：本机Docker Desktop Linux containers/WSL2；常驻Go Runtime、Python数据服务与PostgreSQL，按attempt动态启动可信Worker，固定计算工具另起禁网受限容器。开源细节核查见[Runtime](docs/research/architecture-runtime-reuse.md)、[金融/Agent](docs/research/architecture-finance-reuse.md)、[平台](docs/research/architecture-platform-reuse.md)三份源码报告。

S5当前入口（需本机镜像已构建、Docker引擎运行）：

```powershell
python scripts/stage5_services.py start
```

打开本机 `http://127.0.0.1:8080`。在自己电脑上打开忽略目录的 `.cache/s5-validation.json`，仅复制 `user_a_token` 到网页访问口令框；不要分享整个配置。模型配置使用私有 `.env`，`.env.example` 保持空密钥。使用完运行 `python scripts/stage5_services.py cleanup`，容器清理而数据库及报告卷保留。再次start创建独立环境；原Compose入口保留S3验收范围。操作与复现见[S5部署](docs/implementation/s5-deploy.md)。

[S5控制与恢复设计](docs/implementation/s5-design.md)、[ADR-0007](docs/adr/0007-safe-control-and-recovery.md)、[验收](docs/implementation/s5-validation.md)和[精简证据](docs/evidence/s5-20261015.json)记录跨attempt预算/版本锁定、真实在线暂停恢复、结果保存与检查点间隙的实际进程崩溃实验。模型结果未记录时拒绝盲目重发；受控故障替身与真实DeepSeek分开计数。S7已实现失败任务冻结版本关联新run重试，Resume继续保持原run与累计预算。

S5最终回归：主机147项Python通过/1项依赖缺失跳过、90项Go通过/1项独立Docker探针跳过、33项真实数据库测试及vet通过；Linux Agent24项全部执行。9个实际Docker案例106项断言、19项控制DOM与28项实际浏览器检查通过。在线600519恢复报告为partial；故障案例使用明确mock，浏览器样例真实调用模型。不同证据层次分别计数，完整AC状态见验证台账。本轮服务已清理，命名数据库/报告卷保留。

[S4验收与复现](docs/implementation/s4-validation.md)、[部署说明](docs/implementation/s4-deploy.md)、[精简证据](docs/evidence/s4-20261015.json)记录：141项Python、72项Go及vet通过，镜像内17项工作流测试、95项真实集成检查、18项实际浏览器检查通过。三家公司均生成真实在线模型报告；现金流/负债轨迹使用显式虚构样例和真实模型，不算真实财报。无效密钥实际失败且不发布报告。计数属于不同层次，不相加为唯一测试总数。

早期固定工具入口（S0/S1；PowerShell7）：

```powershell
./scripts/bootstrap-go.ps1
python scripts/check_environment.py --output artifacts/validation/environment.json
python scripts/check_stage1.py
python scripts/run_sample_tool.py
python scripts/build_tool_images.py
python scripts/check_tool_container.py --skip-build
python scripts/check_container_isolation.py
```

Go项目内入口为`./scripts/go.ps1`。离线检查与实际容器检查分别记录。S0～S3无需模型Key，验证入口不读取用户`.env`。

当前模块记录：[Python固定工具](docs/implementation/finance-bootstrap.md)、[Go工具管理](docs/implementation/runtime-bootstrap.md)、[真实Docker验收](docs/implementation/docker-validation.md)。[可分享证据](docs/evidence/s1-20261015.json)包含7项实测及源码hash；最新事实以STATUS/VALIDATION为准。离线构建需要本机已存在记录中的base内容；可联网环境也可用Dockerfile/Compose构建。

[公开来源前置探针](docs/implementation/source-probe.md)保存早期三公司端点与600519原文8项金额核对的历史过程。[营收口径](docs/adr/0002-revenue-definition.md)明确为合并营业收入；后续完整S2验证见下文。

S2已在这些早期探针基础上完成[设计与实现](docs/implementation/s2-design.md)和[真实验收/复现](docs/implementation/s2-validation.md)：93项Python/24项Go回归、真实Linux64项Python/14项Go、三公司33次公开请求与45个工件hash验证通过。6份官方财报原文48项金额比较一致。[S2精简证据](docs/evidence/s2-20261015.json)可随项目保存，[开源归属](THIRD_PARTY_NOTICES.md)保留适配代码许可。

当前本机镜像已构建，可自动运行并清理一次真实数据闭环：

```powershell
python scripts/check_stage2_online.py --companies 600519
```

不加companies参数则运行600519、000858、300750。此入口临时生成内部服务凭据、不读取`.env`或模型Key；记录保存于artifacts/validation。S2独立Go入口为`cmd/datafetch`，接受任意可校验的沪深A股代码，手动服务启动与重建见S2验收文档。

S3完整部署与实际验收入口（需本机已存在固定镜像）：

```powershell
python scripts/check_stage3_compose.py
```

它启动Go Runtime、数据服务、PostgreSQL，验证两用户、样例和带交易所标记的真实取数，完成后停止容器并保留数据卷。需要持续运行时，按[Compose操作说明](docs/implementation/s3-compose.md)设置自己保存的两用户口令并使用`--keep`；S3通过API操作，尚无网页。

[S3设计](docs/implementation/s3-design.md)、[验收/重现与限制](docs/implementation/s3-validation.md)、[可分享证据](docs/evidence/s3-20261015.json)记录历史基线的103项Python、60项Go回归、Linux67项数据测试、34项运行生命周期检查及28项完整Compose检查。S3的`checkpoint_ready`仍不计为正式报告；S4独立发布与网页见上文。

## S6 财报监测

每天北京时间09:00及启动后检查当前披露，手动公司级冷却60秒，每用户最多10个未移除订阅。发现版本后冻结输入排队，partial不推进完整基准，迟到版本不倒退基准；生成基准与发布时实际比较基准分别保留。sample与online隔离，检查未知结果不盲目重发。

[设计](docs/implementation/s6-design.md) · [部署与操作](docs/implementation/s6-deploy.md) · [验收记录](docs/implementation/s6-validation.md) · [精简证据](docs/evidence/s6-20261015.json)。运行`python scripts/stage6_services.py start`；只在自己电脑读取私有访问口令。最终验证服务已清理，数据库和工件卷保留；重新start创建独立环境。

## S7 完成交付

[部署启动](docs/implementation/s7-deploy.md) · [最终验收](docs/implementation/s7-validation.md) · [证据索引](docs/evidence/s7-20261016.json) · [演示说明](docs/DEMO.md) · [简历材料](docs/RESUME.md) · [复盘](docs/RETROSPECTIVE.md)。当前启动入口为`python scripts/stage7_services.py start`。已有冻结输入的failed任务可创建关联新任务重试，使用原财务值及独立预算；冻结前失败只重新查询最新。S7实际Docker5案例33检查、实际浏览器14检查通过；受控模型外部发送0，真实来源/模型证据保留S4/S6范围。验证服务已清理，命名数据卷保留。
