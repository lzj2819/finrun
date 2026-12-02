# 待批准：B/C输出绑定与容量修正后的独立真实验收

上一冻结批次4run全部结束、0通过；失败原件、审批、请求、账本与报告保留，不在原批次改提示词重跑。本对象是独立修正版本，尚无live授权回执或live scope，真实发送0。

| 项目 | 冻结内容 |
| --- | --- |
| pack | artifacts/validation/financial-evidence-bc-corrected-approval-20261103-r1/pack.json |
| canonical SHA256 | 358166fce7b047660688819303ef04a64945aa9a04cfed454fad627d03c9e902 |
| scope | evidence-current-mda-bc-corrected-20261103-r1 |
| 任务 | Apple、Microsoft各B_current_MDA和C_current_MDA，共4个新run |
| 模型/语料 | 原deepseek-flash、thinking disabled；相同当前冻结FY2025 Item7语料，两期程序事实与既有公式；不扩大来源和定义 |
| 改动 | 数字占位符精确语法/公司解释定性表达/毛利额与率译名；B告知完整语料已读取并拒绝非空初始取证；表格重复元数据共享，逐项无损还原 |
| 版本 | pack中的candidate_version及独立adapter/prompt/projection/workflow源hash，旧合同和旧实现保留 |
| 新次数上限 | 最多13新增发送，每run仍最多6；无隐藏请求、自动重试、增加节点 |
| 新本地费用准入 | USD0.2521857；不是供应商账户硬消费封顶 |
| 累计边界 | 前两轮及本轮共11发送；已确认usage峰价估算USD0.0356991、原未知预留USD0.0121152。新scope加已有记录合计仍不超过24发送/USD0.30，不新增一笔USD0.30。旧scope终态与未知预留不改，也不转移或清空旧账本余额 |
| 其他资源 | 每run600活动秒、32工具、8搜索、12读取；每次512KiB wire、24000离线输入、4096输出、2MiB回复；补查返修共享预算 |
| 总token上界 | 新输入312000、新输出53248；与此前已确认用量和未知请求的保守额度合计仍在原授权范围内 |
| 生产 | 不操作Go/数据库/生产任务、监测、部署或服务切换 |

## 已有可核查验证

三个真实失败回复回归仍按UNBOUND_NUMBER拒绝；正确占位符测试声明通过原程序校验。B非空初始取证在正常/恢复路径均拒绝，原数值、期间、因果和引用守卫未放宽。共享表格默认值可重建完整原投影，主代理另外独立解码Apple六张、Microsoft十二张表的完整投影对象相等，不删正文、表头、单位和脚注。

12份动态角色离线重建均低于门限，最大Microsoft B Reviewer23005tokens；Microsoft B使用真实Planner问题和旧检索快照的保守重建，非真实模型流程。四个独立子进程完整mock均reviewed，各3次模拟发送，最大22673tokens；四个同源mock HTML/Markdown/ZIP导出与阅读Schema通过。13次mock预留后第14次拒绝；未签署live模板在读取凭据、创建scope前拒绝。

这些结果不是金融准确率，也不证明真实模型理解新表示。7条左右的fixture只验证问题引用覆盖，不代表已实质回答所有问题。此前24083tokens和UNSUPPORTED_PERIOD测试失败继续保留。

## 执行与停止规则

批准对象是本pack hash/scope/13发送/USD0.2521857。获批后另建live回执，引用本次明确授权；原模板保持approved=false。先verify全部文件/依赖和历史账本，再在获批进程用本地model_settings.load()私下读取凭据、只在内存/子进程环境传递DEEPSEEK_API_KEY。固定原模型，不打印密钥、不复制私有配置。

```powershell
python scripts/evidence_bc_corrected_runner.py check artifacts/validation/financial-evidence-bc-corrected-approval-20261103-r1 LIVE_RECEIPT
python scripts/evidence_bc_corrected_runner.py run-all artifacts/validation/financial-evidence-bc-corrected-approval-20261103-r1 LIVE_RECEIPT
```

独立scope的13发送只够四个三发送基础路径加一次补查或返修，不保证四run完成；达到发送/时间/工具/容量/费用边界立即停止并保留分母。供应商用量缺失则保留未知预留并停止后续发送，绝不清账或另起scope自动补跑。服务端此前输入比离线多24tokens，模板等价仍未证明，实际usage超额度仍停止；不把离线余量当成真实容量保证。

仅reviewed且未取消的run可用export命令导出；模型Reviewer自评不作为独立金融真值。完成后需独立核查数字、期间、原文支持、因果强度、遗漏与成本，结果支持后才准备正式接入。

由于提示词和请求表示已经变化，按照用户最初“新的付费模型验收必须先冻结版本、载荷、独立scope及具体额度，准备成可审阅对象后再确认执行”的要求，本修正版在再次明确批准之前不发送真实模型请求。

本轮失败报告：docs/implementation/financial-evidence-bc-live-results-20261103.md。完整mock及导出：artifacts/validation/financial-evidence-bc-corrected-review-20261103-r1。容量/回归证据：artifacts/validation/continuation-candidate-offline-20261103-r1。
