# 读者报告2.0离线交付结果

2026-10-26。读者正文已接入程序生成、网页、Markdown与默认带图ZIP。开篇结论→收入与利润→现金流→负债与流动性→阅读说明；章节总结直接呈现获准关键信息，最多两图就近。完整证据、覆盖、来源与省略账本留后台。2.7财务源码/提示词/合同、旧报告及旧索引不回写；旧reading1.0导出合同保持。

实际新候选三市场样例：`artifacts/validation/report-reader-20261026-015311Z/final-r2c/index.html`，同目录有CN/HK/US-report.md、*-reading.zip、实际Markdown渲染页及桌面/390px截图。均明确mock，使用旧冻结在线来源，非真实模型验收、非部署。Markdown分别604/641/643字符，包含语法/图片路径；不是纯中文词数。约600–1000为软目标，没有硬截断或凑字。3–5分钟阅读目标未计时。

验证通过：阅读相关Python40项；Go build/vet/test；三市场真实Python产物由Go逐字节重建Markdown并核对ZIP每个文件；Runtime Windows二进制；六个应用桌面/手机页面、三份Markdown实际渲染、篡改拒绝；旧2.7冻结34文件与旧44工件hash保持。主代理独立复核财务对象/原子事实/覆盖不变、MD和ZIP内容一致并目检手机图。主代理额外浏览器context检查受“Browser already in use”阻断，未执行，不计通过。

主机最终记录：`artifacts/validation/report-reader-20261026-015311Z/checks-final/result.json`。Go全量为216 pass、115 skip测试事件；其中跨语言检查先因未设置目录明确skip，再以显式目录专项通过，其他依赖/opt-in跳过不称真实PG通过。二进制为checks-final/finrun-runtime-reader2.exe，源码包agent-source-only.zip及manifest明确不是成功镜像。

Docker镜像构建失败证据020234Z保留。因Docker关闭且存在unless-stopped配置，主代理决定不启动引擎；新镜像、固定Linux和隔离PG本轮未完成。未部署、未改生产配置、未重启现行服务、未调用真实模型或新财务来源，未消费新旧live额度。旧2.8 live硬门禁继续默认false。

执行/失败/返修细节见 `report-reader-execution-20261026.md`，版本决定见ADR0018。最终hash与证据索引见 `docs/evidence/report-reader-delivery-20261026.json`。初轮preview-final和CRLF失败final-r2b保留，最终以final-r2c为准。


### 2026-10-26 收尾：Linux无jsonschema依赖的测试分组修正

主代理最终发现新增schema+核心重建复合测试无条件导入jsonschema，而固定Agent依赖锁未安装它。已拆为test_reader2_schema_matches_actual_tree与test_rebuild_binds_full_parent，仅前者按既有host_only_development_checks排除；核心父稿/篡改拒绝测试继续留在Linux reading组，未整体跳过安全测试。只修改tests/python/test_research_reader_v2.py和scripts/check_research_acceptance.py，无Go/财务生产代码变更。

新增专项schema-test-final/result.json及reader2-host.log：reader2主机16项通过，AST静态核对schema为host-only、核心重建仍在Linux组且其余15项没有jsonschema导入。阅读相关库存从40拆分为41项；本次只重跑16项，未变的旧25项沿用checks-final/result.json已记录结果，不声称本次重跑41项。未启动Docker、未重跑Go、未增加依赖或改变Linux验证未完成的状态。

原40项记录、原3e820c索引、原source-only包及其hash保持；源包只含应用Python/提示词/合同，不含本次改动的测试和验收脚本，所以不重打。新的最终补充索引为docs/evidence/report-reader-delivery-20261026-final.json，引用原索引并记录两个文件最新hash及追加文档hash。此前旧44报告/工件与财务源码保护不变。
