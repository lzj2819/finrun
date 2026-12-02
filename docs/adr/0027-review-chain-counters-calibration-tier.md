# 0027：Agent 链（下）审查代价处置——计数、校准脚手架、审查分档与 stop 可见性

日期：2026-11-06。状态：已实现并回归；`docs/study/附H-Agent链审查代价与演进方案.md` P0×2、P1×2（其一离线交付）、P2×1 的落地。人工标注（P0 的判断部分）按用户指示暂缓执行——工具已交付，标注结论留待需要时；live 注入判定需真实模型发送与批准。其余不做清单照抄。

## 决策

### 1. 四个审查计数进 trace（附H #3，P0）

`ResearchState` 新增 `reviewer_rejections`（按错误码累计 reviewer accept 拒绝）；propose 时 stderr 汇总 `review trace: attempts=… objections=… repair_rounds=… grounding_rejections=…`。长期为 0＝语法未咬合（模型过保守），飙高＝合同表述歧义——先能看见。逐次 accept 的 ok|错误码日志沿用附F。

### 2. 校准脚手架（附H #6 第一步，P0）

`scripts/agent_review_calibration.py`：`export` 从归档三市场产物生成标注工作表（每目标：target_id/判定/七项检查/异议/事实与结论引用/留空 `should_flag`）；`score` 计算 `false_pass_rate`（人工标"该 flag"却 accept 的比例——唯一直接回答"审查有没有用"的指标）、`objection_rate`、`stop_rate`。实测导出 140 目标/4 运行、objection_rate=0.00/run（复现全过倾向）。**人工标注本身暂缓**（用户指示）：工具把成本压到逐条打勾，0 正标注时 score 明确提示"干净批次证明不了宽松与否"。

### 3. `selection_bias` 注入探针（附H #6 第二步，P1 离线交付）

机械构造（三市场全部存在）：从冻结选择中删除一个 pair，覆盖仍完整（`missing_fact_ids` 为空）、被删选项仍留在问题目标的 `allowed_addition_option_ids`——缺陷可通过编译（正是编译器盲区），审查合同允许 reviewer 加回。测试断言可表达性与合同保留；**live 判定（真实 reviewer 是否报 selection_bias）需批准与预算**，mock 不能测宽松。

### 4. `reviewer_model` 审查分档（附H #6，P1）

打破"同模型既生成又审查"的结构性循环（跨模型族须等附E 网关启用，本轮仅跨档位）：
- Bootstrap 增可选 `reviewer_model`（限 deepseek-flash/deepseek-v4-pro；数据管线禁带）；`FINRUN_REVIEWER_MODEL` 配置，缺省＝同款，字节零变化。
- Python：`validate_agent_bootstrap` 校验可选字段；v28 构造第二模型实例；`AttemptContext` 增 `review_model`；workflow 经 `phase_model(ctx, state)` 分派——reviewer 阶段用审查档位，其余角色不变；分档时 stderr 记录双模型名，报告 metadata（Go 侧注入）记录 `reviewer_model`。

### 5. stop 异议投影（附H #4，P2）

`RESEARCH_REVIEW_STOPPED` 失败时：taskstore 定位该 run 最后一次完成的 `r_accept_reviewer_*` 操作工件（accept 先于 workflow raise 持久化），提取异议（review_target/kind/check/fact_ids/statement_ids/action/option_id）写入 `review_blocked` 运行事件（owner 校验）；UI 事件名映射"审查终止：有结论被标记为需人工复核"。呈现走既有 events 通道而非新增 API 结构——**stop 终止与不发布报告的语义完全不变**。

## 明确不做（附H 判定）

Ragas/DeepEval/CheckList 工具链、reviewer 加原文（注入面/一致性/责任边界）、拆分多次发送、合同索引压缩（触发条件未到）、增量审查（P3 换语义）、判定量删列（损失校验维度）。
