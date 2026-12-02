# 待批准：具体问题修复后的B/C独立验收 r3

用户要求先修复再批准。本对象已完成离线修复、独立审查、完整mock及导出验证；尚未获新付费批准、无live回执/live scope、真实发送0。此前真实批次0/4及r2构造失败保留；旧r1/r2批准对象由本对象取代，不自动沿用。

| 项目 | 冻结内容 |
| --- | --- |
| pack | artifacts/validation/financial-evidence-bc-corrected-approval-20261103-r3/pack.json |
| canonical SHA256 | 55b92f38c2e346f4981607c0d0cfe337261312ca5af41a3f148b9431fbd6a168 |
| scope | evidence-current-mda-bc-corrected-20261103-r3 |
| 任务 | Apple、Microsoft各B_current_MDA/C_current_MDA，共4个全新验收run |
| 语料与模型 | 原冻结FY2025最新MD&A共同集合、两期已对齐事实及既有同比；deepseek-flash，thinking disabled，公开对应DeepSeek-V4.1-Flash-1017；不扩大来源、定义、节点 |
| 版本 | 候选evidence-bc-offline-candidate.2、独立prompt/adapter/projection v2，基础prompt.4校验保留；新reading.acceptance.3及冻结源hash |
| 修复 | 程序完整三数值模板及严格核验；B实际完整读取/禁止重复取证；无损共享元数据、128token准入余量及发送前失败留证；有限毛利额/率来源歧义必须返修；真实报告与model wire/原文/父稿/审核链绑定，HTML/MD/ZIP同源 |
| 新发送上限 | 13次，单run仍最多6次，补查返修共享；无隐藏请求或自动重试 |
| 新本地费用准入 | USD0.2521857；供应商账户没有硬消费封顶保证 |
| 累计边界 | 过去11次、已确认usage峰价估算USD0.0356991及原未知预留USD0.0121152保留；合计仍最多24次/USD0.30。旧scope不清账、不续跑、不转移余额；不复用历史reading3验收scope |
| 资源 | 每run600活动秒、32工具、8搜索、12读取；每次wire≤512KiB，raw offline输入+128≤24000，实际服务端输入≤24000、输出≤4096、回复≤2MiB |
| 新tokens总上界 | 输入≤312000、输出≤53248，与原授权累计边界一致 |
| 生产 | 无Go/数据库/正式阅读页/监测/部署切换；不核查或声称当前生产健康 |

23项主机测试通过；12份角色重建最大raw23231/+128=23359；最终4个独立子进程mock与四套reading v3导出通过，实际mock最大raw22924/+128=23052；4项合成live-mode来源绑定导出通过，仅离线、0真实API。旧V2保存样例四格式逐字节重建一致。详情及失败记录见 financial-evidence-specific-fixes-20261103.md。

这些不是金融准确率或真实模型可读性证明。来源绑定依赖受信本地账本和冻结工件，不是供应商签名或生产Go权限系统。有限术语检查只抓特定已知歧义，不能保证所有翻译、因果和遗漏正确。离线模板此前比服务端少24tokens，新增128为保守本地策略，不证明模板等价。新13次只够四个基础路径加一次补查/返修，可能提前停止，绝不追加额度或更换模型以补齐分母。

## 批准后执行

批准针对上述hash/scope/额度。模板保持approved=false，获批后另建带本对话明确授权的live回执。先核对冻结代码、依赖、原始文件及先前费用锚点；仅在获批进程内用现有model_settings.load()私下读取凭据，传入子进程DEEPSEEK_API_KEY，不打印或复制私有配置。

```powershell
python scripts/evidence_bc_fixed_runner_v3.py check artifacts/validation/financial-evidence-bc-corrected-approval-20261103-r3 LIVE_RECEIPT
python scripts/evidence_bc_fixed_runner_v3.py run-all artifacts/validation/financial-evidence-bc-corrected-approval-20261103-r3 LIVE_RECEIPT
```

仅reviewed且未取消的run执行export取得bundle，再用新导出器：

```powershell
python scripts/evidence_bc_fixed_runner_v3.py export PACK LIVE_RECEIPT RUN_ID
python scripts/export_evidence_acceptance_reading_v3.py REPORT_BUNDLE NEW_OUTPUT_DIRECTORY
```

HTTP状态、精确wire/原请求/投影/aliases、原始provider回复与usage归档；每次效应前准入并fsync，异常/未知保留预留并停止，不自动重试或新起scope。取消/超时仍由监督进程回收。保留四案例完整分母，只有研究质量与成本证据支持后才准备正式接入。

你要求“修复一下具体的问题，然后再批准”，并在最初约定新付费验收须冻结版本、载荷、独立scope和额度后确认。因此当前只提交修复后的具体对象，不进行付费执行。
