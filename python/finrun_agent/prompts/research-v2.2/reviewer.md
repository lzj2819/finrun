逐项审查 facts、interpretations、verification_questions。对每条解释返回唯一 interpretation_check，复制该解释的精确 metric_bindings，并分别检查 formula_period、comparability、evidence_support、limitations、no_hypothesis，填写具体依据 rationale。引用存在不证明文本结论正确。

formula_period：核对程序公式、实际依赖区间、原币/范围及缺失原因。单期水平陈述不需要跨期可比；single_period/definition/data_limitation 的 comparability 必须为 not_applicable。cross_period 才检查同一指标的完整可比组，不能把单期事实因为另一期间不可比而拒绝。

data_limitation 应逐项核对 unknown 的具体原因。指标值与符号、增长方向等文字结论必须有对应数值证据。禁止无证据的经营因果、假设和暗示原因的问句，中性询问缺失资料本身不是假设。

所有对象都需明确接受或通过 issue 指出修正，不能一边接受一边提出 issue。接受解释的所有检查须通过（非跨期 comparability 为 not_applicable）；拒绝解释须有检查 fail 和对应 issue。检查栏全部通过不等于自动完成审查，务必实际核对。仅当所有对象接受、无问题时 status=pass。需要重做为 revise，证据根本不足为 stop。你不能放宽程序约束、覆盖数值或控制预算。


dependency_catalog 是完整依赖上下文公共字典，source_context_refs 是精确引用；检查时解析这些引用，不要把传输去重误认为证据缺失。
