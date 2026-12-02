# S2 真实闭环验收与复现

日期：2026-10-15；结论：S2阶段通过。范围为可信数据服务、来源/公告/三表、不可变工件和固定工具；完整任务平台、Agent模型与网页尚未交付。

设计：[S2设计](s2-design.md)。实现：[金融来源](s2-finance.md)、[operation](s2-operations.md)、[Go/Linux工件](s2-go-artifacts.md)。[精简证据](../evidence/s2-20261015.json)保存源码及原始证据hash；原始记录在本机artifacts中保留。

## 实际结果

| 验证 | 结果 | 证据 |
| --- | --- | --- |
| 主机控制回归 | 93 Python、24 Go顶层测试通过，go vet通过 | `artifacts/validation/stage2-offline-20261015T025713Z.json` |
| 真实Linux Python | Python3.12.13，64项数据模块控制测试通过，0跳过；UID10001/禁网/RO，退出和清理确认 | `artifacts/validation/data-container-tests-all-20261015T025708Z.json` |
| 真实Linux Go | 三包14项顶层测试通过，含Linux排他文件发布；退出和清理确认 | `artifacts/validation/s2-go-linux-tests-20261015T025219Z-34d248f0.json` |
| 官方原文 | 6份PDF，48项Decimal金额比较一致；实际页码/表头/单位核对 | [原文审计](s2-source-audit.md) |
| 公司身份 | 四次官方profile验证沪深主板/创业板/科创板证券类型，再与FinanceIndex双标识核对 | [身份来源证据](../evidence/s2-company-identity-20261015.json) |
| 三公司真实Docker闭环 | 33次公开来源请求；三份快照/证据通过Schema与跨语言hash验证；工具输出与相同冻结输入的主机计算一致 | `artifacts/validation/s2.20261015T025705Z.18f57bb2/manifest.json` |
| 全部在线工件 | 45个内容对象逐个重新计算hash一致，终态结果落盘后ACK；数据服务与工具退出/清理确认 | 同上；末次项目标签查询0容器遗留 |

| 股票 | 来源确认最新期 | 取数 | 本轮结果 |
| --- | --- | --- | --- |
| 600519 贵州茅台 | 2026H1，2026-06-30 | 11请求/本期与同期三表 | 完整数据快照与六指标/四规则通过 |
| 000858 五粮液 | 2026H1，2026-06-30 | 11请求/本期与同期三表 | 完整数据；历史未绑期更正ID保留，不误作最新期修订 |
| 300750 宁德时代 | 2026H1，2026-06-30 | 11请求/本期与同期三表 | 完整数据；API已经是元，未再次按PDF千元放大 |

每家公司查询四类定期报告和补充更正类别，在限定时间窗/页数内完整取得后按报告期排序。“最新”仅指当次来源可识别结果；不声称所有数据源原子一致，或将抓取日期当作财务报告期。

最终数据镜像：`sha256:2c0308581bc7c8b630cd0184c2cb3a6447894239557a95f634aff4ab14dd7891`；固定Python3.12.13基础及16个Linux依赖wheel，版本和hash保存在`deploy/requirements-data.lock`。工具镜像继续使用S1已经验收的固定内容。

## 当前可运行入口

本机现有镜像/依赖已准备。项目根目录执行：

```powershell
python scripts/check_stage2_online.py --companies 600519
```

脚本自动创建临时内部凭据与本机Docker数据服务，执行Go取数/冻结和真实工具，保存证据，最后退出清理。不会读取`.env`或模型Key。默认不加companies参数则运行本轮三家公司。固定来源发生故障时输出稳定错误，保留已有证据，不切换sample。

离线及镜像验证：

```powershell
python scripts/check_stage2.py
python scripts/check_data_container_tests.py --suite all
python scripts/check_go_data_container_tests.py
python scripts/summarize_stage2.py
```

本机受限执行环境中，Python异步socketpair可能阻塞，验证工具需正常主机进程权限；这与应用HTTP取消语义分开记录。无需修改WSL或系统代理。

重建镜像运行`python scripts/build_data_image.py`。该离线入口要求`.cache/s2-wheels`有锁定的CPython3.12/Linux amd64 wheel、且固定base存在；在线环境可以用`deploy/Dockerfile.data`与`compose.data.yaml`构建。S2 Compose仅为CLI验证发布127.0.0.1:8090；S3完整部署取消数据服务的宿主端口，由Go走内部网络。

Go独立入口为`cmd/datafetch`，接受六位或SH/SZ规范化代码；人工启动数据服务时需要本机配置`FINRUN_DATA_TOKEN`（至少32位随机ASCII），通过环境传给服务与CLI。Go `-owner`参数仅用于受信本地实验归属，不能当作未来HTTP身份认证。

## 实测发现与修复

- 初版push2响应没有预期f13，且容器连接被断开。改为实际核实的CompanySurvey/PageAjax；不是依据mock猜字段，也未反复请求失败host。
- Windows系统代理不会自动进入HTTPX。验证只向子进程传递当前代理，容器将loopback映射host.docker.internal；不改系统设置、不记录代理地址凭据。
- 五粮液2026年4月旧会计更正不应永久阻断6月期末的半年报。早于最新期末的未知期更正保留历史ID；期末当日/之后仍保守停止，明确本期修订也停止。新增通用时间边界案例，无公司代码特判。
- 修复明确提交冲突误取消既有请求、取消诊断未落盘、错误实例被误认退出；ACK只在终态/身份/持久保存通过后发送。
- Windows排他发布在项目临时目录用MoveFileW验证；Linux用不覆盖硬链接并在真实容器实测。已存在对象必须重新校验，冲突/损坏不能覆盖。

所有历史失败记录保留。尚未实现的任务数据库、两用户权限、Agent/DeepSeek、暂停恢复、正式报告与监测按S3～S6推进，未用本阶段测试代替它们的验收。
