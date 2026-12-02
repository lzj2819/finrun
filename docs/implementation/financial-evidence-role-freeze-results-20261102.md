# 章节连接、语义表格与三角色请求冻结

日期2026-11-02。延续用户指定Terra/high构建、主代理独立审查。最新语义候选`financial-evidence-semantic-20261102-r3`；最新角色冻结工件`financial-evidence-role-freeze-20261102-r6`。历史版本及失败均保留。

## 已实施的行为

新增语义表格投影，把重复格网、每格DOM和重复raw_html留在审计对象；模型保留全部块原文、非空或非默认语义单元格、行列坐标、跨度、表头/引用、单位、期间、脚注和unknown。默认td/跨度1/无表头引用等一次定义，例外按行列绑定。空但带跨行列/表头/未知状态的格子不能省略。原始结构与源/索引/投影hash均保存，不以模型投影替代定位权威。

主代理独立解码14,593个语义单元格，与原对象去除locator后逐个比较一致；全部source_text及chunk hash一致。重投影等值与独立解码分开记录，未将同一函数自证当作独立复核或人工双审。

`audit_evidence_sections_and_cells.py`核对四份原件八个Item7/8组。Microsoft2024的17/43个、2025的15/40个重复标题范围逐个首尾相接，可合并为连续物理区间；Apple各一期一个区间。实际区间及章节位置均绑定原文/索引hash。显式continuation逐条检查：范围内、保留完整父块内、或已保留的完整链接文本分别记录。Microsoft2024 Item8两个范围外目标均位于保留父块中，且完整目标文本已保留，因此显式引用闭包通过。

v1审计仅按章节区间判断这两个目标为待补证，保留其结果；v2补充父块/完整链接文本的实际覆盖证据，不删除v1。八组物理连续和显式引用闭包均核清，但不把“未发现显式缺口”称为所有隐含语义/附注关系全部确认。正文不编造页码，不将重复标题分别当作完整章。

## 三角色适配

新增`evidence_role_adapter.py`，Planner、Analyst、Reviewer各自使用闭合回复schema。真实SDK以本地MockTransport发送模拟请求/回复，禁网，无密钥读取，重试0；回复经过SDK对象再严格JSON及对应角色schema验证。截断、工具调用、重复JSON字段、额外字段和错误角色拒绝。数字、事实、引用和期间的业务检查仍由原工作流负责；此适配器不替代它们，也不改变旧报告重建。

`freeze_evidence_role_requests.py`把真实r4模拟轨迹投影后采集，覆盖两公司各Planner、首次Analyst、补查后Analyst及Reviewer。引用目录键完整保留，实际期间/来源范围保留；块内重复ID/hash/邻接定位移入绑定父请求审计。全部物理目录/覆盖行保留，按文档/标题分组、矩阵列定义和locator公共前缀去重，再用可逆字段/字符串字典编码。坐标字节范围是审计元数据，不作为模型财务语义输入；没有删正文或将unread变成已读。模型须按附带规则解码，格式理解能力仍需真实研究验证。

最终实际SDK请求测量：

| 公司/角色 | wire字节 | 官方离线chat模板tokens |
| --- | --- | --- |
| Apple Planner | 27,239 | 8,988 |
| Apple Analyst | 38,185 | 12,489 |
| Apple 补查后Analyst | 44,926 | 15,216 |
| Apple Reviewer | 43,755 | 14,727 |
| Microsoft Planner | 46,060 | 17,008 |
| Microsoft Analyst | 62,031 | 21,844 |
| Microsoft 补查后Analyst | 68,264 | 23,858 |
| Microsoft Reviewer | 65,868 | 22,874 |

八项均在512KiB和24k离线输入上限内。Microsoft余量较小，不能推广为任意补查、三额外问题或返修都能装入；每次新载荷仍须独立准入，超限停止、不截断。实际服务端tokenizer/chat封装等价未证明；本地计数不是实际计费usage。真实模型发送0、实际网络0（本轮仅公开官方资料网页查询），未评研究准确率或中文可读性。

## 具体额度方案

`allowance-proposal.json`已冻结独立scope建议`financial-evidence-development-bc-20261102-role1`，不是创建/批准真实验收账本：

- Apple/Microsoft各B/C，共4run；最多24发送。
- 每run6发送、600活动秒、32工具；物理搜索8/读取12。补查/返修/复审共享额度，没有额外模型节点或隐藏重试。
- 每次输入24,000tokens、输出最多4,096；总输入576,000、总输出98,304tokens。
- 模型沿用deepseek-flash，公开对应版本V4.1-Flash-1017。按核查日[官方峰时未命中价格](https://api-docs.deepseek.com/quick_start/pricing/)每百万输入0.30美元、输出1.20美元计算，理论上限为0.2907648美元，拟申请0.30美元。

价格估算以计费输入确实符合额度为前提；没有供应商级硬消费封顶保证，不能把本地tokenizer当作已证明的精确服务端计费器。价格/别名变更需重新冻结。没有调用搜索/Fetch收费工具。此为具体申请方案，amount_approved=false，旧scope及余额不复用。

当前尚不能提交为“批准即可执行”的完整B/C付费包：固定两期Item7+8的B语义候选仍为Apple944,955字节、Microsoft1,947,157字节，超既有字节门；C三角色八次轨迹通过不能替代B。现有工作流live拒绝门未解除，适配器只提供离线capture，尚非正式真实调用/授权执行入口。未知未来补查的实际载荷不能预言；只冻结生成规则、版本和上限。**因此暂不请求支付批准，不借普通生产任务绕过。**

下一步应为B构造更紧凑的原文/表格语义表示，或事先定义另一个“相关完整章节”对照版本并单列既有B超限；不得直接把MDA-only结果改名当原B成功。然后完成受独立scope约束的真实执行适配与逐发送准入，补齐动态载荷封存，重新准备执行申请。阶段6仍须真实质量/成本支持，未进入Go/PostgreSQL或生产切换。

## 验证与历史保留

本轮18项相关主机测试通过，零失败/错误/跳过（角色4、语义2、既有工作流12），不跨轮累加。第一次运行系统临时目录权限被拒，18项中记录17个环境错误；原日志保留，改为仓库内独立临时目录重跑通过，未修改旧测试或用skip掩盖。八个SDK回复解码hash、请求/wire hash及执行前源码冻结核对通过。未运行Go/PostgreSQL/Docker/生产健康检查。

角色r1—r5容量失败均保留；调整仅发生在开发集元数据表示，未用保留公司调参。所有旧财务定义、生产实现、报告、审批与证据索引保留；本轮只追加实施文档。复现冻结命令需新目录：

```powershell
python scripts/freeze_evidence_role_requests.py NEW_DIRECTORY
python scripts/audit_evidence_sections_and_cells.py NEW_AUDIT_JSON
python -m unittest discover -s tests/python -p test_evidence_role_adapter.py -v
```
