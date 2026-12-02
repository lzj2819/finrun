# 待补充确认：冻结复核请求的外发目的地和内容

## 此次只补充数据外发授权

用户已经批准原复核包的次数和预算。执行命令在进程创建前被自动审批拒绝；尚未运行密钥加载器或执行器，没有新模型请求或新增费用预留。没有换工具、改路径或重新发送来绕过拒绝。

自动审批的具体理由：可信用户内容批准了复核次数和预算，但未明确授权将草稿与证据披露给该具体外部目的地。需要用户明确确认下列目的地和内容；包、请求、版本及预算保持原样，不需要重新批准一套不同方案。

## 固定外发对象

- 接收方：**DeepSeek API**。
- 目的地：**`https://api.deepseek.com/chat/completions`**，HTTPS POST，不跟随重定向。
- 用途：使用 `deepseek-flash` 逐份复核四个冻结候选。实际模型标识须在已冻结允许集内。
- 外发内容：Apple / Microsoft 的公开 SEC 年报原文及表格、现有程序财务数值和公式结果、四份衍生中文研究草稿、研究问题、引用及来源期间元数据、一般风险和未来预期说明、复核指令及 JSON 输出合同。
- 含义：DeepSeek 将接收这些原文和研究草稿正文。草稿在本地尚未通过研究验收，不能作为正式研究报告使用。
- 认证：仅获准进程读取私有 API key，通过认证头使用；不把密钥写入请求正文、日志、批准文档或证据工件。

## 完全不变的载荷与额度

| 请求 | 固定 wire 字节 | 离线输入 tokens |
| --- | ---: | ---: |
| Apple B_current_MDA | 59,606 | 17,837 |
| Apple C_current_MDA | 26,953 | 7,404 |
| Microsoft B_current_MDA | 94,239 | 23,576 |
| Microsoft C_current_MDA | 25,229 | 6,622 |

每请求另外预留 128 输入 tokens。仍最多新增 **4 次发送 / USD 0.12**，累计最多 **23 次 / USD 0.1998366**（含旧未知预留）；不增加原 24 次 / USD 0.30 边界，不重跑 Planner / Analyst，不自动返修或重试，不操作生产。

原 pack SHA256：`cbcb527088c87bd7fc5ac6de081094a38a3c295ee7d277212b22130e84d8db35`。

独立 scope：`evidence-recompiled-draft-review-20261103-r1`。四个精确请求和各自 hash 仍在 `artifacts/validation/recompiled-review-preparation-20261103-r3` 的同名 JSON 中，`wire_hex` 是待发送正文的精确字节；已有阅读检查件在 `artifacts/validation/financial-evidence-bc-r3-live-20261103-r1/candidate-content.md`。

可以明确回复：**“同意将四个冻结请求中的年报原文、数值、草稿和引用元数据发送至 DeepSeek API（api.deepseek.com/chat/completions），最多4次、USD0.12。”**

## 本地核查记录

`artifacts/validation/recompiled-review-live-20261103-r1/execution-blocked.json` 保存执行前拒绝及请求字段摘要，`no-dispatch-audit.json` 独立确认 live scope 尚不存在、238 个冻结文件 hash 匹配、四个父案日志头和失败终态未改。没有独立网络抓包；零新增调用的判断还依据执行工具在 CreateProcess 前明确拒绝，子进程未创建。

原预算批准回执已保留，不更改未批准模板和冻结包。后续补充披露授权另存回执；未取得前不读取私有密钥或执行模型调用。
