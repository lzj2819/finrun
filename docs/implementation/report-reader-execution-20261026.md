# 读者投影2.0执行记录

日期：2026-10-26（Asia/Shanghai）。执行范围为离线mock实现、主机编译与局部隔离网页验收。用户指定主代理审查和调度、唯一实施子代理完成实现；无额外子代理。

## 基线与版本决定

开始前读取AGENTS、报告设计/交接/最新状态、旧2.8离线结果及ADR0012、0015、0016。新版已获主代理设计审查通过。基线为 `artifacts/validation/report-reader-20261026-015311Z/baseline.json`；原文件副本位于其backup_root指向的隐藏.cache目录，未向Go可遍历目录放置.go副本。旧证据不覆盖。

采用ADR0018方案：新reading2.0只改变读者投影，旧reading1.0构建/导出仍可精确使用；父报告不增加顶层字段，原hash定义不变。reporting新候选默认2.0；旧fixture构造显式使用1.0，新的预览和测试显式使用2.0。

## 首轮实现与返修

初轮新增reader对象、独立UI/下载路由、移动图、Go导出版本路由。旧17项阅读、8项实际workflow及初轮新9项通过，Go全包构建/vet/test通过，记录 `artifacts/validation/report-b28-go-20261026T020135Z-fb9262/result.json`。初轮三市场预览在preview-final，截图在验证根目录；保留不冒称最终版本。

主代理提出返修：总结不能是“本节列示”，现金流先滚动后累计，减少重复合并利润，读者reason/图题去技术术语，账本必须包括历史图点和边，补有效编译方向边界、统一Markdown转义。已逐项修复。新账本含opening/text/chart_point/chart_edge；9种R1和3种R2通过真实工具/catalog/compiler/明确mock Reviewer路径生成；另加负值/零/极小金额及分母非正的完整编译样例。直接修改facts的旧测试明确只算synthetic格式单测。

final-r2、final-r2b均保留。首个Go对Python实际MD/ZIP对照发现三市场MD为Windows CRLF而内容对象/ZIP为LF。final-r2b保留失败样例，失败复现日志为failed-crosslanguage-r2b.log。预览导出改为显式LF，final-r2c三市场MD/ZIP及Go重建逐字节通过。CLI新2.0派生MD也显式LF；旧1.0默认合同不变。

初始一次辅助Python脚本未指定UTF-8读源码报UnicodeDecodeError，发生于任何写入之前，补显式UTF-8后继续；一次只读调查使用utf8-sig拼写报LookupError，改为utf-8-sig。这些不是功能验收通过。Playwright首次file协议受工具阻止，之后只用127.0.0.1隔离静态预览；初轮favicon404保留，最终data图标消除。

## 构建、测试与实际阅读检查

最终命令和结果由 `scripts/check_report_reader.py` 记录到checks-final/result.json：Python针对阅读相关全部40项通过；Go build/vet/test通过（216 pass测试事件、115 skip事件；115包含旧依赖/opt-in检查及未设目录时的新跨语言检查），随后显式设置FINRUN_READER_FIXTURES对三市场实际Python导出执行Go复核通过。Runtime独立Windows二进制构建成功；source-only包附文件hash，明确不是镜像。

新15项读者测试覆盖完整证据/账本、schema/重建/跨父稿及篡改、默认ZIP、unknown/未分析、原币、负值零极小值、9种R1/3种R2、无R1不新增组合、外部公司名转义和图点边。旧17项维持旧阅读合同；8项实际workflow含受控模型、程序审查信封、修正、暂停恢复、未知结果等，不是供应商真实质量。

最终浏览器使用实际应用JS的final-r2c/index.html：三市场1280/390六项通过；逐段/图选项与reader对象一致、每份3主题/2图、无pre/table/details技术DOM、无横向溢出/页面异常/模型API调用/外部请求。三份Markdown用本地MarkdownIt实际渲染并打开，图像全部解码、四个章节正确、无技术块；篡改opening被拒。独立运行记录点击后才创建、返回后技术DOM为零及旧1.0兼容由初轮浏览器检查确认。最终CN手机图与US手机图已目检，标题、刻度和段落可读；未进行读者计时。

主代理独立目检final-r2c/CN-390.png，复核三份实际文案和browser-final.json。主代理补充Playwright独立context检查在执行代码前遇到Browser already in use（mcp-chrome-bd8d2b2），未完成；未杀浏览器或覆盖现有会话，不计作新通过。已有实施代理六页面和三MD检查及主代理截图目检分别记录。

主代理另只读比较final-r2c与原reports-final-format：三市场input_hash/history_input_hash/company/periods/rules/presentation/tool_results/evidence和analyst facts/statements/coverage逐项相等；每份单独MD字节=ZIP内report.md，ZIP只有两个SVG与report.md，无JSON。主代理独立复核旧44工件hash全部不变。

## Docker环境与未完成项

`python scripts/build_agent_image.py --stage HISTORY`因Docker Linux named pipe不存在失败，证据 `artifacts/validation/history-agent-image-20261026T020234Z.json`。无镜像构建成功、无新容器/网络创建。

只读确认Desktop入口存在、没有Docker进程；history_services创建命令未设restart，但compose.runtime有unless-stopped，daemon离线无法确认现存实际restart policy及队列。主代理决定本轮不启动引擎，避免自动恢复真实模型生产服务。固定Linux、新镜像、隔离PG/Go-Worker端到端本轮未执行，不引用旧通过代替。现行服务/生产配置/2.7默认与2.8 live硬门禁未操作。


收尾：仅按本轮唯一目录和18928/18929命令行核实并停止两个自有静态预览Python进程，剩余0；未动其他浏览器/服务。清理证据artifacts/validation/report-reader-20261026-015311Z/preview-cleanup.json。最终HTML为离线文件，重新预览可显式启动本地静态服务器，不需要生产服务。


### 2026-10-26 收尾：Linux无jsonschema依赖的测试分组修正

主代理最终发现新增schema+核心重建复合测试无条件导入jsonschema，而固定Agent依赖锁未安装它。已拆为test_reader2_schema_matches_actual_tree与test_rebuild_binds_full_parent，仅前者按既有host_only_development_checks排除；核心父稿/篡改拒绝测试继续留在Linux reading组，未整体跳过安全测试。只修改tests/python/test_research_reader_v2.py和scripts/check_research_acceptance.py，无Go/财务生产代码变更。

新增专项schema-test-final/result.json及reader2-host.log：reader2主机16项通过，AST静态核对schema为host-only、核心重建仍在Linux组且其余15项没有jsonschema导入。阅读相关库存从40拆分为41项；本次只重跑16项，未变的旧25项沿用checks-final/result.json已记录结果，不声称本次重跑41项。未启动Docker、未重跑Go、未增加依赖或改变Linux验证未完成的状态。

原40项记录、原3e820c索引、原source-only包及其hash保持；源包只含应用Python/提示词/合同，不含本次改动的测试和验收脚本，所以不重打。新的最终补充索引为docs/evidence/report-reader-delivery-20261026-final.json，引用原索引并记录两个文件最新hash及追加文档hash。此前旧44报告/工件与财务源码保护不变。
