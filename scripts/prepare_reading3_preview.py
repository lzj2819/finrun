"""Build an independent local view; never connects to runtime, sources or models."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'python'))
from finrun_agent.reading_v3 import build_projection, html, markdown, bundle, page

SOURCE = ROOT / 'artifacts/validation/agent-a28-reader-recovery-live-20261026T031812Z-68d41c/CN-report.json'


def workflow():
    nodes = [
        ('1. 用户提交研究', 'Go核对身份、request key和已有冻结版本，任务进入持久队列。支持暂停、恢复与取消。', 'internal/runtimeapp/history_research_api.go', 'SubmitHistoryResearch'),
        ('2. 固定版本与预算', 'Go固定镜像、工作流、提示词和模型版本；现行生产手动研究为2.7。每run最多6次发送、600活动秒；失败发送计数，未知结果不重发。', 'internal/runtimeapp/history_runtime.go', 'versionsForRun'),
        ('3. 获取或复用财务数据', '从已有查询/版本继承冻结财务输入，或经Python数据服务获取。数据映射、原币、财年与实际期间进入快照；不会因为阅读页面而重新取数。', 'internal/runtimeapp/history_runtime.go', 'fetchHistory'),
        ('4. 行业资格与计算', '金融企业或资格未确认只展示数据，非金融企业才进入研究。程序生成M2/TTM、同比及四条既有规则；缺失保持unknown。', 'internal/runtimeapp/history_agent.go', 'plan.Eligibility.State'),
        ('5. Planner（模型）', '读取冻结目录与指标概况，选择结构化问题、指标和兼容工具组。2.8试跑另有必需槽位与R1/R2；Planner不是自由写研究文章。', 'python/finrun_agent/research_v27/workflow.py', "phase == 'planner'"),
        ('6. 工具（程序）', '在同一冻结快照中提取财务上下文、历史比较、现金流和负债工具回执，固定字段、公式、口径与证据；不是新增外部新闻来源。', 'internal/runtimeapp/research_agent.go', 'runResearchTool'),
        ('7. Analyst（模型）→编译（程序）', '模型选择主题、合法option和待核实请求；程序重建精确facts/statements，核对逐题覆盖、期间及比较条件，生成财务文字。模型不能自由发明数值、原因或公式。', 'python/finrun_agent/research_v27/compiler.py', 'def compile_findings'),
        ('8. Reviewer（模型）→绑定（程序）', '模型仅输出decisions及结构化异议；程序持久绑定原请求、父稿、工具与模型来源并生成身份、hash和总体状态。允许有限返修；无变化或预算耗尽停止。三个模型角色顺序执行，不是并行多Agent。', 'python/finrun_agent/research_v27/reviewer.py', 'def compile_review'),
        ('9. 候选验证与正式发布', '只有通过审查和程序校验的候选才暂存并正式发布。Go再次核对run/owner/快照、父工件与来源；JSON和Markdown共同保留。', 'internal/runtimeapp/research_agent.go', 'proposeResearchReport'),
        ('10. 网页与导出', '生产2.7采用其原有展示。独立2.8试跑CN有reading2短投影；本页reading3只重排该成功报告，恢复获准信息与人读附录，共享HTML/Markdown/ZIP内容树，不接生产candidate。', 'python/finrun_agent/reading_v3.py', 'def narrative'),
    ]
    parts = ['<nav><a href="index.html">阅读报告</a><a href="report-info.html">报告信息</a></nav><h1>系统如何生成报告</h1><p>点击节点查看输入、输出和责任。生产手动研究2.7、独立试跑2.8与本次离线阅读3分别标明；未上线2.8或阅读3。</p><h2>手动研究主流程</h2>']
    io_pairs = [
        ('公司代码、用户身份、可选冻结版本', '持久研究任务'), ('任务与配置', '固定版本、预算与执行容器'),
        ('公司/历史查询或版本', '冻结财务快照与来源回执'), ('快照、行业资格', '可研究资格、确定性指标和规则'),
        ('指标目录、概况', '结构化研究计划'), ('计划、冻结快照', '固定工具回执及证据'),
        ('问题、工具回执、合法选项', '获准候选事实/结论及问题覆盖'), ('候选、原请求和工具绑定', '结构化审查决定、程序信封或有限返修'),
        ('通过审查的候选及全部绑定', '正式JSON、Markdown与发布记录'), ('已发布报告', '网页正文、Markdown与阅读包'),
    ]
    for (title, text, path, symbol), (input_text, output_text) in zip(nodes, io_pairs):
        lines = (ROOT / path).read_text(encoding='utf8').splitlines()
        matches = [i for i, row in enumerate(lines, 1) if symbol in row]
        if not matches: raise ValueError('Missing workflow source symbol: ' + path + ':' + symbol)
        line = matches[0]
        parts.append('<h3>' + title + '</h3><p>输入：' + input_text + ' → 输出：' + output_text + '</p><details><summary>查看职责与源码</summary><p>' + text + '</p><a href="source/' + path + '.html#L' + str(line) + '">查看源码依据：' + path + ' · ' + str(line) + '</a></details><p aria-hidden="true">↓</p>')
    parts += ['<h2>监测是另一条分支</h2><details open><summary>触发检查 → 固定检查任务 → 版本比较</summary><p>订阅触发后创建隐藏的history_check任务，获取或复用冻结数据并计算规则。比较有效财务指纹和资格状态；相同则复用已知版本，变更则记录新版本。金融/资格未确认仍仅展示。</p><a href="source/internal/taskstore/history_checks.go.html#L131">版本比较源码</a></details>',
        '<details><summary>符合准入条件 → 创建固定版本研究任务</summary><p>经迁移模型准入检查，待处理版本按固定pins执行。当前history_monitor_loop.go明确使用finrun-history-agent.1.0；不自动采用手动研究2.7或独立试跑2.8的Planner/Analyst/Reviewer链。后续报告与规则投影用于版本比较和事件记录。</p><a href="source/internal/runtimeapp/history_monitor_loop.go.html#L66">查看监测固定版本</a></details>',
        '<h2>深度在哪里受到限制</h2><p>财务数据表不等于研究结论。当前真实CN报告只选中22事实与27获准原子块；包含值、正负方向、6个历史比较、R1/R2和数据缺口。它没有产生公告文本研究、行业比较、经营原因分析、估值或预测。阅读3可恢复已有信息，不能补造这些未生成的研究。</p>']
    return page('系统工作流程', ''.join(parts)), {n[2] for n in nodes} | {'internal/taskstore/history_checks.go', 'internal/runtimeapp/history_monitor_loop.go'}


def main():
    parser = argparse.ArgumentParser(); parser.add_argument('target'); args = parser.parse_args()
    target = Path(args.target).resolve(); target.mkdir(parents=True, exist_ok=False)
    original = SOURCE.read_bytes(); report = json.loads(original); p = build_projection(report)
    outputs = {'index.html': html(p), 'report.md': markdown(p), 'projection.json': json.dumps(p, ensure_ascii=False, indent=2)}
    flow, paths = workflow(); outputs['workflow.html'] = flow
    outputs['report-info.html'] = page('报告信息', '<nav><a href="index.html">阅读报告</a><a href="workflow.html">系统工作流程</a></nav><h1>报告信息</h1><p>本页是同一份已成功生成的贵州茅台真实CN报告的离线重排，展示版本research-reading.3.0；没有重新调用模型或获取来源。</p><p>原报告：2026-10-26生成，DeepSeek真实模型，4次发送。财务来源保存于2026-10-20，实际报告期2026-06-30；原币人民币。报告内未保存供应商名称、公告URL或页码，不能补造。</p><h2>验收与运行状况</h2><p>原独立2.8恢复试跑仅CN成功；HK/US各两次Planner后失败，没有对应报告。三市场未全通过，2.8未上线；生产保留原2.7。此预览不是生产报告替换，不改变原发布记录。</p><p>主体3–5分钟是阅读目标，尚未计时验证。新投影没有新增经营原因、投资建议、财务公式、模型节点或预算。</p>')
    from html import escape
    for path in paths:
        rows = (ROOT / path).read_text(encoding='utf8').splitlines()
        body = '<nav><a href="javascript:history.back()">返回流程</a></nav><h1>' + escape(path) + '</h1><pre>'
        body += '\n'.join('<span id="L' + str(i) + '">' + str(i) + ' ' + escape(line) + '</span>' for i, line in enumerate(rows, 1)) + '</pre>'
        outputs['source/' + path + '.html'] = page(path, body)
    for c in p['charts']:
        outputs[c['mobile_asset_name']] = c['mobile_svg']
    for name, text in outputs.items():
        dest = target / name; dest.parent.mkdir(parents=True, exist_ok=True); dest.write_text(text, encoding='utf8', newline='\n')
    (target / 'report.zip').write_bytes(bundle(p))
    protected = [SOURCE, SOURCE.with_suffix('.markdown'), SOURCE.with_suffix('.zip'), ROOT / 'python/finrun_agent/research_v28/reader.py']
    manifest = {'source_report': str(SOURCE.relative_to(ROOT)), 'source_report_sha256': hashlib.sha256(original).hexdigest(),
        'model_calls': 0, 'source_requests': 0, 'deployed': False,
        'protected_hashes': {str(f.relative_to(ROOT)): hashlib.sha256(f.read_bytes()).hexdigest() for f in protected},
        'files': {str(f.relative_to(target)): hashlib.sha256(f.read_bytes()).hexdigest() for f in target.rglob('*') if f.is_file()}}
    (target / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf8')
    print(str(target))


if __name__ == '__main__': main()
