# 待批准：四份冻结真实草稿的独立 Reviewer 复核

## 批准对象

仅复核已有四份真实 Analyst 草稿经程序重编译后的候选，每份最多一次原有 Reviewer 调用。不重跑 Planner / Analyst，不自动返修，不接入生产。

- 操作版本：`recompiled-draft-review.1`。
- 独立 scope：`evidence-recompiled-draft-review-20261103-r1`。
- 冻结目录：`artifacts/validation/recompiled-review-paid-approval-20261103-r1`。
- pack SHA256：`cbcb527088c87bd7fc5ac6de081094a38a3c295ee7d277212b22130e84d8db35`。
- 238 个输入/代码/证据文件 hash，依赖版本一并绑定。
- 新发送上限：**4 次**；本地费用准入额度：**USD 0.12**。
- 已有累计：19 次 / USD 0.0798366（含旧未知预留 USD 0.0121152）；加本操作最多为 **23 次 / USD 0.1998366**。原累计 24 次 / USD 0.30 不增加。

费用按冻结的输入峰价 USD 0.30 / 百万 tokens、输出 USD 1.20 / 百万 tokens 做保守预留与 usage 结算。它是本地准入边界，不是供应商账户硬封顶或已核实账单。模型标识或费用前提不能确认时保留预留、停止后续准入，不退回未知额度。执行前复核官方价格；若发生变化停止并重新准备对象，不自行改包。

## 四份精确请求

| 案例 | wire 字节 | 离线输入 tokens | 另留 tokens | 原文块出现 | 表格语义格子 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Apple B_current_MDA | 59,606 | 17,837 | 128 | 113 | 372 |
| Apple C_current_MDA | 26,953 | 7,404 | 128 | 21 | 33 |
| Microsoft B_current_MDA | 94,239 | 23,576 | 128 | 219 | 336 |
| Microsoft C_current_MDA | 25,229 | 6,622 | 128 | 15 | 0 |

每次输入上限 24,000 tokens、输出上限 4,096 tokens、wire 上限 524,288 字节，分别检查，不截断。Microsoft B 加预留为 23,704，仍在上限内；服务器 tokenizer 与离线计数严格等价尚未证明。原 r1 超限载荷保留；最终期间元数据共享可以独立解包，正文、表头、单位、脚注、未确认标记和期间上下文逐字段相等。

输入仍是最新冻结 FY2025 Item 7 的 B 全文 / C 实际读取语料和原有两期数值，不是原始两期 Item 7/8 全文实验。来源标题的补充证明来自同一冻结文档，由离线编译取得，不能称作原 Analyst 已读。四份模型原始回复与旧失败终态不改。

## 执行约束

每案继承旧两次发送、实际活动秒、工具/搜索/读取消耗；新增一次后最多三发送，仍受原六发送 / 六百活动秒和既有工具预算约束。本操作无新数据取数，无新增模型角色。一般风险上下文与未来预期说明完整发送 Reviewer，审核是否被错误排除；数值、来源、期间及 unknown 由程序绑定，定性正文不改写。

Reviewer 返回 pass 仍须覆盖所有保留声明，无遗漏、矛盾、过度因果或术语门禁问题；返修记为 `stopped_review`，不发起额外调用。供应商失败、错模型、未知收费、日志未提交尾部、取消和超时保持证据，独立终态不自动重启。旧预留和失败不清账。worker 完成或终止后回收；重复执行已终结批次只读取原结果。

批准后新建匹配此 hash / scope / USD 0.12 的 `live-approval-receipt.json`，原 `receipt-template.json` 继续保持未批准。执行入口为：

```powershell
python -X utf8 scripts/recompiled_review_runner_v1.py run-all artifacts/validation/recompiled-review-paid-approval-20261103-r1 artifacts/validation/recompiled-review-paid-approval-20261103-r1/live-approval-receipt.json
```

密钥仅由已批准进程从私有环境读取，不写入命令、请求工件或文档。脚本 `verify` 和 `authorize` 在准入前核对包、文件、依赖、旧累计账本与批准回执；缺少回执不能发送。本轮尚无 live 批准回执或此 scope 的真实目录。

## 已验证和未验证

独立 exact-wire 解码核对四个请求，共 368 次块出现和 741 个语义格子；原文 hash、声明及上下文引用展开相等。最终冻结包四个真实独立子进程的 **模拟 Reviewer** 均完成，父稿绑定、继承账本和回收检查通过。重复批次未改变五个 scope/case 日志锚点；未签 live 回执被拒绝。

另五项主机生命周期测试通过：返修终态、错模型保留未知预留、发送前取消不调用、真实睡眠子进程超时回收、scope 日志不可读时独立终态。前序测试的 TEMP 权限失败、fixture 账本字段遗漏及过窄异常名称断言均记录；它们不计作成功。此前八项来源编译回归通过，四原件 / 334 独立 DOM 见证以及保留解释的 32 个引用期间另有审计。

模拟 Reviewer 是预设协议回复，不能当成研究质量、真实复核或金融准确率。此操作也不能把旧 r3 的 **0/4** 改成通过，不能冒称同版本完整 B/C 端到端通过。即使四次复核通过，仍需核对实际解释、重要遗漏和成本，再决定阶段 5 是否支持后续工作。正式阅读合同、Go、数据库和生产页面接入尚未进行；不套用旧 reading.acceptance.3 的完整执行链证明。

详细设计见 `docs/implementation/financial-evidence-recompiled-review-design-20261103.md`；旧真实结果见 `financial-evidence-r3-paid-results-20261103.md`；模拟及重复执行独立审计在冻结目录旁的 `independent-mock-audit.json`、`duplicate-run-audit.json`，与包和执行记录一起进入独立证据索引。
