# 腾讯 3.2 / reading5 真实端到端验收

日期：2026-11-15  
证据：`artifacts/validation/tencent-live-acceptance-20261115/`

## 执行范围

通过网页实际使用的同源API提交HK 00700真实研究。首次本机Docker Desktop停止，提交尚未发生；恢复引擎、PostgreSQL、数据服务和Runtime后，使用同一幂等证据目录完成一次run，没有重复提交。

- run：`h_b1df58ce1da38d761c72efa3f9fd51e0`
- 状态：succeeded
- 实际报告期：2026-06-30
- 模型：live / deepseek-flash
- 发送预留：4 / 7
- prompt：`research-nodes.3.2`
- reading：`research-reading.5.0`
- 导出：report.json、report.md、包含6张SVG的reading-bundle.zip

## 历史数值问题

旧3.1/reading3报告把TTM经营现金流3058.48亿元、TTM合并净利润2414.01亿元与累计差额366.92亿元混用。旧不可变报告没有修改，历史警告继续存在。

新报告：

- 没有再次出现包含上述三项数值的旧TTM错误组合。
- 正确写出：`2026-01-01至2026-06-30累计经营净现金流高于合并净利润；差额为366.92亿元人民币，现金流利润覆盖率为1.313倍。`
- 累计期间与TTM分开陈述；独立重算TTM差额为64,447,000,000元，即644.47亿元。
- 本次Interpreter没有选择展示TTM差额，因此报告未出现644.47，这不构成失败；验收不要求为了覆盖旧错误而额外增加一个关系。

初次验收脚本错误地把合法累计说明中的TTM提示也匹配为错误，并强制要求出现644.47，产生 `result-initial-gate.json` 和 `numeric-check-initial.json`。已修正为只拒绝旧的三值错误组合，同时要求累计差额期间正确。复跑只读取同一run，最终 `numeric_check_passed=true`，没有新增发送。

## 端到端结论

真实来源、Go Runtime、生产Agent、正式发布、详情API、Markdown和ZIP均完成。报告来源记录包含eastmoney_hk及公共API地址，证据状态完整；unknown仍保留，不表示零。

这完成了新版生产链的一次真实验收，但不等于调查Agent已经接入，也不等于全部公司/场景已验证。
