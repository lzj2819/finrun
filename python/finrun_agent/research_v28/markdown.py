"""Markdown and a portable SVG reading bundle from the same immutable tree."""
from html import escape
import io
import json
import zipfile
from .rendering_labels import THEME_LABELS

STATUSES = {'answered': '已回答', 'partially_answered': '部分回答，存在数据局限', 'data_limited': '受数据局限'}


def safe(value):
    return escape(str(value)).replace('|', '&#124;').replace('\n', ' ')


def reading_markdown(report, reading):
    if reading["schema_version"] == "research-reading.5.0":
        from .reader_v5 import reader_markdown
        return reader_markdown(report, reading)
    if reading["schema_version"] == "research-reading.4.0":
        from .reader_v4 import reader_markdown
        return reader_markdown(report, reading)
    if reading["schema_version"] == "research-reading.3.0":
        from .reader_v3 import reader_markdown
        return reader_markdown(report, reading)
    if reading["schema_version"] == "research-reading.2.0":
        from .reader import reader_markdown
        return reader_markdown(report, reading)
    blocks = {g['block_id']: g for g in reading['blocks']}
    lines = ['# ' + safe(report['company']['name']), '',
        '实际报告期：' + reading['latest_period_end'] + '；冻结观察：' + safe(report['observed_at']) + '；报告质量：' + report['quality'], '',
        '**受控模拟模型报告，不计入真实模型验收。**' if report['metadata']['model_mode'] == 'mock' else '本报告使用真实模型选择，数值与引用由程序核验。', '',
        reading['scope_note'], '', '## 关键发现', '']
    for key in reading['highlights']:
        lines.append('- ' + safe(blocks[key]['text']) + ' [完整分析](#' + key + ')')
    if not reading['highlights']:
        lines.append('本次尚无可作为重点的获准数值结论，请查看数据局限与覆盖范围。')
    lines += ['', '## 关键财务变化', '', '| 指标 | 实际报告期 / 口径 | 本期 | 已有TTM同比 |', '| --- | --- | --- | --- |']
    for row in reading['key_metrics']:
        basis = 'TTM' if row['metric'].endswith('_ttm') else '时点'
        lines.append('| ' + ' | '.join(safe(v) for v in (row['label'], row['period_end'] + ' / ' + basis,
            row['value']['text'] if row['value'] else '未纳入本次分析',
            row['yoy']['text'] if row['yoy'] else '未纳入本次分析' if basis == 'TTM' else '不适用')) + ' |')
    for chart in reading['charts']:
        lines += ['', '## ' + chart['label'], '', '![' + safe(chart['label']) + '](' + chart['asset_name'] + ')', '', chart['note'], '',
                  '| 实际报告期 | 显示数值 | 精确原值 | 单位 / 原币 |', '| --- | --- | --- | --- |']
        for row in chart['rows']:
            lines.append('| ' + ' | '.join(safe(v) for v in (row['period_end'], row['text'], row['raw_decimal'], row['unit'] + ' / ' + str(row['currency'] or '未确认'))) + ' |')
        if chart['omitted_periods']:
            lines += ['', '未绘制的展示时点：' + '、'.join(chart['omitted_periods']) + '；不补点、不将遗漏时点视为零。']
        if chart['unknown_periods']:
            lines += ['', '已选指标缺失时点：' + '、'.join(chart['unknown_periods']) + '。']
    lines += ['', '## 本次不能判断什么', '']
    for group in reading['limitations']:
        refs = [reading['evidence_index'][f]['metric_ref'] for f in group['fact_ids']]
        lines.append('- ' + safe('、'.join(group['metric_labels']) + '：' + group['label']) + '；涉及 ' + safe('、'.join(refs)) + '。')
    if not reading['limitations']:
        lines.append('本次选定研究问题没有已记录的数据阻断；这不表示对全部财务问题完成研究。')
    for rule in reading['rule_flags']:
        lines.append('- 既有演示规则 ' + safe(rule['rule_id']) + '：' + safe(rule['state_label']) + '；' + safe(rule['reason_label']) + '。')
    lines += ['', '## 待核实项', '']
    for group in reading['verification_groups']:
        refs = sorted({reading['evidence_index'][f]['metric_ref'] for m in group['members'] for f in m['fact_ids']})
        lines.append('- ' + safe('、'.join(group['metric_labels']) + '：' + group['text']) + ' 涉及：' + safe('、'.join(refs)) + '。')
    if not reading['verification_groups']:
        lines.append('本次分析未额外选取待核实请求；数据局限仍完整保留。')
    lines += ['', '---', '', '## 完整主题分析', '']
    for theme in ('profitability_growth', 'cashflow_quality', 'debt_liquidity'):
        lines += ['', '### ' + THEME_LABELS[theme], '']
        for block in reading['blocks']:
            if block['topic'] != theme:
                continue
            lines += ['<a id="' + block['block_id'] + '"></a>', '', '- ' + safe(block['text']),
                      '  原结论：' + safe('、'.join(block['source_statement_ids'])) + '；关联问题：' + safe('、'.join(block['question_ids'])) + '。']
    lines += ['', '## 问题覆盖', '']
    for question in reading['question_results']:
        lines.append('- ' + safe(question['text']) + '：' + safe(STATUSES[question['status']]) + '；问题引用 ' + safe(question['question_id']))
    lines += ['', '## 精确事实与证据', '']
    for item in reading['evidence_index'].values():
        value = item['display']
        lines += ['### ' + safe(value['period_end'] + ' · ' + value['label']), '',
                  '- 精确原值：' + safe(value['raw_decimal'] if value['raw_decimal'] is not None else 'unknown') + '；单位/原币：' + safe(value['unit'] + ' / ' + str(value['currency'] or '未确认')),
                  '- 实际公式与区间：' + safe(item['formula_text']),
                  '- 证据：' + safe('、'.join(item['evidence_refs'])),
                  '- 依赖字段：' + safe('、'.join(item['dependencies'])),
                  '- ' + item['source_note']]
        if item['source_contexts']:
            lines += ['', '```json', json.dumps(item['source_contexts'], ensure_ascii=False, indent=2), '```', '']
    lines += ['', '## 完整逐期 M2 / TTM 附表', '', '未进入研究的指标在此仅列示，不计入分析覆盖。', '',
              '| 实际期间 | 指标 | 精确原值 | 单位 / 原币 | 状态 / 原因 |', '| --- | --- | --- | --- | --- |']
    for period in report['periods']:
        for name, cell in period['metrics'].items():
            lines.append('| ' + ' | '.join(safe(v) for v in (period['period_end'], name,
                cell['value_decimal'] if cell['value_decimal'] is not None else 'unknown',
                cell['unit'] + ' / ' + str(cell['currency'] or '未确认'), cell['state'] + ' / ' + str(cell['reason'] or ''))) + ' |')
    lines += ['', '## 四条既有演示规则', '']
    for rule in report['rules']:
        lines.append('- ' + safe(rule['rule_id']) + '：' + safe(rule['state']) + '；' + safe(rule['reason'] or '按既有规则计算'))
    lines += ['', '## 审计绑定', '', '冻结快照：' + report['input_hash'],
              '阅读版本：' + reading['schema_version'] + '；阅读内容hash：' + reading['content_hash'],
              '完整原子结论数：' + str(len(reading['coverage_map'])) + '；完整覆盖与主体展示分别保留。']
    return '\n'.join(lines) + '\n'


