# S6 数据检查与受控版本样本

`check_version` 复用原有公司核验、全量受限公告分页及三表规范化链路。单次最多 32 个公开来源请求、公告总页数最多 8 页；操作总时限仍由数据服务约束为最多 120 秒。没有新增任意 URL、旧报告期或样本序号的公开输入参数。

## 在线结果合同

操作服务外层仍是 `0.2.0`，保留原有异步操作身份、实际退出证明、结果回执和 ACK。仅 `check_version` 的业务 `result` 改为下列 `0.3.0` 包装；`company`、`discover`、`bundle` 不变。

```json
{"schema_version":"0.3.0","availability":"ready","envelope":{"schema_version":"0.2.0","company_metadata":{},"announcement":{},"snapshot":{},"input_hash":"…","effective_hash":"…","evidence":[],"quality":"complete","source_version":{},"raw_responses":[],"request_count":11}}
```

`envelope` 就是本次 `bundle` 会得到的完整原封套，并非第二次取数结果。`quality` 可以是 `complete` 或 `partial`。非核心字段缺失仍可分析，保留空值、明确缺失原因及 `unknown` 信号；这与尚不可分析的等待状态不同。

```json
{"schema_version":"0.3.0","availability":"waiting_data","error_code":"LATEST_DATA_PENDING","company_metadata":{},"announcement":{},"raw_responses":[],"request_count":11}
```

当成功发现最新公告，但当期营业收入或归母净利润尚未收录，返回 `waiting_data`。已发现更正公告、结构化数值无法证明已同步时，返回 `revision_unconfirmed` 和 `REVISION_DATA_UNCONFIRMED`。这两种结果均不含 `envelope`、`snapshot` 或有效数据哈希，不回退到旧期间。更正状态在三表请求之前停止。

只有上述两个既定错误被转换为等待结果。拒绝访问、限流、分页未完成、格式变化、身份或口径不符、预算耗尽及传输失败仍使操作 `failed`，不能显示为“没有更新”。等待结果的操作本身为 `completed`，待真实协程退出后生成回执，必须按原流程持久保存并 ACK。

## 不可变输入与两种哈希

Go 先验证并保存本次 `ready.envelope`，再创建引用同一份冻结财务输入的监测任务。后续 Worker 读取冻结引用，不再查询“最新”。转交给运行时，只将候选 `snapshot_id` 确定性绑定为最终运行 ID，并重新计算该运行的 `input_hash`；原始监测封套仍保持不可变引用，财务数值、证据、有效数据哈希不变。在线模式再次通过 `FreezeOnline` 复核派生封套，样本模式验证并登记派生快照。

既有 `0.2.0 effective_hash` 的算法未改变：忽略快照身份、证据引用及取数时间，保留来源模式、完整公司身份（包括名称）、两期六字段的数值／缺失原因及口径。监测去重额外使用 Go 的投影，去掉公司名称但保留代码、交易所及其他财务内容；两个哈希不可混用。公告身份、报告期与数据有效版本分别记录，`UPDATE_DATE` 单独变化不证明数值版本变化或更正同步。

## 显式样本

固定文件为 `contracts/fixtures/monitor_sample_versions.json`，纯函数构建器为 `finrun_data.monitor_samples.build_monitor_samples()`。该模块不接入 `FinanceProvider`；在线来源失败不会调用它。所有快照均标为 `source_mode=sample`、代码 `000000`、公司名称明确为非真实证券，来源使用 `sample://`。

文件顶层包含 `schema_version=0.1.0`、`fixture_version=monitor-sample.1`、`source_mode`、`code`、固定 `sequence` 名单及 `cases` 对象。Go 通过私有演示配置选择固定名称，公开接口不接受版本序号。名单用于演示选项，不代表披露日历自动推进。

| 名称 | 内容 | 应体现的行为 |
| --- | --- | --- |
| V1 | 2026 半年报，收入 1000、经营现金流 200、负债 400／资产 1000 | 完整初始基准，四条规则均未触发 |
| V2 | 与 V1 同公告、同期间，收入 800、现金流 -20 | 有效数值变化；R-01、R-03 触发 |
| V3 | 新的 2026 三季报，合法 2025 同期比较 | 完整新期间，四条规则均未触发 |
| partial | 与 V3 同期间，当前经营现金流缺失 | 现金流指标与 R-03 为 unknown，不推进完整基准 |
| waiting | 最新核心数值未就绪 | 不创建分析快照 |
| revision | 发现三季报更正，数值同步无法确认 | 不创建分析快照 |
| failure | 显式来源传输失败 | 显示失败，不当作等待或无变化 |

每个 ready 条目含 `availability`、`announcement`、`snapshot`、`quality`、`input_hash`、`effective_hash`。等待条目只有公告身份与错误码；失败条目没有伪造公告或数值。V1/V2 的公告完全一致，专门验证不能仅用公告编号去重。所有金额均为元、合并口径、十进制字符串，比较期均为上年相同累计期间。

在项目根目录显式重新生成固定文件：

```powershell
$env:PYTHONPATH = (Join-Path (Get-Location) 'python')
python -m finrun_data.monitor_samples --output contracts/fixtures/monitor_sample_versions.json
```

## 验证记录

2026-10-15 本机受控测试通过：`test_data_*.py` 共 80 项，其中新增监测 13 项；另原来源封套 schema 验证 1 项通过。覆盖完整 bundle 字节内容不变、等待与来源故障区分、更正不取三表、partial 数值语义、候选身份与有效哈希、公开样本选择拒绝、实际协程取消／退出／回执／ACK、样本文件与构建器一致及四条规则的实际计算结果。这些使用受控上游，不代表真实在线来源可用性。

