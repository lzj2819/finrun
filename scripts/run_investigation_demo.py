"""运行明确合成的离线调查 Agent 演示；不联网、不调用外部模型。"""
from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import hashlib
import json
from pathlib import Path
import sys

import jsonschema

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'python'))

from finrun_agent.investigation import replay_investigation, run_investigation
from finrun_data.sec_evidence_v4 import parse_document


def request_data(request):
    text = request['messages'][1]['content']
    return json.loads(text.split('INPUT_DATA\n', 1)[1].split('\nOUTPUT_SCHEMA\n', 1)[0])


class DemoModel:
    """仅从实际节点输入选择证据的本地脚本，不是模型服务。"""

    offline_mock = True

    def __init__(self, mode):
        self.model = 'controlled-demo'
        self.mode = mode
        self.analyst_calls = 0
        self.reviewer_calls = 0

    async def complete(self, request):
        data = request_data(request)
        node = data['node']
        if node == 'planner':
            value = {
                'schema_version': 'investigation-plan.1',
                'input_hash': data['input_hash'],
                'evidence_hash': data['evidence_hash'],
                'questions': [{
                    'question_id': 'q_growth',
                    'text': '公司如何解释收入变化，是否存在限制？',
                    'metric_refs': [data['metric_refs'][0]],
                    'document_sha256': data['documents'][0]['document_sha256'],
                    'section': 'Item 7',
                    'query': 'revenue enterprise demand',
                    'stop_condition': 'answer_with_or_without_evidence',
                }],
            }
        elif node == 'analyst':
            self.analyst_calls += 1
            if self.mode == 'search_more' and self.analyst_calls == 1:
                value = {
                    'schema_version': 'investigation-analysis.1',
                    'input_hash': data['input_hash'],
                    'action': 'search_more',
                    'claims': [],
                    'search': {
                        'question_id': 'q_growth',
                        'query': 'customer concentration',
                        'section': 'Item 7',
                    },
                }
            else:
                if not data['evidence']:
                    claims = [{
                        'question_id': 'q_growth',
                        'claim_type': 'unresolved',
                        'statement': '现有原文证据不足，无法解释收入变化。',
                        'evidence_refs': [],
                        'limitations': ['未读取到相关原文'],
                        'hypothesis': None,
                    }]
                else:
                    statement = '公司披露将收入变化与enterprise需求改善联系起来。'
                    if self.mode == 'revise' and self.reviewer_calls == 0:
                        statement = '公司披露了收入变化。'
                    selected = next((row for row in data['evidence']
                                     if 'Management attributed' in row['source_text']), data['evidence'][0])
                    claims = [{
                        'question_id': 'q_growth',
                        'claim_type': 'company_explanation',
                        'statement': statement,
                        'evidence_refs': [selected['ref']],
                        'limitations': ['仅为公司披露解释'],
                        'hypothesis': None,
                    }]
                value = {
                    'schema_version': 'investigation-analysis.1',
                    'input_hash': data['input_hash'],
                    'action': 'final',
                    'claims': claims,
                    'search': None,
                }
        else:
            self.reviewer_calls += 1
            decision = 'reject' if self.mode == 'reject' else 'accept'
            if self.mode == 'revise' and self.reviewer_calls == 1:
                decision = 'revise'
            value = {
                'schema_version': 'investigation-review.1',
                'claims_hash': data['claims_hash'],
                'decisions': [{
                    'claim_id': claim['claim_id'],
                    'decision': decision,
                    'reason_code': ('evidence_supported' if decision == 'accept'
                                    else 'unsupported_or_incomplete'),
                } for claim in data['claims']],
            }
        return {
            'model': self.model,
            'message': {'role': 'assistant', 'content': json.dumps(value, ensure_ascii=False)},
            'finish_reason': 'stop',
            'usage': None,
        }


def synthetic_inputs(with_evidence=True):
    if with_evidence:
        raw = (b'<html><body><h1>Item 7 Discussion</h1>'
               b'<p>Revenue increased as enterprise demand improved.</p>'
               b'<p>However, customer concentration remains a risk.</p>'
               b'<p>Management attributed the change to enterprise demand.</p>'
               b'<h1>Item 8 Financial Statements</h1>'
               b'<p>Amounts in millions USD.</p></body></html>')
    else:
        raw = b'<html><body><h1>Item 7 Discussion</h1><p>General corporate information.</p></body></html>'
    document = parse_document(raw, hashlib.sha256(raw).hexdigest())
    manifest = {
        'document_sha256': document['document_sha256'],
        'company': 'Synthetic Co',
        'report_period': '2026-06-30',
        'parser_version': document['parser_version'],
    }
    snapshot = {
        'schema_version': 'history-analysis.1.0',
        'company': {'name': 'Synthetic Co'},
        'periods': [{'period_end': '2026-06-30', 'metrics': {'revenue_ttm': {
            'state': 'available', 'value_decimal': '100',
        }}}],
        'display_periods': ['2026-06-30'],
    }
    return snapshot, [document], [manifest]


