# 冻结复核真实执行：网络认证拦截阻断（2026-11-03）

## 本次结果

用户明确批准将四份冻结年报原文、数值、研究草稿和引用元数据发送至 `https://api.deepseek.com/chat/completions`，最多四次、USD 0.12。具体目的地授权已补充留档，原自动审批的披露授权问题已解决；此次执行已成功启动，未修改原包或回执。

批准包 SHA256 仍为 `cbcb527088c87bd7fc5ac6de081094a38a3c295ee7d277212b22130e84d8db35`，scope 为 `evidence-recompiled-draft-review-20261103-r1`。

四案完整分母：**0/4 完成 Reviewer，0 HTTP 响应，0 模型结果**。Apple B 获得一次持久发送准入，随后 TLS 握手发生 `CERTIFICATE_VERIFY_FAILED` / hostname mismatch；认证头与请求正文所在的 HTTP 请求未建立。其余三案因共享 scope 的 pending 预留被拒绝准入，未发起各自传输。四个 worker 均已回收，无自动重试。

| 案例 | 新准入 | 新 TLS 传输尝试 | HTTP / 模型结果 | 终态 |
| --- | ---: | ---: | --- | --- |
| Apple B_current_MDA | 1 | 1，证书校验失败 | 0 / 0 | stopped_unknown |
| Apple C_current_MDA | 0 | 0 | 0 / 0 | stopped_failed，scope pending 门禁 |
| Microsoft B_current_MDA | 0 | 0 | 0 / 0 | stopped_failed，scope pending 门禁 |
| Microsoft C_current_MDA | 0 | 0 | 0 / 0 | stopped_failed，scope pending 门禁 |

不能将准入计数称为已完成的真实模型发送，也不能据此评估财报内容正确性或 Reviewer 质量。系统没有独立网络抓包；HTTP 尚未建立的判断来自严格 TLS 客户端在握手阶段的异常以及无 HTTP 元数据/回复。

## 已定位的网络异常

全部额外诊断均不加载密钥、不发送研究正文、不调用模型、不登录、不修改系统网络设置：

1. 系统解析返回的三个不同地址，对 `api.deepseek.com` 做标准主机名和证书链验证，均失败，Python `verify_code=62`。
2. Cloudflare 公开 DNS 返回 CloudFront 地址，对该地址以 `api.deepseek.com` 为 SNI 做相同严格 TLS 检查，仍主机名不匹配。Google 公开 DNS 连接失败，保留失败，不声称全部解析服务可用。
3. OpenSSL 保持 `-verify_hostname api.deepseek.com -verify_return_error`，读取到的公开叶证书 subject 与 SAN 都是 **`net.szu.edu.cn`**。该 OpenSSL 的链检查另外报缺少本地 issuer；其输出中的 `Verify return code: 0 (ok)` 不能覆盖实际退出码 1 和校验错误，更不能称作 DeepSeek TLS 成功。Python 的主机名错误另有独立记录。
4. 微软公开连通性测试请求被 HTTP 302 重定向至私有网关的 `/index_12.html`，没有返回预期的 `Microsoft Connect Test` 文本。重定向中的 MAC、用户 IP 参数值没有收入最终诊断工件。
5. `https://net.szu.edu.cn/` 本身返回到其 `/index_1.html` 的 302。没有访问私有网关、跟随登录流程或尝试认证。

这些证据支持**当前网络需要校园网/网关认证，或存在同类连接拦截**的判断；尚未确认具体网关配置或运营方内部原因。公开 DNS 换地址仍出现主机名错误，说明不能把问题简单归结为一个错误 DNS 记录，更不能靠关闭证书验证解决。本轮不会把密钥和研究正文发给证书不匹配的连接。

## 预算与历史

新增持久准入 **1 次**，对应预留 **USD 0.0240258**，仍为 pending；新增已确认 usage/费用为 0，不能称作已确认收费为零。原 scope 的未知预留 USD 0.0121152 同样不清除。本地已确认历史 usage 峰价估算 USD 0.0677214，加两笔未知预留，累计保守值 **USD 0.1038624**；并非供应商实际账单。

保守累计准入计数 **20 次**，其中本次一次停在 TLS；此前 19 次发送记录不改。原上限 24 次 / USD 0.30 不增加，保守剩余额度 USD 0.1961376。本轮不退款预留、不重置终态、不复用该终态 scope 或通过普通任务绕过限制。

独立审计核对 238 个冻结文件 hash、四个旧 r3 日志头和失败终态，均不变。先前拒绝执行的 `execution-blocked.json` / `no-dispatch-audit.json` 是较早时点记录，完整保留；本次授权后已创建真实 scope，不能再把较早的“未创建 scope”当作当前状态。

## 下一步与边界

先由使用者在本机完成必要网络认证，或切换到可直接验证 DeepSeek 证书的网络；随后只做无密钥的严格 TLS 连通性检查。网络恢复前不准备新的付费执行，也不关闭验证、硬编码替代地址或启用非冻结代理路径。

此 scope 已终止，之后若需要新的付费验收，将先保留旧失败、核算未知预留和剩余次数，再准备独立冻结对象，遵守既定授权边界。当前尚无可发布研究报告；阶段 5 质量验收未通过，阶段 6 正式接入和阶段 7 监测接入未启动。无 Go、数据库、Docker 或生产操作，未核查生产即时健康。

## 工件

- 真实运行日志：`artifacts/acceptance/evidence-recompiled-draft-review-20261103-r1`。
- 授权、执行输出及网络诊断：`artifacts/validation/recompiled-review-live-20261103-r1`。
- 独立审计：其中 `tls-failure-independent-audit.json`。
- 诊断：`tls-dns-diagnostic.json`、`public-dns-tls-diagnostic.json`、`strict-openssl-certificate-diagnostic.json`、`connectivity-portal-diagnostic.json`。
- 补充授权：`destination-authorization-receipt.json`；旧预算批准回执保留。

官方价格/版本在执行前只读核对，仍符合冻结假设，来源为 [DeepSeek 官方价格页](https://api-docs.deepseek.com/quick_start/pricing/)。此次结果是网络/执行证据，不是金融分析准确率。
