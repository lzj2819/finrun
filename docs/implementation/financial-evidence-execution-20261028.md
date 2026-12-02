# 原文研究执行记录（追加）

## 阶段0/1：独立底座（进行中）

阶段0候选和50题已冻结为[草案](financial-evidence-phase0-20261028.md)，无人工答案或原文标注；不宣称完成质量门。SEC submissions 元数据独立探针及首次网络失败见 [来源审计](financial-evidence-source-audit-20261028.md)。Apple/Microsoft 2024/2025期间依据该探针，尚需四份原文验证。

本机SDK适配：现有 `edgartools` 5.62.0 文件存在；直接导入探针挂起并被中断，未证明SDK可用于安全受限采集。其源码入口可见通过 submissions URL 取JSON，但旧隔离SDK明确禁止Archives与历史分页；新增独立 `sec_documents`，不改旧限制。SEC 官方访问规则要求可联系的 User-Agent，公布每秒10请求上限，独立客户端采取每秒至多4次；见 [SEC Accessing EDGAR Data](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data)。

新增独立CLI：`python -m finrun_data.sec_documents --cik <CIK> --period <YYYY-MM-DD> --period <YYYY-MM-DD> --output <directory>`，需在Python模块路径中包含 `python`，身份复用本机现有 `sec_user_agent` 私有配置，不出现在命令参数或日志中。只查询单份近期 submissions，严格按两个精确期间筛10-K；同期间多版本/10-K/A、缺失及不合规HTML名均失败，不查询历史分页，不根据财务事实推测URL。目标与来源host/path固定，拒绝重定向；403/429锁定客户端；最多12请求、两目标、单文件20MiB/总40MiB，元数据另限4MiB；CLI子进程有120秒硬监督。原始索引和文档哈希及工件分离，缓存需要校验。失败以独立attempt记录；硬超时的在途请求记录无法回收时标记 `worker_terminated`，不声称请求详情完整。阶段1严格验收仍依赖真实文档身份、期间、版本和重放的人工复核。

离线验证：首轮3项中缓存测试因Windows沙箱的系统Temp拒绝写入失败；改用仓库可写临时目录后3项通过。后续新增拒绝/限额用例，共4项通过；不代表真实网络、真实SEC HTML、恶意慢流或质量评测通过。未改生产、旧协议和监测；未调用付费模型。后续测试结果追加在下方，不覆盖先前失败。

追加：六项离线测试通过，涵盖受控403/429锁定、失败字节计数、URL边界、版本选择、缓存篡改及模拟子进程超时落盘。超时测试以mock触发，不等于真实慢流实验；正式CLI的硬监督由 `subprocess.run(timeout=120)` 实现，进程内 `acquire()` 不能单独提供该硬保证。

再追加：新增实际产生的manifest与草案schema的正反例检查，七项离线专项通过、无跳过。最新修改后重新执行 `python -m unittest discover -s tests/python -p 'test_sec_documents.py' -v`；没有运行完整Python或Go套件，也不声称本轮真实下载通过。

真实来源首轮 AAPL 在 submissions HTTP 200 后失败 `DEADLINE_UNAVAILABLE`，未开始HTML下载：urllib接收完正文自动关闭fp，但下一次循环仍设置socket超时。原失败 `artifacts/validation/financial-evidence-development-20261028T071322Z/` 保留。新增模拟响应关闭的回归先失败，随后修正为识别完整响应关闭并仍校验Content-Length；修正后八项离线专项通过。需重新进行真实来源验证，离线回归不能代替。

阶段1复验：`artifacts/validation/financial-evidence-development-20261028T073040Z/` 已取得 Apple 和 Microsoft 各两份真实HTML及索引、manifest、请求记录；独立 `independent-document-audit-r2.json` 核对四份原始hash、manifest schema、原submissions记录及HTML DEI公司/类型/报告期通过。审计r1将英文展示日期与ISO直接比较产生假失败，保留后显式日期解析重新核验r2通过。此为自动化身份和版本核对，不是人工双审或研究质量验收。新增 `samples.source-verified.1.json` 绑定四份manifest及其hash和审计；阶段0原始草案不覆盖，其他三家公司与全部人工答案仍待核验。

阶段1扩展：另外三家公司六份公告实际取得并通过独立DEI/来源核验，五家公司均经既有非金融分类规则检查；完整十份原文身份、期间、哈希和拆分以 `docs/evaluation/financial-evidence-20261028/document-corpus.v1.json` 为准。此前 `samples.source-acquired.2.json` 保留当时“审核待完成”状态，不回写历史。保留集Amazon/Costco原文只冻结，不用于解析调参。

## 阶段2/3：离线实验（未完成验收）

