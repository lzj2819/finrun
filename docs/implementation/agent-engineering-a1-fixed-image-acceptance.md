# A1：固定镜像与真实容器验收

日期：2026-10-23，Asia/Shanghai。第6步的隔离mock验收与具体发送样例已交付；真实模型语义验收尚未执行，需用户明确批准新载荷与新总预算。

## 实现与修复

增加可重跑脚本 `scripts/check_research_acceptance.py` 和显式启用的 Go `TestResearchV2RealContainerFlow`。脚本不读取用户模型密钥；创建随机命名的临时PG与独立Docker桥接网络，Go Runtime使用合成冻结输入，不派发任何数据来源请求。真实Worker使用独立网络连接本机Go回调和PG，固定工具容器继续network none；并未宣称Worker禁网。

验收运行实际 Go Handler、任务/许可/发送/候选/发布账本、protocol6 Worker、固定工具、LangGraph PostgreSQL saver与只读检查点accessor。合成数据在测试层显式注册，绕过来源获取；因此此项不冒充真实来源→冻结过程验收。真实来源能力沿用历史数据层既有证据。正式服务、数据库、已有报告和监测基准未改。

首次完整容器链定位到真实协议错误：`research_effects` 在读取newline后继续等待EOF，而Go attach按协议保持stdin打开，导致30秒工具超时。已修复为读取一个有界newline frame后立即回应；多JSON对象由Go sandbox的输入解析先拒绝。CLI不再以等待EOF判断后续帧。新增保持stdin打开仍能收到结果的回归测试；不靠延长工具或业务预算绕过问题。

## 最终证据

- 镜像：`sha256:b32f00d26ed0e02663f30275fe51e223fbdf94ac8c4707f0e3d50c5f5b8eb83c`。构建记录 `artifacts/validation/history-agent-image-20261023T032726Z.json`。本地固定base、禁网离线安装、已缓存wheel全量hash锁；镜像源码hash与最终代码匹配。锁hash `8379ea90ad3243f71a0ccd49c4f5c22f3c5f4c6199a3e1e9c802dbe3b709008c` 与此前历史Agent锁一致，依赖没有升级。
- 主机：`artifacts/validation/agent-a1-20261023T032858Z-1534d0/manifest.json`，153项通过，0失败/错误/跳过（含EOF回归）；开发jsonschema合同检查在主机运行。旧v1 Python/公式和A0草案hash保持。
- 固定Linux容器：`artifacts/validation/agent-a1-acceptance-20261023T033023Z-aa8950/manifest.json`，100项运行合同/工具/图/财务测试通过，0失败/错误/跳过。实际版本为LangGraph1.2.15、Pydantic2.14.1、OpenAI3.31.0。生产镜像不含开发jsonschema；3项研究开发schema检查及test_contract_schema的3项明确列为host-only，不安装新生产依赖，也不把它们算成容器通过。
- 同一隔离验收：5个真实容器场景全部通过，父Go测试也通过。CN暂停后以新attempt/context从真实PG检查点恢复，同一冻结hash、总4次mock预留、正式v2报告；HK/USD正常各4次预留和正式v2报告；模拟丢失model_finish回调与取消两个场景各计1次预留、均无报告。三份正式合成报告保存在同一证据目录。用户归属拒绝、JSON/Markdown读取、最终checkpoint done/compatible、正常任务Worker/工具资源清理均实际核验。
- PG cp_worker不能访问app schema中的探针表；迁移角色cp_owner负责创建检查点表，运行角色只持有检查点DML权限。此验收没有复用正式数据库凭证。
- 最终Go全包build/vet/test：`artifacts/validation/agent-a1-go-20261023T033232Z-da46f6/result.json`，三者exit0；普通测试中的PG/Docker依赖跳过单列，真实容器结果以上述独立opt-in命令为准。
- 最终隔离容器与网络均已删除；固定镜像、报告和日志保留。没有构建或部署Runtime服务镜像，没有重启当前网页服务。

容器验收为mock模型，只证明工程控制链。暂停恢复用相同Go控制器进程和真实持久检查点、新Worker/attempt/context；本步未做新版Go控制器进程重启后的额外验收，不用旧控制器重启证据冒充新版通过。没有真实模型质量/假设边界的语义通过结论。

## 保留的中间尝试

首镜像 `history-agent-image-20261023T031641Z.json` 保留。`agent-a1-acceptance-20261023T032130Z-f5deb1` 因生产镜像缺开发jsonschema和测试目录未创建失败；随后明确host-only列表并创建tmpfs目录。`...032317Z-ec82db` 的99项Linux测试通过，但三市场完整工具链因EOF等待超时失败；未知结果/取消两场景已通过。`...032850Z-b646d5` 在临时资源初始化阶段发生未分类命令失败，尚未运行检查；后续补充脱敏诊断并成功重跑，不将该次失败归为已查明原因。早期Go测试代码曾用错RequestPause/Cancel返回值数量，修正后真实验收通过。不存在路径读取、单行JSON文件过量输出、Windows RG路径和测试脚本编码问题均保留到阶段日志；未改业务数据或放宽约束。

## 真实模型审阅与待确认内容

审阅清单：`docs/evidence/agent-a1-live-payload-review-20261023T032817Z-287517.json`。27份具体JSON样例分别覆盖贵州茅台/腾讯控股/Apple冻结数据的Planner、Analyst、Reviewer、Writer正常请求、无效输出修正及审查重做示例。Planner来自实际已有冻结数据，后续示例由本地MockModel生成，清单明确标记；实际后续内容由经程序验证的模型输出决定，仍限这些数据类别。所有样例在本地生成，未发送。

当前8080服务未运行，最初只读API登录尝试连接拒绝，未启动正式服务。最终从已有 `i4-history-mock-20261021T012247Z-88c764` 报告证据选择输入，通过新建的network none/只读卷容器读取原始冻结工件并验证SHA256；HK仅选hk-total-revenue.2映射。没有重新获取财务来源或改写原记录。

拟议目的地仍为 `https://api.deepseek.com/chat/completions`、模型 `deepseek-flash`。拟议本轮最多3个run（每市场1个）、18次总发送预留；每run仍最多6次、600秒活动时间，失败计入额度不退款。模型输出上限4096 tokens、请求上限128KiB，SDK无隐藏重试。此次是独立新批准，不沿用history-live-20261020旧额度。批准后必须建立独立、持久的新scope账本并绑定该次批准证据，不能直接开启旧硬编码的HistoryLiveValidation入口；当前没有启用或派发真实模型runner。

后续双专业子图比较和最终默认接入分别保留在第7/8步。若真实模型暂不获准，本步工程证据可复核，但不能宣称完成真实模型质量验收或以mock结果证明双专业方案收益。
