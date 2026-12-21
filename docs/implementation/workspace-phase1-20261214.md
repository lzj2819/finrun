# 工作台第一阶段 · 2026-12-14

本阶段处理服务状态、研究列表和报告阅读。当时完成源码与独立验证，后续部署见[第五阶段验收](phase5-acceptance-20261215.md)。

## 入口与兼容

1. [状态命令](../SETUP.md)访问配置中的本机 /healthz，分别报告 HTTP、运行时及执行后端状态。仅检查运行时对外报告的健康情况，不主动请求模型和财务来源。
2. 研究列表的每条记录可带可选的 `summary` 对象，含 `company_name`、`period_end`、`model_mode`、`investigation`。先按部署、用户、管线查询，再为缓存缺失的成功记录批量核对已发布 JSON 引用。按不可变摘要键缓存最多 512 条展示信息，不保存整份报告。首次访问仍有本机工件读取成本，规模化延迟未测。无摘要、旧报告或不可用工件保留代码与任务状态，不用创建时间替代报告期。
3. 多市场工作台按路由独立刷新列表和详情。报告页保留返回入口，导出统一放在菜单中，正文依据与指标依据都走证据抽屉。报告详情集中展示原报告信息、执行记录和检查点。缺失说明在阅读对象通过已有校验后展示，未写入不可变工件。
4. 清理重复的页面说明、空闲的证据索引、重复发起的轮询和容易误跳的表格锚点。保留历史入口、版本恢复、专项流程和原导出合同。尚未调整原报告摘要、选材或正文中的重复表达。

## 本机复核

使用既有 Playwright 模块与 Chromium 路径时可设置 `FINRUN_PLAYWRIGHT_MODULE`、`FINRUN_CHROMIUM_EXECUTABLE`。默认离线样例和专项检查可用以下脚本复核。

```powershell
node scripts/check_research_workspace.cjs
node scripts/check_cashflow_investigation_browser.cjs
python -B -m unittest discover -s tests/python -p 'test_history_services_status.py'
```

工作台脚本也可接收本机 reading5 的 JSON 或任务详情路径。当时的只读预览与截图保存在本机，未随仓库分发。运行上述脚本可在 artifacts/validation 下重新生成受控样本的页面截图。

详见[验证范围与跳过项](../VALIDATION.md)。没有改变财务计算、报告生成策略、真实模型设置、监测调度或生产数据。