独立 `sec_evidence.py` 保留原文hash、版本、解码后字符偏移和本解析器DOM路径；`parent_locator` 是原DOM父节点路径而非证据块父ID。未执行HTML；排除脚本、样式、`ix:hidden`，尚未完整识别CSS隐藏内容或所有HTML隐含闭合。未覆盖的直系混合文本/脚注、章节识别与结构化数据对齐均不应视为已完成；数值默认 `unaligned`。

没有对保留集调参：Apple/Microsoft四份r5索引和NVIDIA两份r1索引，合计六份开发公告；十份原件只是冻结语料。Apple/Microsoft 4306块和NVIDIA 2404块均通过证据块草案schema；各文档各抽1个标题、段落、表格共18个解析器自重放匹配，不能替代独立DOM/语义验收。四份286表及NVIDIA134表原HTML切片全精确；全部420表因复杂布局或缺显式表头标 `partial`。表格候选表头、前邻单位和表外脚注候选仅提供上下文，关联均 `unverified`，不猜单元格、年份或单位。

初次解析夹具因HTMLParser自身 `offset` 属性与方法重名失败，修正后专项通过；旧r1—r4索引及失败记录不覆盖。`sec_evidence_search.py` 为离线关键词BM25实验，版本experimental.3；有每实例8搜索/12读取/32调用限制和供共享账本注入的回调，但单独实例不证明全run财务工具共享预算。记录查询、完整排名、读取、章节逐块覆盖和未读表；读取按实际JSON字节计数，超限失败不截断。索引需要可信外部提供的冻结内容hash，单纯重新计算不提供真实性。

独立预先冻结的8条source-first片段并非人工双审或50题金标：最初严格空白比较候选及上下文均7/8，唯一目标实际排名第1，差在 `App Store ®` 与 `App Store®`；保留原记录并在注册标记前空白归一化的敏感性复验中8/8。两者都是开发诊断，不是Recall@5、质量验收或泛化证据。正式评测定义已修正为每题必需片段召回的宏平均并另报完整集合@5；人工标准答案尚未完成。

## 阶段4/5：独立离线原型（未发布、未评质量）

`evidence_research_experimental.py` 只接注入的模型和工具回调，开放主张、最多3研究问题、补查及返修、程序绑定审查父稿hash，计6发送/600活动秒/32工具；未知模型回复不重发，恢复要求冻结输入hash、checkpoint证明及外部最低账本。请求字节和调用方提供的token计数分开；mock计数不证明真实容量。不得将未对齐事实标成公告数值；数字占位符与引用的机械校验不能证明语义正确。当前 `validated` 只是调用方声明，必须接入可信既有事实/计算来源及持久权威账本后才有实际可信保障；实验代码没有生产worker或发布适配，注入测试也不能证明模型抗注入。

`comparison-protocol.draft.json` 固定A共同数值题、B完整章节、C按需证据及公平配对原则；准备脚本已实现受审核金标、B/C配对前提下的可复算检索Recall@5与complete-set计数，其他质量/成本指标仍需人工核查和单独实现。实际50题的人工标准答案、双审及真实模型结果不存在，因此实际状态仍为 `not_evaluated`；合成测试的数值不是实际质量证据。无人工金标、真实模型或付费预算时不编造质量数字；阶段6正式接入保持未实施。主机离线专项 `test_sec_*.py` 18项通过；研究原型后续审查修正及比较脚本分别9项和2项通过，另真实索引schema核验通过；未运行完整项目回归或真实模型。

阶段4独立审查后的修正：补查通过离线搜索适配器按实际搜索/上下文读取共同计数，只有与冻结catalog一致的已读块可登记供分析和审查；事实、计算和证据的支持期约束声明期间，未知范围不得包含数值引用。回调方、catalog及支持期仍需可信来源：目前没有从真实SEC原文映射可信财务快照。数值文本规则可拦一部分未绑定数字，不保证识别所有中文数值或语义错误。600秒仅回调返回时检查，属于软时限，不能阻止卡住的回调；正式运行须有可终止的独立监督。角色回复的实验schema及正反例已增加，语义正确和抗注入仍须独立验收。

### 追加：阶段2真实数值对齐实验

旧 `sdk_acquire`/worker 未改动：两家公司分别取得companyfacts；来源与请求证据 `financial-evidence-existing-sdk-20261028T074722Z`、`...T074859Z`。新增独立 `sec_fact_alignment.py`，只用已有 `US_TAGS`：核对CIK、accession、10-K、披露日期、真实起止、USD、无维度context、白名单format/scale/sign和inline数值，绑定两来源hash、原row及原文XPath；有冲突/不支持时标unknown或unaligned。row的fy不作为比较数所属年度。四份公告中三字段各自当期和比较期共24项得到程序级精确匹配，2024年比较值跨两份同公司公告一致；Apple及Microsoft的 `ProfitLoss` 缺失，`net_profit` 未知，绝不把 `NetIncomeLoss` 改映射为它。其余字段默认未知，未建立全部指标的时点数据库。

