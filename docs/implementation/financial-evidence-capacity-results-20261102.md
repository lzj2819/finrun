# 紧凑证据与供应商请求容量实测

2026-11-02。依据用户四步授权继续实施。Terra/high完成紧凑格式首版；主代理独立解码、真实SDK本地传输测量及审查。旧工作流、SDK权限、财务定义和生产代码未修改。

## 本轮交付

`compact_evidence_stage5.py`以字段字典和重复字符串字典保存证据，附模型可读的解码规则，原始结构另存。四份完整证据均由独立解码器逐对象对比原r7候选相等，包括全文、表格全部格子和跨度、定位、表头、单位、期间、脚注和unknown。无截断，也没有删除不利证据。主代理未用构建器的unpack完成审计。可逆性不等于模型理解；尚未证明模型可读性或研究质量改善。

`measure_evidence_provider_request.py`用已安装的真实OpenAI SDK与httpx.MockTransport捕获发送体，模拟key，不读取配置/真实密钥，重试为0；唯一HTTP请求由内存transport直接响应，零模型网络调用。候选加中文系统指令、完整回复合同、JSON响应格式和非思考参数，max_output_tokens=4096。实际wire仅作为Analyst候选，不是整个新工作流的正式适配器；Planner/补查/返修尚需统一绑定。当前脚本没有live执行入口。

使用DeepSeek官方文档所链接的`deepseek_v4_tokenizer.zip`（1,911,504字节，SHA256 `e7310d1dafe0a86d8a5629fe78a7c763760f651db9b8682718a1781dcd6fe495`）。仅读取JSON数据，不执行包内Python或trust_remote_code；用本地tokenizers及沙箱模板渲染计数，关闭truncation/padding。所有SDK/计数库版本和tokenizer文件hash记入measurement.json。

官方[用量说明](https://api-docs.deepseek.com/quick_start/token_usage/)提供离线tokenizer并说明实际用量以API返回为准；[模型说明](https://api-docs.deepseek.com/quick_start/pricing/)在核对时将deepseek-flash对应V4.1-Flash-1017。下载包名称仍是v4，配置model_max_length仍写16384，与官网模型上下文1M不同。该配置值不拿来覆盖项目24k输入门限，也不据此假定官方包与当前服务端chat封装完全等价；server_tokenizer_equivalence_verified=false。价格/模型资料可能变，付费冻结前需重新核查，不用旧发布记录代替当前资料。

## 实测结果

| 候选 | SDK wire字节 | 官方数据离线chat模板tokens | 512KiB字节门 | 24k离线输入门 |
| --- | --- | --- | --- | --- |
| Apple B | 2,592,226 | 1,030,563 | 超限 | 超限 |
| Apple C | 55,457 | 20,073 | 范围内 | 范围内 |
| Microsoft B | 8,368,273 | 3,397,590 | 超限 | 超限 |
| Microsoft C | 59,602 | 21,138 | 范围内 | 范围内 |

旧Apple C同一测量方式为76,663字节/27,031离线tokens，说明字节范围内不意味着token范围内。本轮测量包含实际SDK字段/系统指令/合同；仍不保证供应商最终计费tokens精确一致。压缩后的C计数低于输入门限，但不能冒称完成真实模型容量验收或已获付费授权。

B使用两期全部检出Item7/8物理范围，表格结构与定位大量重复仍占空间；固定范围未因结果改成少量段落。两臂用同一格式，但不能将该全Item8候选的超限推断为所有“相关完整章节”方案不可行或C更优。改成预先定义的相关完整章节/紧凑表格语义表示需要新版本留证；不能修改现有失败输入。

## 四步状态

1. 已完成本轮无损重复元数据压缩与四份独立展开核对；模型读取这种字典格式的准确性尚未证明。
2. 已核对SDK实际序列化字节和官方数据离线tokens。章节物理范围完整保留；逻辑章节完整性没有证明，尤其Microsoft重复页眉及continuation。严格对照准备度继续false。
3. 尚不能冻结批准即执行的付费包。B超限、逻辑章节边界、官方tokenizer与服务端等价、工作流live适配/权限和动态补查载荷绑定均未完成。四个Analyst候选/源码/依赖/hash已可审阅；不是全部未来实际请求，也不将模拟回复当未来响应。暂不请求额度批准。既有单run6发送/600活动秒/32总工具/8搜索/12读取保持，旧scope不复用。
4. 未进入Go/PostgreSQL/正式阅读页或生产切换，需质量/成本支持后实施。没有生产操作或即时健康检查。

下一实施重点：在开发语料中明确完整章节连接规则与无法证明的缺口；将单元格定位/格网从模型语义输入分离为审计字典，在不丢表头/单位/脚注关系的前提下减少冗余；冻结同模型三角色的请求适配和动态载荷规则，再形成具体独立scope及可执行额度申请。不能把上述工程检查或模型自评当作金融准确率。

## 验证、失败和复现

本轮11项主机测试通过，零失败/错误/跳过（compact2+准备工具6+旧入口3），不与历史90或前轮9相加。四份实际SDK请求捕获和独立证据/共同任务/wire内容/hash核对通过。完整模型回复为本地模拟，未评语义。工件为`financial-evidence-stage5-compact-20261102-r1`和`financial-evidence-provider-capacity-20261102-r1`。

联网只用于公开官方文档和一次成功的官方数据包下载：web-access CDP前置检查未连接，改用公开静态页面；web工具首次取ZIP超时，默认shell联网WinError10013失败，随后同一公开URL的受限下载获环境审批后成功。无账号/浏览器交互、无密钥/付费请求。下载设置20MiB/40秒上限，包内源码只阅读未执行。失败原因保留在本记录，不追认为成功。

复现（OUTPUT必须不存在）：

```powershell
python scripts/compact_evidence_stage5.py OUTPUT
python scripts/measure_evidence_provider_request.py OUTPUT/AAPL/C_candidate.json NEW_MEASUREMENT_DIRECTORY
python -m unittest discover -s tests/python -p test_compact_evidence_stage5.py -v
```

独立审计固定路径为`scripts/audit_evidence_compact_delivery.py`，输出独占创建，已存在的independent-audit.json禁止覆盖。当前数据只用于开发公司，不执行保留公司检索或调整其答案。
