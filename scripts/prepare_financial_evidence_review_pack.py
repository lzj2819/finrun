"""Package source-first human review materials without models or publication."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[1]
EVAL = ROOT / 'docs/evaluation/financial-evidence-20261028'


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    corpus = json.loads((EVAL / 'document-corpus.v1.json').read_text(encoding='utf-8'))
    questions = json.loads((EVAL / 'questions.json').read_text(encoding='utf-8'))
    for question in questions['items']:
        docs = sorted([d for d in corpus['items'] if d['cik'] == question['cik']], key=lambda d: d['fiscal_year'])
        assert len(docs) == 2
        question.update(report_periods=[d['report_period'] for d in docs], documents=docs,
                        category='numeric' if question['id'].endswith(('Q01', 'Q02', 'Q03', 'Q07')) else 'evidence',
                        annotation_origin=None, annotator=None, reviewer=None, required_evidence_sets=None,
                        acceptable_wording=None, prohibited_inferences=None, expected_abstention=None,
                        disagreement_history=[], reviewed_at=None)
    questions.update(version='human-review-template.1', status='pending_user_designated_reviewer',
                     completion_warning='No annotation or review is automatically complete; one-person review is not independent human double review.')
    (args.output / 'annotation-template.json').write_text(json.dumps(questions, ensure_ascii=False, indent=2), encoding='utf-8')
    readme = '''# 财报原文研究：人工审阅包

本包交给用户指定的复核者，不自动发送给任何人。当前是来源及实验材料，未进行真实模型验收，不具正式发布资格。

请先独立阅读原件并填写50题的答案、实际期间、全部必要证据及限定/反证、可接受措辞、禁止推断、理由、标注者与复核者；然后再查看任何分析演示。不要根据未来B/C结果反向修改金标。不能确认应注明缺口，未读不等于未披露。

开发集：Apple、Microsoft、NVIDIA共30题；保留集：Amazon、Costco共20题。保留集的答案和评判在开发参数冻结前不要反馈给构建者。研究分析、标注、复核应分别记录身份与时间；只有一人时照实标单人，不写成独立双审。

annotation-template.json 的答案和审核状态均待填写。required_evidence_sets 保存一个或多个完整可接受证据集合；每项证据应绑定accession、raw_sha256、DOM/字符位置和原文引文，跨块联合证据不能只记一个命中。程序计算数值、公司披露解释、跨证据综合与待核实分别标注，不把相关性当原因。程序字段parent_net_profit与net_profit不能混用。

source-reference-snippets.json 是8条主代理独立核对原文的开发参考，不是完整金标，也不是人工双审结果。原始HTML按 .html.source.txt 保存，字节不变；文件名改变是为了默认以文本打开，哈希与document-corpus.json一致。可通过清单中的SEC官网链接阅读官方原文。原始HTML、manifest和原始索引之间的路径映射见pack-index.json。

本包没有模型输出或测试集得分；不包含私有身份配置、模型密钥、生产配置或历史验收账本。请另存填写结果和分歧记录，不覆盖冻结原件或已有失败。任何付费模型验收仍需单独冻结版本、载荷、scope和具体额度后获准。
'''
    (args.output / 'README.md').write_text(readme, encoding='utf-8')
    entries = []
    def add(archive: zipfile.ZipFile, payload: bytes, name: str, original: str | None = None) -> None:
        archive.writestr(name, payload)
        entries.append({'archive_path': name, 'original_path': original, 'bytes': len(payload), 'sha256': hashlib.sha256(payload).hexdigest()})
    archive_path = args.output / 'financial-evidence-review-pack.zip'
    with zipfile.ZipFile(archive_path, 'x', compression=zipfile.ZIP_DEFLATED) as archive:
        for name in ('README.md', 'annotation-template.json'):
            add(archive, (args.output / name).read_bytes(), name)
        add(archive, (EVAL / 'document-corpus.v1.json').read_bytes(), 'document-corpus.json')
        add(archive, (EVAL / 'development-reference-snippets.json').read_bytes(), 'source-reference-snippets.json')
        add(archive, (ROOT / 'docs/implementation/financial-evidence-phase0-20261028.md').read_bytes(), 'phase0-specification.md')
        for item in corpus['items']:
            raw_path, manifest_path = ROOT / item['raw_path'], ROOT / item['manifest_path']
            raw = raw_path.read_bytes()
            assert hashlib.sha256(raw).hexdigest() == item['raw_sha256']
            manifest_raw = manifest_path.read_bytes()
            assert hashlib.sha256(manifest_raw).hexdigest() == item['manifest_sha256']
            manifest = json.loads(manifest_raw)
            prefix = 'sources/' + item['split'] + '/' + item['ticker'] + '/'
            add(archive, raw, prefix + raw_path.name + '.source.txt', str(raw_path.relative_to(ROOT)))
            add(archive, manifest_raw, prefix + manifest_path.name, str(manifest_path.relative_to(ROOT)))
            index = raw_path.parent / ('submissions-' + item['source_index_sha256'] + '.json')
            add(archive, index.read_bytes(), prefix + item['accession'] + '-submissions.json', str(index.relative_to(ROOT)))
        index_value = {'version': 'review-pack.1', 'entries': entries, 'model_calls': 0, 'review_status': 'pending'}
        archive.writestr('pack-index.json', json.dumps(index_value, ensure_ascii=False, indent=2))
    # Re-read every member to verify the actual package, not merely intended inputs.
    with zipfile.ZipFile(archive_path) as archive:
        for entry in entries:
            assert hashlib.sha256(archive.read(entry['archive_path'])).hexdigest() == entry['sha256']
    result = {'version': 'review-pack.1', 'archive': str(archive_path), 'archive_sha256': hashlib.sha256(archive_path.read_bytes()).hexdigest(),
              'questions': len(questions['items']), 'source_documents': len(corpus['items']), 'members_verified': len(entries),
              'human_review_status': 'pending_user_designated_reviewer', 'model_calls': 0, 'network_requests': 0}
    (args.output / 'package-verification.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(result))


if __name__ == '__main__':
    main()