def write_json(path, value):
    with path.open('x', encoding='utf-8', newline='\n') as file:
        json.dump(value, file, ensure_ascii=False, indent=2, sort_keys=True)
        file.write('\n')


def markdown(report):
    lines = [
        '# Synthetic Co 离线调查原型演示',
        '',
        '**离线 Mock 原型；输入为合成数据，不是真实公司研究、真实模型结果或生产报告。**',
        '',
        f"- 状态：`{report['status']}`",
        f"- 输入 SHA-256：`{report['input_hash']}`",
        f"- 证据 manifest SHA-256：`{report['evidence_manifest_hash']}`",
        f"- 内容 SHA-256：`{report['content_hash']}`",
        '',
        '## 研究问题',
        '',
    ]
    for question in report['questions']:
        lines.append(f"- `{question['question_id']}`（{question['status']}）：{question['text']}")
    lines += ['', '## 已接受 Claim', '']
    if not report['claims']:
        lines.append('无。未把被拒绝或仅表示未解决的草案发布为研究发现。')
    for claim in report['claims']:
        lines += [
            f"### {claim['claim_id']}：{claim['claim_type']}",
            '',
            claim['statement'],
            '',
            f"- 证据期间：{', '.join(claim['evidence_periods']) or '无'}",
            f"- 限制：{'；'.join(claim['limitations']) or '无'}",
            f"- 假设：{claim['hypothesis'] or '无'}",
            '- 证据位置：',
        ]
        lines.extend(f"  - `{ref}`" for ref in claim['evidence_refs'])
    lines += ['', '## 未解决事项', '']
    if not report['unresolved']:
        lines.append('无。')
    for item in report['unresolved']:
        lines.append(f"- {item['text']}：`{item['reason']}`")
    counts = report['tool_ledger']['counts']
    lines += [
        '',
        '## 实际执行账本',
        '',
        f"- 本地脚本节点回复：{report['model_calls']} 次（外部模型调用为 0）",
        f"- 工具总数：{counts['tools']}；搜索：{counts['searches']}；读取：{counts['reads']}",
        f"- 实读原文块：{report['evidence_coverage']['read_blocks']}",
        f"- 未读原文块：{report['evidence_coverage']['unread_blocks']}",
        '',
        '读取覆盖不代表语义完整性。M5 仍需对照证明证据支持、补查贡献、纠错与用户价值。',
        '',
    ]
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    stamp = dt.datetime.now(dt.UTC).strftime('%Y%m%dT%H%M%SZ')
    output = args.output or ROOT / 'artifacts' / 'validation' / f'm4-investigation-{stamp}'
    output.mkdir(parents=True, exist_ok=False)
    schema = json.loads((ROOT / 'contracts/schemas/investigation-report.schema.json').read_text(encoding='utf-8'))
    cases = ('normal', 'search_more', 'unresolved', 'reject', 'revise')
    summaries = []
    for case in cases:
        inputs = synthetic_inputs(with_evidence=case != 'unresolved')
        result = asyncio.run(run_investigation(*inputs, DemoModel(case)))
        report = result['report']
        jsonschema.validate(report, schema)
        case_dir = output / case
        case_dir.mkdir()
        write_json(case_dir / 'report.json', report)
        write_json(case_dir / 'replay.json', result['replay'])
        with (case_dir / 'report.md').open('x', encoding='utf-8', newline='\n') as file:
            file.write(markdown(report))
        saved_replay = json.loads((case_dir / 'replay.json').read_text(encoding='utf-8'))
        replayed = replay_investigation(saved_replay)
        if replayed['report'] != report:
            raise ValueError('REPLAY_REPORT_MISMATCH')
        summaries.append({
            'case': case,
            'status': report['status'],
            'model_calls': report['model_calls'],
            'accepted_claims': len(report['claims']),
            'unresolved_questions': len(report['unresolved']),
            'tool_counts': report['tool_ledger']['counts'],
            'content_hash': report['content_hash'],
            'replay_report_equal': True,
        })
    summary = {
        'schema_version': 'investigation-demo.1',
        'result': 'pass',
        'source_provenance': 'synthetic',
        'model_mode': 'mock',
        'external_model_calls': 0,
        'production_dispatch': False,
        'real_model_quality_validated': False,
        'cases': summaries,
    }
    write_json(output / 'summary.json', summary)
    files = []
    for path in sorted(output.rglob('*')):
        if path.is_file():
            files.append({'path': path.relative_to(output).as_posix(),
                          'sha256': hashlib.sha256(path.read_bytes()).hexdigest()})
    sources = []
    for relative in ('python/finrun_agent/investigation.py',
                     'python/finrun_data/sec_retrieval_v4.py',
                     'contracts/schemas/investigation-report.schema.json',
                     'scripts/run_investigation_demo.py'):
        path = ROOT / relative
        sources.append({'path': relative, 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()})
    write_json(output / 'manifest.json', {
        'schema_version': 'investigation-demo-manifest.1',
        'generated_at': stamp,
        'result': 'pass',
        'artifacts': files,
        'sources': sources,
    })
    print(json.dumps({'output': str(output), 'result': 'pass', 'cases': summaries}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
