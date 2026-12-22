# 第三阶段 · 公司工作台与持续关注

第二阶段已通过。本阶段改动主工作台与监测入口，保留原有 URL、历史报告与逐规则基准。不改变模型编排或公告采集。

## 操作路径

1. 在“查公司”选择市场并输入证券代码。页面只读查询本人已有的成功记录，不发起模型任务。当时使用证券代码，后续版本已支持[名称搜索](local-services-and-search.md)。
2. 公司页按证券来源标识分组，展示已保存的报告、财期、数据保存时间、模型模式及可用的速读标题。按财期选主报告，同期优先使用观察时间较新的版本。已存内容不代表刚从外部获取的最新数据。
3. “阅读财报”打开原任务。点击历史版本可回到对应报告。财务数据优先复用同一输入哈希的已有查询，如果没有则使用指定冻结版本创建历史查看任务。未有数据的公司可先取数。用户显式选择“更新并重新研究”时创建新的研究记录，失败保留旧版。
4. 在合格报告或公司页选择“关注公司”。确认框说明首次研究及后续有效变化可能使用模型。已有关注保留基准、启停状态。首次检查从当前数据建立基准，原报告不会被直接写作监测基准。
5. “我的关注”提供本次检查摘要、当前财期、规则变化、对照基准及已发布报告。可手动检查、暂停、恢复或移除。历史版本、逐规则基准和事件按需展开。暂停仍占用名额，移除保留历史记录。

## 接口与数据约束

- `GET /v1/history/company?market=HK&code=700` 使用会话 owner 与当前 deployment。先按规范市场、代码和可选沪深交易所筛选，再读取最近 100 条成功记录，按 security_id 分组。公司页显示的是窗口内已有报告。不会跨来源合并。原研究记录与历史入口保留。
- `POST /v1/monitors` 和 `POST /v1/history/monitors` 共用登录和 CSRF 校验。请求示例为 `{"request_key":"unique-key","report_run_id":"published-run-id"}`。原 `query_id` 仍可用，两个来源必须且只能提供一个。服务端检查已发布引用、任务绑定、冻结输入、非金融资格、当前市场映射、证券身份及 online 来源。旧港股来源口径、资格不明、样例、调查子任务和不支持的报告不直接采纳。
- 复用既有创建事务、同配置证券唯一约束、名额和冷却规则。请求键按来源区分。已有同政策关注不重复创建，不自动恢复已暂停项。旧政策不静默迁移。
- 监测详情按 owner、部署、监测 ID、版本和成功发布引用解析 `published_run_id`、`published_period` 和版本内 `report_run_id`。活动任务与成功发布分别展示。读取链接不更新规则基准。
- 变更摘要区分新财期、同财期修订、来源细节修订但信号未变、未发现新变化、检查失败及暂不可比。规则变化显示可获得的发布时对照财期。摘要受最近 20 条检查、20 个版本和浏览器已载入的最多 200 条事件限制，完整事件由后台保存。

## 本地复验

已有 Playwright 与 Chromium 时设置 `FINRUN_PLAYWRIGHT_MODULE` 和 `FINRUN_CHROMIUM_EXECUTABLE`。在项目根目录运行以下命令。

```powershell
node scripts/check_company_workspace.cjs artifacts/validation/tencent-live-acceptance-20261115/run-detail.json artifacts/phase2/tencent/brief.json
node scripts/check_research_workspace.cjs
node scripts/check_cashflow_investigation_browser.cjs
./scripts/go.ps1 test ./...
```

公司页浏览器脚本使用拦截响应，监测事件为合成情形。隔离 PostgreSQL 测试需单独提供测试 DSN。`TestPGCompanyFollow` 使用受控发布工件及真实数据库事务，覆盖跨用户访问、候选拒绝、请求重试、重复关注、首次基准留空、公司归属与关联报告回退。测试不运行真实财务采集和模型。

本地 `artifacts/phase3/index.html` 可在浏览器直接打开。内含两份冻结报告，关注仅在当前页面内模拟，刷新后清空。历史取数、研究提交、外部访问和下载未在该文件中开放。