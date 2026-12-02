# 待批准：当前MD&A受限对照验收

状态：执行入口和离线验证已准备，**未获付费授权、零真实模型发送**。这是开发集小范围真实验收，不是生产发布或完整50题质量验收。

## 批准对象

| 项目 | 冻结内容 |
| --- | --- |
| scope | `evidence-current-mda-bc-20261102-financial-evidence-executable-approval-20261102-r6` |
| pack | `artifacts/validation/financial-evidence-executable-approval-20261102-r6/pack.json` |
| pack SHA256 | `9de7eff3bb3169e8e62584c4da0a2f066972a1ee14b994d908be5c63cdec97a6` |
| 样本 | Apple、Microsoft；冻结2024/2025两期原文和现有三字段数值 |
| B_current_MDA | 完整读取最新冻结10-K（FY2025）Item7，再生成解释/待核实项 |
| C_current_MDA | 在完全相同的当前Item7块集合中按需检索读取，再生成解释/待核实项 |
| 共同任务 | 两期收入、归母口径利润、经营现金流及既有同比；公司原文解释和无法确认事项；中文、相同Claim合同 |
| 模型 | `deepseek-flash`、关闭thinking；核查日公开对应V4.1-Flash-1017，API使用别名 |
| 运行数/发送数 | 4run，最多24发送；每run最多6，补查与返修共享，无隐藏调用/重试 |
| 每run资源 | 600活动秒、32工具、8物理搜索、12物理读取 |
| 每次模型容量 | 实际wire≤512KiB，官方离线模板输入≤24,000tokens，输出≤4,096tokens，回复≤2MiB |
| token总额度 | 输入最多576,000，输出最多98,304；每次发送前重新准入，不能靠恢复清零 |
| 本地费用额度 | **0.30美元**；按峰时未命中价格理论24发送上限0.2907648美元 |
| 凭据 | 批准后使用本地现有DeepSeek配置，在内存/子进程环境传递；不写入命令、报告或证据 |
| 生产 | 无生产任务、Go/数据库切换、监测或部署操作；不复用任何旧scope/余额 |

原B“两期全部Item7+Item8”仍因容量不足而保留失败，不把本次较窄实验改名冒充原B成功。两组解释语料只限当前MD&A；两期数值仍来自已经与两份真实公告对齐的快照。需要其他章节/附注才能解释的问题应拒答或明确未确认，不追加来源来补齐。

## 已验证的执行条件

四个模拟run均经实际独立子进程完成Planner→Analyst→Reviewer，分别3次模拟发送，共12次；新B一次完整MD&A本地准备、C受限取证。完整读取准备是单独命名的有界本地操作，源对象最多16MiB、占1读取和1总工具；不放宽旧SDK下载或旧read_section接口。完整父块保留边界文字，因此共同语料以批准包allowed块集合为准。

模拟实际请求最大值为Microsoft B Reviewer：23,589离线tokens（该次数字以最终运行measurement为准）；未来真实回复更长或补查更多时仍可能超限，必须在下一次请求前失败停止，不能保证四个run都成功。

四个正常run通过程序数值/原件定位审计及同源阅读导出。27项相关主机测试通过；实际取消、超时、并发、启动前取消、未批准拒绝、终止后不重发均验证。模拟Reviewer通过不等于语义正确率。本次付费目的在于检验真实模型行为、错误、实际发送/tokens/耗时和两种取证方式，不把模型自评当金融准确率。

## 费用与身份限制

价格依据核查日[DeepSeek官方说明](https://api-docs.deepseek.com/quick_start/pricing/)：峰时未命中输入每百万0.30美元、输出1.20美元。程序发送前按更保守的wire字节上界预留费用，已确认回复按usage和峰价估算，不确定请求不退回预留且停止继续发送。接近额度时可能提前停止。

**0.30美元是本地准入额度，不是供应商账户级硬封顶。** 官方v4离线tokenizer与服务端V4.1模板等价尚未独立验证；usage不符合输入/输出额度、费用保守假设或模型标识变化时停止留证。API别名不能证明供应商底层权重不可变；记录实际返回标识，不冒称已固定厂商权重版本。本地账本只适用于受信目录/操作者，不代替生产Go/PostgreSQL权限。

## 批准后如何执行

批准的是上述pack hash和scope，保持原模板`approved=false`。另外生成匹配的live批准回执，记录本对话的明确授权；不修改不可变pack。未批准、回执是mock、hash/版本/依赖不匹配时，程序在读取密钥、创建真实scope或发请求之前拒绝。

```powershell
python scripts/evidence_acceptance_runner.py check artifacts/validation/financial-evidence-executable-approval-20261102-r6 LIVE_APPROVAL_RECEIPT
python scripts/evidence_acceptance_runner.py run-all artifacts/validation/financial-evidence-executable-approval-20261102-r6 LIVE_APPROVAL_RECEIPT
```

执行前仅在获批进程内用既有`model_settings.load()`加载本地配置，传入子进程的`DEEPSEEK_API_KEY`环境；不打印对象/环境，不复制私密配置。上面命令中的回执路径由获批后生成的文件替换。run-all按冻结的四个case顺序执行，保留失败和未尝试分母，重复执行不重发终态run。

取消与导出入口：

```powershell
python scripts/evidence_acceptance_runner.py cancel PACK LIVE_APPROVAL_RECEIPT RUN_ID
python scripts/evidence_acceptance_runner.py export PACK LIVE_APPROVAL_RECEIPT RUN_ID
```

取消/超时由监督进程kill/wait回收；未知请求不自动重试。只有reviewed且未取消的run可导出，live/mocked provenance明确区分。正式Go/数据库/网页接入仍需另按研究质量和成本结果判断。


本草稿被r8替代：当前源码已增加精确wire封存及中断日志终态保护，r6输入hash不再匹配，不得批准或执行旧草稿。唯一提交对象见 financial-evidence-paid-approval-20261102-r8.md。
