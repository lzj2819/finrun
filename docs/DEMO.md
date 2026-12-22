# 启动与演示

## 公开仓库的离线报告

按 [README](../README.md#开发与运行) 安装 Python 测试依赖后，可在根目录使用仓库已有的三市场财务输入运行模拟模型。无需 Docker、外部模型密钥和本机历史归档。下面的目录必须是新的，避免覆盖既有结果。

```powershell
./.venv/Scripts/python.exe -X utf8 -B scripts/build_research28_fixtures.py .cache/public-offline-demo
```

打开输出目录下的 `CN-report.md`、`HK-report.md` 和 `US-report.md`。同时提供 JSON、图表及 ZIP 文件。这条命令演示旧版 1.0 阅读格式的生成与导出，未发起新取数或真实模型调用。要使用新版交互工作台和公告核查，请按[完整部署步骤](SETUP.md)配置。

## 公司工作台离线预览

已有本机演示文件 `artifacts/phase3/index.html` 时可直接打开。该文件未随仓库分发，首次克隆可按[公开样本复验](SETUP.md#公开样本复验)检查公司页。点击顶部的腾讯控股或中国建筑，选择阅读财报、查看依据和模拟关注。关注不会写入数据库，刷新后清空。正式服务的历史取数及研究提交需完成部署后使用。[第三阶段操作和验证说明](implementation/company-phase3-20261214.md)


## 零模型调用的本地展示

手动深度研究当前使用 3.3 / reading-policy 5.0 和四角色流程。以下 2.8 / reading3 材料为历史演示，相关工件已按 [归档说明](ARCHIVE.md) 移到项目外，目录结构保持不变。若需重新启动静态预览，可使用空闲端口：

```powershell
python -m http.server 18933 --bind 127.0.0.1 --directory "E:\pythonproject\finrun-cleanup-archive-20261114\artifacts\validation\agent-a28-reading3-live-20261026T083756Z-132e59\reader-preview-r2"
```

随后打开 [自启的静态预览](http://127.0.0.1:18933/)。此命令不会提交模型请求，Ctrl+C停止自己启动的服务器。

工程验证用的模拟版本位于 `E:\pythonproject\finrun-cleanup-archive-20261114\artifacts\validation\reading3-integration-20261026\preview-r2\index.html`。三市场数据来自原冻结输入，模型选择使用明确 mock，仅用于工程验证；页面“报告信息”和 Markdown 末尾均保留这一性质。

若要演示模拟版本，先停止自己启动的原静态服务器，再把上面命令的 directory 换成此模拟目录；无需重复启动一套服务。选择 CN/HK/US，阅读摘要与三个主题，点击“依据”展开本段全部证据，查看“报告信息”，下载 Markdown / 带图 ZIP。此流程不创建任务、不连接生产 API、不联网取数、不调用供应商模型。

历史真实 CN 的独立阅读重排在 `E:\pythonproject\finrun-cleanup-archive-20261114\artifacts\validation\report-reading3-20261026\final-r5\index.html`；其模型选择来自旧 2.8 成功 CN 报告，reading3 为后续离线重排。不能说它是当前 3.2 / reading5 正式三市场真实验收结果。

## 本机应用准备条件

需要 Docker Desktop Linux containers、仓库本地 Go 工具链、已按构建记录准备的数据/Agent/Runtime/PostgreSQL 镜像、锁定 Python 依赖及私有配置。凭据写在忽略的 `.env` / 本机配置，示例密钥保持空值。数据层使用既有 AKShare / EdgarTools 适配及严格口径；来源可能受网络、接口和覆盖限制，不能保证实时可用。

已有配置先检查：

```powershell
python scripts/history_services.py status
```

新环境准备镜像后，显式替换下面三个内容寻址镜像参数；这是应用启动操作，不属于上面的离线演示：

```powershell
python scripts/history_services.py start --data-image '<data-image-id>' --worker-image '<agent-image-id>' --runtime-image '<runtime-image-id>' --model-mode mock
```

`start` 必须提供三个镜像；已有部署不要用新配置替换旧身份/卷。`restart` / `cleanup` 是运行状态变更，先看部署记录和已有配置；清理保留数据库、报告和缓存卷。本文不要求修改生产配置。

真实模式需本机有效模型设置和明确启用；提交新研究将产生模型请求。独立真实验收使用单独受限 scope、冻结输入和审批绑定，不能通过网页普通生产任务绕过。当前默认及批准版本见 STATUS，不能根据某个静态预览推断已经上线。

## 五分钟讲解顺序

1. 先说明输入市场、原币和冻结观察日期，展示关键发现与三个主题。
2. 点一处“依据”，对应到精确值、实际期间、范围与保存的来源；展示一个 unknown。
3. 下载 Markdown/ZIP，说明同一不可变阅读对象驱动网页与导出。
4. 用架构图说明模型角色与程序职责，以及预算、检查点、owner/run 和发布校验。
5. 打开评测，展示旧 2.8 的 0/3 门控失败、1/3 恢复结果和本轮3/3（含HK返修），解释修复、样本限制和发布门槛。

这是讲解流程建议，报告主体“3–5分钟可读”仍未做读者计时实验。
