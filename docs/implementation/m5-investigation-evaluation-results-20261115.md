# M5：离线调查评测工具实施结果

日期：2026-11-15  
状态：离线export/score、定向与全量回归完成；发布决策为hold；真实对照与生产接入未执行  
施工：[M5设计](m5-investigation-evaluation-20261115.md)

## 1. 实际交付

- `investigation_evaluation.py`：逐例重放M4工件，核对内容hash、报告一致、引用实读/文档存在和模型/工具预算。
- 从回放回复恢复accepted、rejected和revised草案，避免只标注最终幸存者。
- 标注表展示实际source_text，分别填写证据支持、should_flag、有效新发现/问题、补查贡献和应否拒答。
- 自动区分补查后新增实读块与这些块是否进入accepted Claim；不把query变化或工具次数增加算作增量。
- `evaluate_investigation.py export/score`：生成自动结果、人工worksheet、scorecard与hash清单。
- 默认发布门：空标注、合成输入、非live、缺CN/HK/US、无对照或用户任务均输出 `hold`，且没有生产dispatch功能。

## 2. 修复的M4磁盘回放缺陷

M5首次实际export时，旧 `m4-investigation-20261115T014305Z` 在读取保存文件后触发 `REPLAY_HASH_MISMATCH`。原因是演示JSON以 `sort_keys=True` 保存，而M4请求文本仍按原始键顺序序列化；内存回放没有覆盖这一差异。

修复：

- 请求INPUT_DATA与OUTPUT_SCHEMA统一使用排序、紧凑JSON；
- 定向测试加入排序JSON往返回放；
- 演示改为实际写盘、重新读取后再逐字段比较报告；
- 新 `m4-investigation-20261115T022753Z` 五例全部通过；旧工件不修改，作为缺陷证据保留。

该问题说明“内存函数回放”不能替代“真实工件读写回放”。

## 3. 定向与实测结果

- M5定向测试9/9通过；与M4联合27/27通过。
- 覆盖真实证据展开、rejected/revised目标保留、重复补查识别、报告与预算篡改、空标注、unsupported false pass、无阳性目标null、伪造目标拒绝和Schema/hash。
- 实际输出：`artifacts/validation/m5-investigation-evaluation-20261115-r2/`。
- 五例共14个标注目标：6个Claim草案、5个问题、1个补查、2个拒答目标。
- 所有五例的content hash、磁盘回放、引用和预算自动检查均为true。
- `search_more` 的补查被识别为 `no_new_read_evidence`：没有新增实读块，也没有补查证据进入最终Claim，因此不计有效调查增量。
- 空标注评分：证据支持率、false pass率、正确拒答率均为null；release_decision=hold。
- 新M4与M5清单合计41个输入/输出/源码hash独立复核一致。

## 4. 当前hold原因

实际scorecard列出：

1. `LIVE_EVALUATION_NOT_RUN`
2. `SYNTHETIC_OR_NONLIVE_INPUT`
3. `HUMAN_ANNOTATION_INCOMPLETE`
4. `NO_VALIDATED_INCREMENTAL_FINDING`
5. `NO_VALIDATED_FOLLOWUP_CONTRIBUTION`
6. `MARKET_COVERAGE_INCOMPLETE`
7. `COMPARISON_NOT_RUN`
8. `USER_TASK_EVALUATION_NOT_RUN`

这些是正确的未决项，不是测试失败，也不应通过预填正面标签消除。

## 5. 回归与边界

- Go全量test/build/vet最终通过。首次并行build遇到Python测试根目录临时目录删除竞态，待全量结束后串行复跑build/vet通过；未将该环境失败记为业务失败。
- 包含M5的最终Python全量 **833项、892.184秒、832通过、1个既有依赖跳过、exit 0**。
- 后续获批US真实先导及live合同加入后，最新全量为 **837项、913.997秒、836通过、1个既有依赖跳过、exit 0**，Go test/build/vet通过。真实结果见[M5真实先导](m5-investigation-live-20261115.md)。
- 外部模型调用0、新研究0、生产切换0；没有填写人工标注或宣称用户价值。
- 下一阶段若申请真实先导，仍需按M5设计固定CN/HK/US同输入、独立live_evaluation合同、具体payload与最多3run/15发送预算，另行批准。
