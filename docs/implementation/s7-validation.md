# S7 最终验收记录

日期：2026-10-16；状态：核心最终验收通过。

## 功能与组件

冻结版本重试创建关联新run与预算；数据库schema v6持久retry_of和冻结输入来源。来源证据保留归属，新snapshot仅重绑定身份，原两期财务值与口径不变。独立failed重试不推进监测基准。

最终主机回归`s7-regression-20261016T064632Z/manifest.json`通过：173 Python中172通过、1项主机缺PG saver精确skip；121 Go顶层通过、1个独立Docker探针skip；52个真实PG用例和vet通过。S6正式Agent/数据/工具源码未变，Linux33/81项实际执行结果按相同镜像内容及源码hash复用，均零skip。

`s7-migration-20261016T064434Z.json`在独立临时PostgreSQL中先应用真实v5 schema与旧paused行，再执行当前迁移两次，确认schema6、旧状态/2次已用模型预算/123456微秒时间不变，retry_of默认空；临时容器确认退出删除。

## 实际Docker

`s7-runtime-fast-20261016T064438Z/manifest.json`4案例27检查通过：冻结重试（新身份/预算、同key唯一、跨owner隐藏、原财务值）、模型运行中pause、固定工具运行中pause，以及正式提交后实际kill/重启保持唯一报告与事件。恢复前改变可信样例来源配置，恢复后原snapshot/hash与预算保持。模型替身外部发送0，不声称市场出现真实新公告或供应商请求可撤回。

`s7-runtime-long-20261016T064615Z/manifest.json`1案例6检查通过：实际1active+20queued、溢出429，20排队取消没有attempt；运行中受控Worker经真实墙钟602.05秒退出为failed、执行位释放、无动态资源。记录active累计601.08秒，包含停止收尾，模型预算0。最终结果由[精简证据](../evidence/s7-20261016.json)选择。不以数据库时间推进冒充真实十分钟；Runtime的600秒看门狗包括启动，实际active记账从容器StartedAt开始，两种时间单独记录。

## 网页与收尾

`s7-web-browser-20261016.json`14项实际浏览器通过：已有快照failed显示冻结重试与查询最新两个入口，说明独立预算；真实按钮创建关联queued child并取消，数据库attempt0、模型0；冻结前失败只提供查询最新；刷新、精确输入/CSRF、跨owner404、桌面/移动均通过。截图为[桌面](../../artifacts/validation/s7-web-retry-desktop.png)和[移动](../../artifacts/validation/s7-web-retry-mobile.png)。DOM脚本28项监测和19项S5控制兼容通过；旧S4/S5/S6索引与raw附件保持原样，不将历史source与S7源码比较。

## 失败与修复

- Docker未运行时的构建/服务检查失败后启动已有Desktop，不修改系统设置。
- 首次retry将scanRun转换后的ErrNotFound误按pgx.ErrNoRows处理，被真实PG与Docker同时发现；修复后全量及实际重试通过。
- 验收探针将研究提交202或operation completed误写成201/succeeded、依赖已禁用的Docker日志，均修正探针，保留原失败；产品协议没有为探针改写。
- 迁移探针的字符串语法与PostgreSQL初始化临时服务窗口已修正，TCP就绪后再验证；浏览器探针的window引用放错执行上下文后改在页面内执行，排队child正常取消，未实际调用模型。
- 一次自动权限审核超时，程序未启动，按工具指引重试一次成功；不将审核超时当安全拒绝或实际运行失败。

## 限制

单机一个执行位与20排队，不是生产吞吐测试；600秒受控等待不是十分钟复杂金融推理。没有Kubernetes、MicroVM、内存快照或生产强隔离。已验证的是18项AC中明确列出的实验范围，不将未实现P1/P2或所有市场数据质量自动推为通过。partial成功的同版本主动重试未开放，当前公开冻结重试只接受failed。

## 最终秘密与资源

`s7-secret-boundary-20261016.json`6项通过，扫描晚于全部选定运行/浏览器，966929字节检查点和服务配置不含实际模型Key，示例为空；正式Agent/工具/live恢复。所属3常驻容器确认退出移除，两个数据卷保留。S7全部实际案例使用mock/外部模型发送0，真实模型/三公司报告沿用S4/S6原证据，不计为S7重新发送。最终交付检查另保存`s7-delivery-check.json`。