def bundle(report, *, prefix=''):
    reading = report['reading']
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w', compression=zipfile.ZIP_STORED) as archive:
        entries = {'report.md': prefix + reading_markdown(report, reading),
                   'report.json': json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + '\n'}
        if reading['schema_version'] in ('research-reading.2.0', 'research-reading.3.0', 'research-reading.4.0', 'research-reading.5.0'):
            entries.pop('report.json')
        elif prefix:
            entries['reading-copy-notice.txt'] = prefix
        if reading['schema_version'] in ('research-reading.2.0', 'research-reading.3.0', 'research-reading.4.0', 'research-reading.5.0'):
            entries.update({c['mobile_asset_name']: c['mobile_svg'] for c in reading['charts']})
        else:
            entries.update({c['asset_name']: c['svg'] for c in reading['charts']})
        for name, value in sorted(entries.items()):
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            archive.writestr(info, value.encode('utf-8'))
    return stream.getvalue()


def validate_export_size(report, markdown):
    """Reject before publication if any existing 4 MiB export would be unusable."""
    from ..model import AgentError
    # Leave room for the program-owned publication timestamp/status and Go ZIP headers.
    bound = (4 << 20) - 4096
    raw = (json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode('utf-8')
    if len(raw) > bound or len(markdown.encode('utf-8')) > bound or len(bundle(report)) > bound:
        raise AgentError('RESEARCH_EFFECT_LIMIT')
