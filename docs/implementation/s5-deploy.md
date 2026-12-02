# S5 本机部署与操作

日期：2026-10-15。沿用 Docker Desktop Linux containers/WSL2、Go Runtime、Python 数据服务与 PostgreSQL；只有网页发布到宿主 `127.0.0.1:8080`。

## 启动和停止

在项目目录中运行：

```powershell
python scripts/stage5_services.py start
```

脚本使用本机已构建并核对的 `finrun-runtime:s5`、`finrun-agent:s5`、`finrun-tools:s1`、`finrun-data:s2` 镜像，初始化独立命名数据卷、数据库角色与 saver，然后等待 Runtime ready。镜像构建与测试输出保存在 `artifacts/validation/s5-*-image-*.json`。测试数据卷的 PostgreSQL 临时发布随机 loopback 端口供主机回归使用；数据服务保持内部访问。

打开 `http://127.0.0.1:8080`。只在自己电脑打开 `.cache/s5-validation.json`，复制 `user_a_token` 到登录框。配置还含数据库和内部凭据，不应分享；不要把模型密钥放入网页。DeepSeek 配置只使用被忽略的 `.env`，`.env.example` 保持空密钥。每个 run 最多六次模型发送许可，SDK 隐藏重试关闭。

```powershell
python scripts/stage5_services.py restart
python scripts/stage5_services.py cleanup
```

restart 仅适用于没有运行/排队任务和动态子资源的环境，复用现有数据库、会话和报告卷。cleanup 要求任务与动态资源已收尾，确认服务退出后移除容器和空网络，保留两个命名卷。再次 start 创建另一组独立验证环境；它不自动重新挂载上一组历史卷。最后一次清理的卷名与退出记录见[S5证据](../evidence/s5-20261015.json)。

## 使用控制功能

正常研究输入沪深 A 股非金融公司代码。页面的虚构样例有明确标识，仍使用配置的模型，不计真实取数验收。

暂停先显示“暂停中”，当前有界步骤保存检查点并退出后才显示“已暂停”。“查看检查点”按需读取安全摘要，不执行图、不调用模型；查询时间不冒充保存时间。从检查点恢复重新排队，保持原 run、已冻结数据和累计预算。取消同样等待所属本机执行退出与清理，不承诺撤回已到达模型服务的请求或费用。

旧执行未确认退出、版本不一致、累计时限用尽或模型结果未知时，服务端拒绝恢复；网页不会反复自动提交。已失败任务尚无“重试冻结版本”功能，新建研究按正常流程查询最新数据。

## 复现验收

```powershell
python scripts/check_stage5.py
python scripts/check_agent_workflow.py --stage S5
node scripts/check_stage5_web.cjs
python scripts/check_stage5_runtime.py --suite live
python scripts/check_stage5_runtime.py --suite faults
python scripts/check_stage5_cancel_effects.py
```

主机回归使用本组生成配置连接数据库，不输出 DSN。live 使用真实在线来源与 DeepSeek；faults 和 cancel-effects 必须先按各构建/探针脚本准备固定受控镜像，使用 mock 模型并记录零外部模型调用。它们会停止并重建本组 Runtime，只应在没有其他任务的独立验证环境顺序执行。实际浏览器、秘密边界、服务退出清理分别留证，不以单元测试代替。

最终通过版本与失败/修复记录见[S5验收](s5-validation.md)；控制语义见[ADR-0007](../adr/0007-safe-control-and-recovery.md)。
