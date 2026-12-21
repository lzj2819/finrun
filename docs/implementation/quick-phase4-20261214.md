# 第四阶段　零模型基础速读

2026-12-14　代码与本地回放，待验收。未改变默认深度研究或订阅策略。

## 从公司开始

查公司 → 生成基础速读 → 查看依据。已有速读可以重开，更新会重新取数。历史数据详情也可选择“生成本版基础速读”，使用已选快照，必要时补充分析元数据。显示结果后定位到正文，原始数据和版本选择可展开。普通历史查询原有功能保留。

深度研究会创建独立的模型任务。选择“深度研究此版本”沿用该查询，关注公司后仍可能按既有策略调用模型。基础速读本身不会触发以上两项。零模型仍有数据请求、计算和存储开销。

## 运行边界

- POST /v1/history/queries 新增可选布尔字段 `quick`。例如 `{"request_key":"quick-example-1","market":"CN","code":"601668.SH","quick":true}`。沿用 refresh、version 互斥及所有权校验。普通查看和速读须用不同请求键。
- 任务保留 history_view，模型发送上限为 0，活跃时间上限 5 分钟。速读单独固定 history-check.1.0 工作流与 finrun-quick.1 运行版本。协议 5 只执行 fetch 和 metrics，工具只允许 history_observation，不提供模型凭据。无须新增表或迁移旧报告。
- GET /v1/history/queries/{id} 成功后检查用户工件、证券、快照哈希、模型预算和计算结果。data.quick_status 为 ready 时提供 data.quick，前端继续核对摘要和模型使用量。display_only 表示金融企业或行业未确认。unverified 表示速读依据校验未通过。后两者只显示可核实的原始数据。取数或工具执行失败遵循原任务失败流程。
- GET /v1/history/queries/{id}/export?format=html 可下载独立网页，brief 为 Markdown，brief_bundle 为 ZIP。无可用速读时三种导出返回 409，原有 JSON、CSV 保留。
- 复用第二阶段的指标、选材和证据展示。累计差额只比较同一财年口径、会计准则、起止日、币种、单位的合并经营现金流与合并净利润。同比差值用舍入前数字。缺少可比数据时只展示能证实的事实。未从数字推断经营原因。

## 本地回放结果

| 样本 | 速读结果 |
| --- | --- |
| 中国建筑历史快照 | 前三季度经营现金净流出 453.93 亿元，合并净利润 377.89 亿元，差额 −831.82 亿元。滚动 12 个月经营现金净流入 447.35 亿元。两者期间不同 |
| 贵州茅台历史快照 | 滚动收入同比 −4.04%，归母净利润同比 −8.74%。前三季度现金流覆盖合并净利润 1.260 倍 |
| 港股受控总收入样本 | 收入同比 13.86%，其余数据不足以比较三项增速 |
| 美股受控缺项样本 | 暂无可核实的核心指标，保留缺失原因 |
| 沪深受控金融企业、资格未知各一份 | 两份均不生成分析 |

样稿位于 artifacts/phase4，分别为 cscec、moutai、hk-total-v2 和 us。上述回放均无模型请求，未执行真实在线取数。单独改变中国建筑现金流币种后，跨币种差额被禁止。快照哈希不符时拒绝速读。

## 复验

在项目根目录 PowerShell 中执行。两份历史样本路径为本机可选输入，缺少时可省略对应变量。

```powershell
$env:FINRUN_QUICK_MOUTAI=(Resolve-Path artifacts/validation/cn-analysis-envelope.json).Path
$env:FINRUN_QUICK_SAMPLE=(Resolve-Path artifacts/validation/agent-a1-acceptance-20261203T014754Z-d23262/verified-history-analysis-envelope.json).Path
$env:FINRUN_QUICK_OUTPUT=Join-Path (Get-Location) 'artifacts/phase4'
./scripts/go.ps1 test ./internal/runtimeapp -run TestQuick -count=1 -v
python -B -m unittest discover -s tests/python -p 'test_history*.py'
node scripts/check_company_workspace.cjs artifacts/validation/agent-a1-acceptance-20261203T014754Z-d23262/cashflow-parent-report.json artifacts/phase2/cscec/brief.json artifacts/phase4/cscec.json
```

浏览器脚本需要 Playwright 和 Chromium，可用 FINRUN_PLAYWRIGHT_MODULE 和 FINRUN_CHROMIUM_EXECUTABLE 指定。接口均由脚本拦截。数据库测试需要独立的 FINRUN_TEST_DSN。

## 切换前仍须验证

计划建议三市场各至少 10 份开发样本，另留独立测试集。目前仅上述六份。金额、期间、归属或引证出现错误时停止切换。尚需真实 Docker 任务与在线耗时、失败率、人工阅读正确率、相对深度报告的新增发现及成本比较。第五阶段的原文核查没有在此阶段展开。