# 在财报中核查利润与现金流背离

专题核查从一份已有正式财报研究出发。它只处理 R-03 已触发的报告，即同一期间的合并净利润为正、经营活动净现金流为负。原报告提供两项确定性财务事实，专题报告记录公司在同期披露中给出的解释、适用范围和未解决问题。

## 阅读与发起

1. 打开现有正式研究。页面会查询专题可用性，检查研究权限、R-03 和已有冻结原文。
2. 在现金流与利润质量章节点击「核查公司披露」。网页将打开独立任务，任务记录关联父报告。重复提交使用请求键避免同一操作重复派发。
3. 阅读两个方面的覆盖状态：公司披露了哪些经营现金流变动因素，这些因素能否解释与同期净利润的背离。结果可能为已回答、部分回答或证据不足。
4. 展开结论所引原文，核对实际报告期、文件、章节、PDF 页码或 HTML 原文定位。JSON、Markdown 和阅读包都可从专题报告下载。

## 准备一个受控案例

选择一份已发布且 R-03 触发的 online 报告。核对市场、标准证券代码、公司、交易所、来源公司标识与触发报告期。选择同公司的该期官方定期报告作为证据。证据包允许一到两份文件。专题只采用与触发期一致的正式披露作为解释证据。保留原文来源、实际报告期、文件与解析内容摘要、章节或页码以及 OCR 状态。受控试运行使用已有且经过核验的原文包。

在父报告页面选择「下载 JSON」，并在官方来源下载同一期披露原件。核对原件的公司、报告期和网页地址，再用下列本地命令处理已下载的文件。命令通过父报告 JSON 自动取得注册文件名和同期财务事实，检查 R-03、口径及报告期。命令中的 `${...}` 为需填写的 PowerShell 变量，`${filingPeriod}` 使用原件标示的 `YYYY-MM-DD`，输出目录须事先存在。

处理 PDF 时填写原件页码范围，最多选 40 页。扫描件按需添加 `--ocr`，本机需安装原有 PDF/OCR 依赖。

```powershell
python scripts/prepare_report_investigation_evidence.py --report "${parentReportJson}" `
  --pdf "${localPdf}" --page-start 8 --page-end 30 `
  --official-url "${officialFilingUrl}" --filing-period "${filingPeriod}" --output-dir "${trustedEvidenceDir}"
```

处理 SEC HTML 时使用从 SEC 官方下载的原件。

```powershell
python scripts/prepare_report_investigation_evidence.py --report "${parentReportJson}" `
  --sec-html "${localSecHtml}" --official-url "${officialFilingUrl}" `
  --filing-period "${filingPeriod}" --output-dir "${trustedEvidenceDir}"
```

两种准备方式均只读取本地文件，保留父报告的样例或在线来源标记。已有 `investigation-live-input.1` 冻结包也可沿用以下适配命令，`${parentSnapshotHash}` 取正式研究报告 JSON 中的 `input_hash`。

```powershell
python scripts/adapt_investigation_canary_input.py "${verifiedInput}" `
  --market "${market}" --code "${code}" --company "${company}" `
  --exchange "${exchange}" --source-company-id "${sourceCompanyId}" `
  --output (Join-Path "${trustedEvidenceDir}" "${market}-${code}-${reportPeriod}-${parentSnapshotHash}.json")
```

注册文件名为 `MARKET-CODE-YYYY-MM-DD-<parent_snapshot_hash>.json`。同一报告期的数据修订会改变快照标识，复用之前的原文时需要重新确认对应关系。在专门用于验收的 mock 环境启用专题。已有验收部署使用以下命令，`${runtimeImage}` 和 `${workerImage}` 分别指向包含专项核查的本机镜像。新建验收部署时用 `start`，同时传入数据、Worker、Runtime 镜像 ID 和可用端口，详见[环境准备](../SETUP.md)。

```powershell
python scripts/history_services.py status
python scripts/history_services.py restart --model-mode mock --runtime-image "${runtimeImage}" --worker-image "${workerImage}" `
  --investigation-evidence-dir "${trustedEvidenceDir}"
```

服务脚本将证据目录只读挂载到 `/run/finrun/investigation-evidence`，并设置 `FINRUN_INVESTIGATION_EVIDENCE_DIR` 和 `FINRUN_INVESTIGATION_ENABLED=1`。服务端从父报告绑定触发期的两项财务事实，并冻结已匹配的原文包。每次专题最多预留 5 次模型发送，累计活动预算为 900 秒。