保留实验 `aapl-alignment.json`、`msft-alignment.json`，使用已有 `history_metrics.Engine` 计算三项同比，不新增公式；四项离线测试覆盖实际期间与row.fy不一致、错公司/accession/披露日、维度、格式、数值冲突和原文篡改。此为程序对齐，并非独立财务语义或人工双审。Apple `apple-evidence-demo.md` 仅为程序数值和source-first公司披露引用组成的中文演示候选，非模型报告、非正式发布，利润与现金流方向的原因保持待查。此前“尚无真实映射”记录反映当时状态，现仅上述窄范围完成实验，不能推及其它字段或全部阶段2验收。

追加独立审查：年度长度改为既有口径330—380天；同context/tag/unit存在不支持的inline格式或冲突值时拒绝对齐；跨公告同期间比较核对tag、起止、单位和值。源record字节数/hash和corpus指纹已绑定。新结果 `aapl-alignment-v3.json` / `msft-alignment-v3.json` 及 `apple-evidence-demo-v3.md` 与旧轮并存；对齐六项测试通过。`independent-numeric-audit.json` 独立重放24条旧轮对齐行、70个inline位置和6个同比结果；新轮更严格，仍须独立针对新轮复核。Engine的verified计划来自实验适配器而非Go既有权威验证，不能等同生产快照。

阶段4继续补充：数值引用各自的实际期间必须包含在主张期间，不能靠另一条证据填补错期；审核要求返修后若父稿hash未变化则立即停止，不消耗复审发送。新专项11项通过。Planner仍缺基础覆盖及结构化问题验收，测试替身与调用方声明不能证明真实模型语义正确；阶段4未通过质量门。

演示v5以 `apple-evidence-reading-v5.json` 为实验阅读对象生成 `apple-evidence-demo-v5.md`；三项指标的日期、原文片段ID、数值和两条披露转述/DOM与JSON一致。服务销售与税率解释保留各自适用范围和抵消因素，现金流变化不猜原因。最终专项复跑：SEC采集/解析/检索/对齐24项，实验研究/比较13项，既有历史指标7项，均通过、零skip；这些不是全仓、真实模型或生产验收。下一门仍包括：更完整的表格/脚注与来源对齐、人工金标及双审、Planner基础覆盖及完整角色合同、硬600秒监督与可信tokenizer、权威持久预算和Go/权限隔离接入；质量评测通过前阶段6未实施。

后续阶段4离线增量：Planner现生成程序强制的收入/归母净利润/经营现金流三个基础问题及可用、部分或未知覆盖，模型最多追加三个结构化问题（ID、标题、期间、事实引用、目标章节、完成标准），非法引用/期间拒绝；不使用旧option_id。`evidence_offline_supervisor.py` 单步运行注入的模拟模型及可选本地检索，子进程前写pending和发送预留，父进程按不超过600秒的真实墙钟时限结束并等待子进程，未知回复阻止自动重发；本地日志不是跨进程/用户的生产权威账本。请求在独立输入目录更换或账本篡改时不能提供生产级防重放；工具中途强杀时准确计数仍取决于已落盘日志，标记不确定。调用方仍需可信持久预算、隔离、真实tokenizer及实际模型验收。

监督器两项专项通过，其中真实mock子进程进入10秒sleep后被2秒墙钟终止并wait，记录单次发送预留及unknown；同请求同目录不能再运行。实际AAPL实验事实和来源片段的离线载荷分别保存正常单步和此真实超时工件 `financial-evidence-offline-supervisor-20261028-r1/`；零外部模型或网络调用。研究状态机12项通过（含结构化额外问题、无证据基础项未知、非法期和基础ID冲突）。演示v6将“unrecognized tax benefits”译为“未确认税收利益”，旧v5不覆盖。完整角色合同、真实来源的人工金标复核及真实模型质量门仍未完成，阶段6不实施。

再次审查修正并冻结：主张增加 `question_refs`，程序拒绝未知问题或遗漏任何基础/附加问题，构建逐题覆盖账并传审查者；明确待核实且无数值引用时可使用冻结文档期。ID覆盖仅证明格式，不证明回答语义正确。监督器正常完成也用父进程实测时间累计预算，达到600秒不标成功；不把子进程启动和预处理时间漏计。最终状态机14项、监督器2项通过；r2真实实验载荷保留正常单步及mock sleep实测硬终止两个工件，单次预留与unknown记录完整，零付费模型。旧r1留存。本机硬监督不替代生产多租户账本、强杀工具调用期间的完整结算或真实tokenizer；人工金标、正式角色语义和质量验收仍待完成。
