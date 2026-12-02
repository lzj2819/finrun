# M5：真实调查评测先导执行记录

日期：2026-11-15  
状态：US Apple真实先导及离线恢复/评分完成，release_decision=hold；CN/HK未执行；生产未接入  
前置：[M5离线评测](m5-investigation-evaluation-results-20261115.md)

## 1. 批准与范围

用户明确回复“可以批准开始真实流程测试”。按此前冻结上限执行：

- 整个scope最多3个run、15次模型发送；每个run最多5次。
- 当前只准备并启动1个US Apple run，不使用其余预算。
- 模型 `deepseek-flash`，目的地仅 `api.deepseek.com`。
- 输入为既有Apple两期公开SEC冻结公告，不重新请求来源。
- 失败/未知也计入发送，不自动重试，不提交生产研究，不切换当前服务。

## 2. 真实调用前验证

- M4/M5/live替身联合31/31通过，外部发送0。
- `live_evaluation`与Mock报告合同分离；真实客户端不能复用 `offline_mock` 标记。
- 首次Planner请求必须匹配批准hash；后续请求由实际证据和模型回复生成，仍受同run/全局上限。
- `ScopeLedger`顺序持久化：先pending后调用，成功settled，异常unknown；pending不得继续发送。
- 报告保存模型/目的地/批准hash，不含密钥；真实回复可在排序JSON写盘后离线回放。

## 3. 当前样本

- case：`US-AAPL-B-current-MDA`
- 输入目录：`artifacts/validation/m5-investigation-live-20261115-r2/`
- 首次Planner请求SHA-256：`5d77f20608e0ee34278b1dc767d1ba29cba38ded40ba130252310c2637e25123`
- 准备阶段外部模型调用0、来源请求0。
- 首次准备误取 `manifest.frozen.indices` 产生KeyError，未发送模型；修正为实际的 `manifest.indices` 后以r2目录重新准备，首轮空目录保留。

## 4. 真实执行结果

- 实际完成 **2次真实发送，2次settled、0 unknown、0重试**；没有使用第2/第3个run。
- Planner提出2个问题：FY2025收入/净利润变化解释、经营现金流变化解释。
- Analyst认为初次证据分别只涉及服务毛利率/未来压力、流动性来源/资本返还，不能回答整体问题，因此提交2条unresolved草案，没有请求补查。
- 程序按纯unresolved规则跳过Reviewer，最终 `status=unresolved`、accepted Claim=0、未解决问题=2。没有为了获得正向结论而重跑。
- 供应商返回合计prompt 6421、completion 5166、reasoning 4310、total 11587 tokens；这是token计数，不是金额。
- 排序JSON写盘后的离线回放与真实报告逐字段一致，报告content hash为 `ab460cc039e51b4ec8095bf7e8294ed238577678c881a7f0b15370905f76e975`。

## 5. 执行器故障与离线恢复

真实报告和回放已经保存后，执行器在async `execute` 内调用同步 `replay_investigation`，其内部 `asyncio.run` 导致RuntimeError。原始 `result.json` 还把execute局部ledger不可见误记为external_model_calls=0；权威ScopeLedger明确为2次settled。

处理：

- 不重发模型，不修改原始失败result/report/replay/scope-ledger。
- 将回放移到async执行结束之后；失败汇总改为直接读取持久ledger。
- 后续每次发送另外保存请求/成功回复，避免合同失败时只剩hash无法诊断。
- 新增 `recovery.json` 与 `recovery-manifest.json`，如实记录原始执行器错误、计数错误、真实2次发送和离线恢复；恢复阶段新增模型调用0。

## 6. 真实评分与结论

使用 `evaluate_investigation.py export-run` 对真实report/replay导出，再对空标注执行score：

- `evaluation_mode=live_evaluation`，不再出现LIVE_EVALUATION_NOT_RUN或SYNTHETIC_OR_NONLIVE_INPUT。
- 自动hash、回放、引用和预算检查通过；真实拒答目标进入人工worksheet。
- 发布仍为hold，原因是：人工标注未完成、无已验证增量发现、无补查贡献、缺CN/HK、对照未运行、用户任务未运行。
- 这次结果证明真实客户端可以遵守合同并产生一次可回放拒答，不证明Agent有增量价值，也不证明应接生产。

证据目录：`artifacts/validation/m5-investigation-live-20261115-r2/us-aapl-live-001/`。CN/HK没有准备同输入原文，未执行；生产继续现有M3链。

## 7. 最终回归与秘密边界

- live/M4/M5定向联合31/31通过。
- 最终Python全量 **837项、913.997秒、836通过、1个既有依赖跳过、exit 0**；Go全量test/build/vet通过。
- 对真实评测目录扫描 `api_key`、Authorization、Bearer及常见Key格式，未发现匹配。
- 真实调用总计保持2次，恢复/评分/回归阶段新增模型调用0。
