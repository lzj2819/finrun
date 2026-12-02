# ADR 0016：程序绑定审查信封，模型只选择审查决定

日期：2026-10-24。状态：用户明确批准实施，2.7 独立实现；默认发布仍受完整三市场真实质量门槛约束。

## 问题与依据

2.6 真实运行 `agent-a26-live-20261024T121434Z-736c53` 三市场共15次发送。Planner/Analyst首稿通过，九Reviewer把Schema hash写入审查合同hash，有限返修未恢复。实际请求按源码重建一致，错误不是两端hash算法分歧。详细证据见 `../implementation/agent-reviewer-live-results-20261024.md`。用户已批准“程序生成身份与 hash 绑定，模型只输出审查决定，保留全部证据校验”。

## 决策

1. 独立 `research_v27`、protocol13。Reviewer 的严格模型合同 `ReviewSelection` 只含 `decisions`；所有异议、逐目标适用性及覆盖规则仍沿用2.6。模型额外输出绑定、hash、status或source一律拒绝，不静默覆盖。Planner/Analyst合同职责本轮不扩展。
2. 程序生成完整 `Review` 的版本、snapshot binding、findings hash、review contract hash及总体status。status优先级为stop、revise、pass；不能将内容拒绝自动转为accept。原模型响应独立保留，编译对象记录source的operation、原attempt、model_ref、request input_hash、context_ref、父工件/工具引用及选择内容hash。
3. Reviewer派发hash包含冻结snapshot、完整request、planner/analyst工件引用及工具引用。Go在model_begin之前验证已完成的父操作，保存请求上下文为内容寻址工件，并将其写入不可替换的 `app.research_model_contexts`。重复调用必须完全一致；先绑定后未能预留不会派发，绑定本身不消费发送额度。
4. model_begin继续使用现有原子预算预留及未知结果保护；回复接受时，Go按run/step/input_hash/result_ref读取精确已完成且退出的模型operation，关联原持久化上下文，核对父工件，固定effect再核对快照、请求hash及派发时完整语义投影。禁止用恢复时的“最新稿”替代原父稿。
5. `RESEARCH_MODEL_CONTEXT_MISMATCH` 属基础设施完整性错误，直接停止，不进入付费内容返修。缺目标、错误适用枚举、异议无定位等仍走有限精确反馈与有界安全上稿。已批准的无变化/未解决动作停止、unknown、原币、公式及六发送/600秒等限额不变。
6. Reviewer只看研究语义、目标合同与证据，不再看到用于抄写的通用Schema/绑定hash；完整metadata保留在程序trace/信封，返修视图只投影安全的结构和行索引。

## 恢复与失败边界

- 原operation完成而回调丢失：同请求/父工件可复用原结果和原operation身份，不重复预留。
- 已预留但结果未知：不重发；上下文缺失、不同父稿、不同model_ref、跨run/step或哈希不匹配：拒绝，不能以模型修正解决。
- 审查要求补选：Analyst必须完成全部合法动作，语义无变化或仅改编号在下一次付费复审前停止。
- 新绑定表有run、artifact与原attempt外键；隔离测试需先删上下文，再删artifacts/attempts，并先释放事务再关闭连接池。生产数据无级联删除或自动清理。
- 编译Review、候选报告还需重建校验，报告metadata里的父/工具/model引用与source一致；旧版本按旧合同恢复和查看。

## 验证边界

固化2.6原15请求和九错误回复，保留原失败；新内容选择的离线兼容验证不追认旧真实run成功。检查新模型schema拒绝元数据、操作来源、过期父稿、反馈依赖、恢复/未知/取消、内容覆盖/异议、容量、Go/PG、固定Linux和受控三市场报告、网页及旧服务保留。受控通过不等于供应商质量通过；新载荷真实验收须独立额度批准，不能复用2.6剩余发送名额。


## 2026-10-25 生产升级补充

三市场真实验收已通过并完成默认切换。现有schema9库会跳过旧基础schema.sql，因此新增派发上下文DDL已移到独立research_model_context_schema.sql、version10分支；只有低版本执行，旧版本行保持、幂等及不锁活跃任务均实测。初次切换的缺表后验失败和回滚保留，最终切换强制检查新表、schema>=10及运行旗标。详见../implementation/agent-envelope-live-results-20261025.md。模型合同/Python/提示词及真实结果不变，修复没有新增供应商调用。
