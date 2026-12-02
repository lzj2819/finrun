# B_current_MDA 短引用与分批容量（2026-11-02）

本项是独立的新实验，原完整 B 失败记录保留。最新10-K Item 7 语义块以 E 标识映射到完整原始证据引用，映射保存在独立工件；原始文档与表格审计不被替换。共享函数位于 `python/finrun_agent/evidence_mda_alias_projection.py`，不认识的引用或别名直接拒绝。独立测试逐块对比原始证据投影的正文与表格语义，并验证两批合并等于完整模型视图。

r6 使用同一投影函数、真实 SDK 的离线 MockTransport、官方离线 tokenizer、角色提示及 schema。每家公司 Planner 一次、Analyst 两批、Reviewer 一次；AAPL 依次 5,462 / 11,504 / 13,029 / 6,438 tokens，MSFT 5,988 / 15,935 / 16,957 / 6,966，均低于24,000，wire 均低于512 KiB。Reviewer 的静态历史模拟样稿仅携带其引用的当前语料块，丢失不在当前范围的旧引用并明确为模拟；不构成有效研究结论。全部请求和测量位于 `artifacts/validation/financial-evidence-b-admission-20261102-r6`。

这只是静态容量候选：两批间没有实际模型摘要，Reviewer 没读全部章节；未知实际回复、摘要和增补请求需实时绑定证据、核验引用并单独过门，不能声称跨批穷尽综合。正式 workflow 尚未接入或批准；没有真实模型调用。服务端 tokenizer 和计费与本地估算等价性未证明。完整两期 B 的最少包数仍未核清。
