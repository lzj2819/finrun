# S1：固定财务工具与共享协议记录

日期：2026-10-14。范围：[实现方案](../IMPLEMENTATION_PLAN.md)的S1；需求依据为[PRD 5.4–5.5](../PRD.md)。

2026-10-15更新：实际工具基线采用Python3.12.13固定镜像，正常金融工具闭环及七项受控Docker实验已通过，见[Docker验收](docker-validation.md)。下方3.11语法检查与初版本机结果保留为历史过程，不代表3.11镜像已运行。

## 本阶段已经实现

`python/finrun_tools`是仅依赖Python标准库的固定工具。入口为`python -m finrun_tools financial_metrics`。它不取数、不访问模型、不读取密钥；输入由可信上游冻结后传入。本阶段没有补充工具、真实数据服务、Agent、检查点或正式报告发布的假成功占位。

已实现六项指标、四条项目演示关注规则、缺失原因、同比绝对变化、归母利润盈亏转换、证据引用和`complete/partial`计算结果质量标识。这里的计算质量仅说明固定指标输入是否足够，不能推导整个研究任务已经成功，更不能代替真实模型验收。

代码与契约：

| 文件 | 职责 |
| --- | --- |
| `python/finrun_tools/protocol.py` | 严格输入类型、重复字段/JSON数字拒绝、快照hash、身份字段 |
| `python/finrun_tools/metrics.py` | Decimal指标、规则、适用性与证据台账 |
| `python/finrun_tools/__main__.py` | 1MiB有界UTF8单行输入、唯一JSON输出、stderr错误分类 |
| `contracts/schemas/snapshot.schema.json` | 最小归一化快照；字段有限且禁止额外字段 |
| `contracts/schemas/tool-request.schema.json` | 固定工具请求 |
| `contracts/schemas/tool-response.schema.json` | 互斥的成功/错误响应 |
| `contracts/fixtures/tool_metrics_sample.json` | 合成样例请求，非真实证券、非在线取数证据 |
| `contracts/fixtures/snapshot_hash_vectors.json` | 跨语言规范JSON字节/hash验证向量 |
| `tests/python/test_financial_metrics.py` | 金融口径与真实子进程协议测试 |
| `tests/python/test_contract_schema.py` | 可选开发依赖的共享Schema一致性测试 |

## 已确定的协议

请求为`schema_version / tool_name / call_id / input_hash / snapshot`，版本`0.1.0`，仅允许`financial_metrics`。`input_hash`为64位小写十六进制SHA-256，不带前缀。

Snapshot有`company`、`current`、`previous`、`snapshot_id`、`source_mode`。来源模式只允许`sample/online`。工具不验证网络取数过程；这个字段只是上游声明，必须由未来Go冻结服务和原始来源工件证明。样例股票代码为`000000`，名称明确标识合成非金融公司，不能通过真实公司校验，也不能用于在线验收。

每期有报告起止日期/类型、币种、金额单位、合并归属、累计口径和六个字段。金额均为有限十进制字符串；缺失为`null + missing_reason`，不填零。六字段严格区分`parent_net_profit`与`net_profit`。`total_assets/total_liabilities`是报告期末存量，收入/利润/现金流是该期累计流量。证据中的`period`是报告期身份；存量字段的`period_basis=point_in_time`仅使用`period.end`作为时点。

当前期币种/单位/合并/累计归属或报告期间无法确认、当前营收/归母利润缺失，直接失败。比较期属性未知、不为上年同一累计期或比较值缺失，受影响指标返回`unknown`，其他本期比率仍可计算。上年基数为零/负、分母不为正时为`not_applicable`并保留可比绝对变化；这种数学不适用本身不把数据质量改成partial。规则缺少适用数据时为`unknown`，不能视为未触发或信号解除。

比值以32位小数、half-even舍入传输，并声明精度。规则用原金额Decimal交叉乘法比较阈值，不使用舍入后的比例。这防止真实比例略小于70%但显示舍入为70%时错误触发。输入每个金额最多100字符，计算上下文512位足以覆盖本合同有界数值的精确减法与阈值乘法。

成功响应回显完整身份，`status=ok`且只有`result`；错误为`status=error`且只有`error{code,message}`，退出码2（协议/数据错误）或3（内部错误）。无法验证请求身份时回显`unknown`，任何错误响应都不能作为可信工具结果或正式报告。Go应校验成功响应身份/hash完全匹配，不能只依赖退出码0。

stdin按一个newline结束的UTF8 JSON帧读取，最大1MiB，不等EOF；stdout直接写UTF8 bytes，保障Windows旧编码环境也一致。一旦读取首帧即执行，不把后续帧当成新的调用。stderr只写错误分类、不回显输入。执行者需同时消费输出，不能等进程退出后才读取小容量pipe。

## Hash约束与后续验证

规范化版本`finrun-json-0.1`不是通用RFC8785/JCS。Snapshot只能有合同规定的ASCII键、字符串和null，金额不能是JSON number。按键排序、无空白、UTF8、非ASCII字符直接编码，JSON控制字符按标准转义；U+2028/U+2029保持实际UTF8字节，拒绝未配对surrogate。对应Python设置为`sort_keys=True/ensure_ascii=False/separators=(',', ':')/allow_nan=False`。

Go默认`json.Marshal`会转义HTML和U+2028/U+2029，因此不应直接用它声称实现此规范。S1传递原始请求并由Python重新规范化Snapshot验hash；根层压缩JSON空白不改变hash。S2冻结服务正式计算hash前，必须与共享向量逐字节和逐hash比较，覆盖中文、HTML字符、引号、反斜线、换行和U+2028/U+2029。未经该验证不能记录“跨语言hash已验证”。