### 启用 A 股公告准备

验收环境可额外指定 `--investigation-preparation-dir "${preparationDir}"`。队列目录、证据登记目录和缓存目录分别创建，队列与登记目录不得互相嵌套。运行受信的宿主 Python Worker 后，满足条件的 A 股主报告会显示「准备官方公告」。一次启动可服务多份报告。Worker 从父报告已经冻结的巨潮公告记录核对证券、报告期和版本，通过后才取得原文，准备最多 40 页。长报告保留首页附近的说明，并在有界的原生文字扫描中定位合并报表或现金流补充资料，保留实际选页的原页码。相同版本可复用已校验的缓存。更正待确认、错期、发行人不符和原文不可用在页面分别显示。网址、文件与报告期均由已绑定资料决定。

```powershell
python scripts/prepare_cninfo_investigation_queue.py --queue-dir "${preparationDir}" `
  --cache-dir "${filingCacheDir}" --output-dir "${trustedEvidenceDir}" --watch
```

Worker 使用宿主 PDF 解析依赖。只处理一批现有任务可用 `--once`。自动准备仅覆盖受支持的 A 股巨潮 PDF，港股与 SEC HTML 继续使用原有受信登记流程。查询显示的已准备页、实读页和正式引用页各自独立。

可用性与提交均使用 `/v1/runs/{id}/investigations`，沿用应用会话和写入保护。`GET` 查询可用性及相应版本的已有任务。`POST /v1/runs/{id}/investigations/prepare` 只接受空 JSON 对象，创建可复用的公告准备任务。可用时 `POST /v1/runs/{id}/investigations` 接受 `question_id` 和 `request_key`，`question_id` 固定为 `cashflow_r03`，响应含专题 `run_id` 和 `created`。

| 原因 | 含义 |
| --- | --- |
| `investigation_disabled` | 本次部署未启用专题 |
| `parent_not_eligible` | 当前记录未满足正式报告或版本条件 |
| `r03_not_triggered` | 原报告的同期财务事实未触发 R-03 |
| `evidence_unavailable` | 受信目录没有该公司当期的证据包 |
| `evidence_incompatible` | 文件存在，身份、期间或证据合同校验未通过 |
| `runtime_not_ready` | 运行依赖暂不可用 |

专题开关默认关闭。用 mock 模式核对页面、链接和任务状态后，可在确认任务均已结束时关闭验收入口。

```powershell
python scripts/history_services.py status
python scripts/history_services.py restart --disable-investigation
```

真实模型验证另行确定公司、原文包和发送预算。

## 可复现评测

在仓库根目录执行以下命令。这项评测读取固定合成案例，经过与正式流程共用的财报解析、检索、节点校验和候选报告生成函数。程序使用预先写明的模型形状回复和审查决定，运行时的外部请求为零。

```powershell
python scripts/evaluate_cashflow_investigation.py
```

| 固定案例 | 预期结果 |
| --- | --- |
| CN，两段原生 PDF 文字分别提供现金流变化和与利润背离的依据 | 已回答，两个方面均保留页码与引文 |
| HK，可信 PDF 只解释现金流变化，另有不足以支持归因的低置信 OCR | 部分回答，低置信块留在覆盖统计并排除于实读集合 |
| US，HTML 披露付款时间对现金流的影响 | 部分回答，保留可定位的 HTML 原文和引文 |
| US，HTML 明确没有给出完整对账和应收账款归因 | 按预先标注的拒绝结果保留未解决，反证进入实读集合 |
| CN，原文只涵盖上年同期 | 准入拒绝，模型形状回复数为零 |

评测核对来源解析、OCR 排除、实际实读、审查结果投影、报告结构、源引文和报告摘要。真实模型发现正确率、拒答质量、依赖 Docker/PostgreSQL 的完整运行路径和浏览器交互应分别记录。比较补查价值时，一条新增证据须进入已审查的最终结论。

本地安装 Playwright 和 Chromium 后，可运行 Mock 接口的浏览器检验。Node 默认加载 `playwright`，可用 `FINRUN_PLAYWRIGHT_MODULE` 指定本地模块路径。将 Chrome 用作浏览器时可用 `FINRUN_CHROMIUM_EXECUTABLE` 指定其可执行文件。检查覆盖桌面和窄屏的提交、部分回答、证据抽屉、返回主报告，以及缺原文和未触发 R-03 的展示。截图和日志保存到 `artifacts/validation/`。

```powershell
node scripts/check_cashflow_investigation_browser.cjs
```
