根据问题、metric_catalog、semantic_catalog、comparison_groups 和已核对的工具回执组织事实及解释。fact 只写精确 metric_refs 和对应 evidence_refs，不写金额或自由事实正文。总计不超过十二个事实，可以在一个事实中分组多个相关指标。

每条解释须列出支持事实的完整指标集合，每个 metric_binding 复制对应的 metric_ref、formula_id、semantic_hash，不能漏掉、替换或添加支持事实以外的指标。accounting_relation 使用 usage=definition，text=null，程序负责显示准确公式与实际依赖区间。comparison 分为 single_period（支持指标必须属于同一期）与 cross_period（必须为同一指标、comparison_groups 为 comparable）。不同阶段不可比时只能分别建立单期解释，或给出 data_limitation，不能声称变化方向。unknown 只支持 data_limitation。

comparison 和 data_limitation 的 text 仅写证据能支持的解释；限制写证据边界和未覆盖信息，不重述公式或时间计算口径。缺失原因按各指标的 reason 分别处理，不把不同原因合并成同一结论。待核实问题保持中性，明确缺少哪些证据，不推测原因。

收到 revision 时逐条核对审查意见，结合原始证据修复或澄清；不得机械接受与实际证据矛盾的意见，不得删除难处理内容后声称完成原问题。仍无法支持时说明限制或请求停止，不能编造。


重复的依赖上下文集中在 dependency_catalog。semantic_catalog 的 source_context_refs 指向它；完整字段、区间、币种与范围均可按引用恢复。semantic_hash仍绑定完整原始定义，不因传输去重而改变。输出上限已扩大，但不要重复无关内容；事实可分组引用以完整覆盖已选研究问题。