当前最小快照尚未定义公告版本、原响应工件清单、逐来源取得时间、行业字典版本与修订绑定状态。S2引入完整来源快照时需要显式扩展/升级Schema，禁止把这些需求当成已经完成；新增字段必须经过源码/真实报告核对，而非猜测字段语义。

## 实际验证与过程

本机Python为3.14；工具源码限定Python3.11兼容的标准库接口。执行`python -m unittest discover -s tests/python -v`，26项标准库测试通过，另有2项共享Schema检查在本机已有`jsonschema/referencing`开发包时通过。本阶段未安装第三方包，工具镜像不需要这些开发包；没有它们时2项检查明确skip。

实际测试覆盖六公式和四阈值、归母与合并利润不同、利润翻负/翻正、零与负基数、缺失非核心/核心字段、当前口径拒绝、不同累计比较期、舍入阈值两侧、JSON浮点/NaN/Infinity/重复键/未知字段、hash篡改、UTF8中文/emoji、1MiB上限和单帧无需EOF。3份JSON Schema自检以及样例请求、真实CLI成功/错误响应均匹配合同。

第一次“无需EOF”测试采用等待子进程后读stdout，在Windows小容量匿名pipe上阻塞；修正测试为并发排空输出后通过，确认是验证程序的等待方式问题。该发现同步给Go沙箱实现者，要求边执行边读取输出。

Python3.11容器执行、Go→Docker→Python联调与沙箱禁网/资源限额由根阶段记录实际结果，此文件的本机测试不替代它们。真实公告/三表来源、字段人工核对、DeepSeek工具调用、恢复和正式报告仍需后续阶段验收。本阶段没有调用模型Key，也没有把合成样例记为真实联网成果。

## 2026-10-15：独立隔离探针准备

新增`python/finrun_probe`，用于单独测试镜像，不注册到生产工具白名单。生产镜像需只打包`finrun_tools`；测试镜像才包含两个包。入口固定为`python -m finrun_probe policy|timeout|output_limit|memory_limit|tmp_limit`，不接受用户脚本、命令、URL、路径或资源参数。每种模式先读取同一有界ToolRequest并验证hash；policy/tmp_limit回显请求身份，但其`result`是实验结构，不是生产指标报告Schema。

policy实际观察非root UID、root挂载只读及固定写入的EROFS、仅loopback/无默认路由以及固定`1.1.1.1:443`的0.5秒连接失败、两处tmpfs含shm总容量不超过64MiB、敏感名称环境变量及两个固定Docker socket路径不存在。读取cgroup CPU quota、memory.max、pids.max并分别标为`configuration_observation`；没有把配置读取当成CPU节流、OOM或PID耗尽的负载验证。环境检查只证明固定敏感变量名称不在环境中，不能证明任意无语义名称中绝不存在秘密。

所有负载模式先经过上述policy前置检查。timeout固定最多sleep30秒，交给Go的2秒deadline验证；output_limit只输出最多2MiB固定ASCII块，交给Go的1MiB收集器验证；memory_limit最多640MiB逐页触碰、循环上限8秒，只有外部Inspect的`OOMKilled`能证明相应OOM结果；tmp_limit只向`/tmp`与`/dev/shm`的两个固定文件写入，合计上限72MiB/8秒，真正返回ENOSPC才报告对应断言通过，并清理文件。没有有效容器前置条件时拒绝负载。

准备阶段实际通过Python3.11语法解析，以及Windows宿主上五种模式全部拒绝、未开始任何负载的检查。此记录不宣称真实容器的资源限制已通过；Docker执行的原始观察、退出码、OOMKilled、超时/超量错误和清理证据由独立Go集成实验记录。

### 后续补充：CPU/PID实际负载和进程限制观察

固定模式扩展为七种，新增`cpu_limit`与`pids_limit`。policy同时读取当前进程`CapEff/CapPrm/CapBnd`全部为零、`NoNewPrivs=1`、`Seccomp=2`，作为三个独立配置观察断言；这些只证明当前进程设置，不宣称完整攻击面或所有系统调用行为已经验证。七模式均先经过更新后的12项policy前置检查。

CPU固定fork四个实际worker，共享4秒截止，读取cgroup v2 `cpu.stat`的`usage_usec/nr_throttled/throttled_usec`前后值并计算增量。只有四个worker正常退出且回收、throttling实际计数与时长增加、实际wall为3–6秒且CPU usage/wall处于配置配额的0.5–1.2倍时，才把`cpu_limit_enforcement`标为已断言且通过；同时记录真实启动数、退出数和剩余数。若宿主竞争或缺少计数导致证据不足，则不报告验证通过。父进程等待有上限，剩余worker只按本次fork所得PID终止并回收。

PID固定最多尝试80次fork，启动过程最多3秒，每个child最多sleep4秒。只有实际fork出现`EAGAIN`并且`pids.events:max`相对开始时增加，才证明本次cgroup PID限制被触发。finally只对自己创建的children发SIGTERM、有限轮询wait，必要时SIGKILL再有限轮询；记录spawned/reaped/remaining，全部回收才通过完整断言。没有无限fork、任意负载参数或外部命令执行入口。

补充开发检查实际通过Python3.11语法解析和Windows宿主七模式安全拒绝。新增CPU/PID工作负载及更新后的七case结果必须由独立Go runner实跑并保存原始证据，不能以本段实现说明代替验收。
