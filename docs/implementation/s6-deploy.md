# S6 本机部署与操作

日期：2026-10-15。Docker Desktop Linux containers/WSL2，网页地址为http://127.0.0.1:8080。

## 启动与停止

在项目目录运行：

```powershell
python scripts/stage6_services.py start
```

使用本机已核查的finrun-runtime:s6、finrun-agent:s6、finrun-tools:s6和finrun-data:s6镜像。初始化独立数据库与工件卷、最小检查点角色和两用户口令；测试数据库仅临时发布loopback随机端口。只在本机打开被忽略的`.cache/s6-validation.json`，复制user_a_token到登录框。模型Key只放`.env`，不放网页或示例文件，不分享整份服务配置。

```powershell
python scripts/stage6_services.py restart
python scripts/stage6_services.py cleanup
```

restart复用当前数据库和工件卷，只允许没有未完检查、排队/活动研究或动态资源时进行。cleanup确认所属执行退出后移除常驻容器及空网络，保留命名卷。再次start创建独立新环境，不自动挂载已清理环境的历史卷。移除监测前后的报告保留在该环境卷内，不等于应用支持跨环境自动恢复。

## 财报监测

进入“财报监测”，输入支持的A股非金融公司代码；格式接受后，由第一次后台检查验证公司与来源，失败明确显示。也可从自己的正式报告开启监测，只有同公司/来源/owner的完整正式报告可作为初始基准。

运行期间每天北京时间09:00检查，手动公司级冷却60秒；重启只查当前版本，不补造离线历史。暂停/移除停止后续检查，不取消已经创建的研究；历史事件与报告继续可查。每用户上限10个未移除订阅，暂停仍占容量。

详情分别显示最新发现与最近完整分析基准。partial不建立/推进完整基准、不解除信号；迟到旧报告只保留历史；不同期间类型等口径无法比较时明确说明。检查尚待核对时不称无更新、不盲目再派发。关联研究继续使用已有暂停、恢复、取消和导出功能。

虚构样例独立入口，正常部署仍调用本机配置的模型。受控监控序列仅供私有验收，公开接口不接受fixture序号；在线失败不回退样例。当前failed独立研究的“重试冻结版本”留S7，不通过Resume偷换为重试。

## 验证入口

```powershell
python scripts/check_stage6.py
python scripts/check_agent_workflow.py --stage S6
node scripts/check_stage6_web.cjs
python scripts/check_stage6_runtime.py --suite controlled
python scripts/check_stage6_runtime.py --suite live
python scripts/check_stage6_secret_boundary.py
```

受控suite需先构建专用s6-controlled镜像，且严格mock/零外部模型；live使用正式Agent、真实来源与已授权DeepSeek配置，每run六次发送上限。两suite会替换本组Runtime，只在独立无其他任务环境顺序执行。受控场景推进私有样例和冷却测试时钟，有界次数与真实等待分列。实际浏览器与最终清理另留证，所有选定源码、镜像、原始附件与历史失败记录由[S6验收](s6-validation.md)及[精简证据](../evidence/s6-20261015.json)索引。