准备了独立 S6 镜像及 Linux 验证模式：

```powershell
python scripts/build_data_image.py --stage S6
python scripts/check_data_container_tests.py --stage S6 --suite all
```

S6 使用 `finrun-data:s6` 及独立 `s6-*` 证据文件名。原脚本默认仍为 S2，不覆盖已有历史证据。已实际离线构建数据镜像 `sha256:fc5e20cadcd134d6ef0ed7fe484b3682553af8e106cc2bdea527eeb102f6f065`；Linux 非 root、只读、禁网容器内 80 项测试全部执行通过，0 跳过，临时容器清理完成。原始证据为 `artifacts/validation/s6-data-image-20261015T105156Z.json` 和 `artifacts/validation/s6-data-container-tests-all-20261015T105210Z.json`。

之后新增一项容量拒绝回归：满容量时旧操作仍返回原记录；被拒绝的新身份没有记录、墓碑或来源派发；释放旧回执后才允许真正新派发。同一冻结镜像中重跑扩展后的 81 项 Linux 测试全部通过、0 跳过，清理完成，新证据为 `artifacts/validation/s6-data-container-tests-all-20261015T110351Z.json`。原 80 项原始工件保留。

## Agent 保存的比较基准

Go 的冻结 fetch 结果可附加 `monitor_context`。普通运行不传此字段或传空对象，Agent 不增加相应 state 字段。监测 context 仅含 `monitor_id`、`version_id`、`comparison_baseline_report_id` 以及 `baseline_report`；后者严格只含已发布基准报告的 `current_period`、六项 `metrics`、四条 `rules`。非空基准引用必须携带此冻结投影，空引用不得附带未绑定的基准。Agent 验证严格字段、合法标识、日期、十进制字符串与数值形状、有限 UTF-8 JSON 及最多 64 KiB，再复制保存到检查点。

基准投影不会加入当前证据、模型提示词、工具参数或图路由。模型仍只解释当前冻结快照；跨报告信号变化由 Go 确定性计算。普通运行与附带 context 的运行产生相同模型请求。检查点保留 context，暂停后继续不再取数。

报告 metadata 仅允许可选 `monitor_context={monitor_id,version_id,comparison_baseline_report_id}` 三个引用，不能携带完整基准、任意字段或凭据。标识最多 128 字符且只允许协议定义的安全字符；基准可以为 `null` 或空串。Markdown 复现区明确标注“生成时比较基准报告”，并说明规则变化事件由发布时基准另行判定。未附 context 的普通报告行为不变。

保持现有工作流与提示词版本，监测约定单独为 `monitor-analysis-0.1.0`；运行由 Go 固定 S6 镜像内容与分析配置。另修复检查点检查将合法快照身份中的 `.:-` 或 81–128 字符误判为运行身份错误的问题：仅快照标识采用既有 snapshot 协议，运行身份规则不变。实际含点快照的暂停／恢复测试覆盖此兼容修复。

本机新增 context 测试 9 项全部实际执行通过，覆盖安全边界、基准复制、暂停／恢复一次 fetch、持久检查点、普通运行与监测模型请求完全相同、非法 context 在计算与模型前失败。报告校验 15 项通过，含三引用 schema、CLI 二次复核以及生成时基准说明。S6 Agent 独立构建与受控检查命令为 `build_agent_image.py --stage S6`、`check_agent_workflow.py --stage S6`；已离线构建镜像 `sha256:3ea09f3eeb6dec98df90903ed4b58e9b6edbcf979d1917a7f956d4b3b2fb3eac`，Linux 禁网环境 33 项全部执行通过，0 跳过（补齐本机跳过的 PostgreSQL 检查点依赖测试）。证据为 `artifacts/validation/s6-agent-image-20261015T105210Z.json` 和 `artifacts/validation/s6-agent-workflow-20261015T105232Z/manifest.json`。隔离工具中的 `validate_report` 同样需要包含新版报告校验模块，不能继续用拒绝该 metadata 字段的旧镜像。

## 无外部模型的集成演示镜像

`scripts/build_stage6_controlled_agent.py` 从上述 S6 Agent 内容派生独立 `finrun-agent:s6-controlled`，只覆盖 `DeepSeekModel` 的构造、完成、关闭方法。`tests/fixtures/s6_sitecustomize.py` 固定停止补充工具选择，随后逐字复制当前证据中的收入同比、归母净利润同比及资产负债率三个 observation；不构造 SDK、不读取密钥、不延迟、不改图路由。该镜像仅用于受控集成验证，不能计入真实模型或真实来源验收，也不能替换正常 Agent 标签。

已构建内容 `sha256:065777bc4c0c679f1cb63cee35a37940c765d72711db2047f55d67048e7e1883`。独立 Linux 禁网 probe 核查基镜像模块及 overlay 哈希、SDK 未导入、SDK 客户端未创建、配置密钥属性未被访问、两次 double 调用、三条观察通过真实 `validate_claims`，且调用没有人工等待。构建容器从未启动；probe 实际退出、临时资源移除、正常 S6 标签不变。原始证据为 `artifacts/validation/s6-controlled-agent-20261015T105457Z.json`，它只证明受控模型边界，不证明公开来源或真实 DeepSeek 质量。
