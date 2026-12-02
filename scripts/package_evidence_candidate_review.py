"""Package filled, source-backed candidate cards for a designated reviewer."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('candidate_directory', type=Path)
    parser.add_argument('output_directory', type=Path)
    args = parser.parse_args()
    candidate_raw = (args.candidate_directory / 'candidates.json').read_bytes()
    candidates = json.loads(candidate_raw)
    form = json.loads((args.candidate_directory / 'review-template.json').read_text(encoding='utf-8'))
    corpus_path = ROOT / 'docs/evaluation/financial-evidence-20261028/document-corpus.v1.json'
    schema_path = ROOT / 'contracts/schemas/evidence-candidate-annotations.experimental.schema.json'
    corpus = json.loads(corpus_path.read_text(encoding='utf-8'))
    assert form['candidate_bundle_sha256'] == sha(candidate_raw)
    assert form['corpus_sha256'] == sha(corpus_path.read_bytes())
    assert form['schema_sha256'] == sha(schema_path.read_bytes())
    assert len(candidates['items']) == 20 and all(c['human_review'] == 'pending' for c in candidates['items'])
    args.output_directory.mkdir(parents=True, exist_ok=False)
    guide = '''# 两家公司20题：候选答案审阅包

先打开 review-cards.md。每题已有候选答案、完整原文引用、实际期间、单位依据、限定条件和不能下的结论；不再是空白题库。

请由用户指定的复核者对照原件逐题选择 accept（接受）、edit（修订）或 reject（拒绝），填写 review-template.json 中的姓名/标识、含时区的时间及理由。edit还需填写修订答案和证据变更说明（未变也注明），reject必须填写原因。请另存为 review-returned.json，不覆盖冻结候选和原件。可分批填写；校验程序会把未填部分保留为pending。

请重点检查：原文是否支持中文转述；抵消因素是否保留；有没有遗漏重要变化；两个年度及重列后的比较口径是否混淆；哪些问题只能确认部分事实。不能仅凭候选措辞或程序核验结果勾选接受。候选来自程序及Agent，尚不是人工金标，复核方式应照实记录为“人工复核Agent候选”，不能冒称盲标或独立双人标注。

数值变化使用既有程序计算；其他披露数字只是原文引用。parent_net_profit与缺失的net_profit分开，不能互换。Microsoft原文四舍五入的15%与程序精算14.93%可以同时成立，需保留精度来源。分部信息重列也不等于合并报表错报重述。

sources目录只含Apple/Microsoft四份冻结原件，以.html.source.txt后缀保存，原始字节未改。可搜索原文、对照DOM和SEC官方链接；默认不执行原页面HTML。manifest与原始submissions也在相应目录，哈希映射见pack-index.json。保留测试公司的原文和答案不放入本包。

模板绑定候选、语料清单和合同三个SHA。接收端会拒绝错版本、重复/未知题、缺少修订详情等记录；格式校验通过不代表已经认证复核者身份，也不会自动批准金标或发布报告。

本轮无新联网、付费模型、生产操作或旧验收额度使用。技术诊断和复核结果分别保存；检索诊断不属于研究准确率。
'''
    entries = []
    zip_path = args.output_directory / 'evidence-candidate-review-20.zip'
    def add(archive, payload, name, original=None):
        archive.writestr(name, payload)
        entries.append({'path': name, 'original_path': original, 'bytes': len(payload), 'sha256': sha(payload)})
    with zipfile.ZipFile(zip_path, 'x', compression=zipfile.ZIP_DEFLATED) as archive:
        add(archive, guide.encode('utf-8'), 'README.md')
        for filename in ('candidates.json', 'review-cards.md', 'review-template.json', 'validation.json'):
            add(archive, (args.candidate_directory / filename).read_bytes(), filename)
        add(archive, corpus_path.read_bytes(), 'document-corpus.json')
        add(archive, schema_path.read_bytes(), 'candidate-schema.json')
        accessions = {e['accession'] for c in candidates['items'] for e in c['evidence']}
        selected = [d for d in corpus['items'] if d['accession'] in accessions]
        assert len(selected) == 4 and {d['ticker'] for d in selected} == {'AAPL', 'MSFT'}
        for document in selected:
            raw_path = ROOT / document['raw_path']
            manifest_path = ROOT / document['manifest_path']
            assert sha(raw_path.read_bytes()) == document['raw_sha256']
            assert sha(manifest_path.read_bytes()) == document['manifest_sha256']
            index = raw_path.parent / ('submissions-' + document['source_index_sha256'] + '.json')
            assert sha(index.read_bytes()) == document['source_index_sha256']
            prefix = 'sources/' + document['ticker'] + '/'
            add(archive, raw_path.read_bytes(), prefix + raw_path.name + '.source.txt', document['raw_path'])
            add(archive, manifest_path.read_bytes(), prefix + manifest_path.name, document['manifest_path'])
            add(archive, index.read_bytes(), prefix + document['accession'] + '-submissions.json')
        archive.writestr('pack-index.json', json.dumps({'version': 'candidate-review-pack.1', 'candidate_sha256': sha(candidate_raw), 'entries': entries}, ensure_ascii=False, indent=2))
    with zipfile.ZipFile(zip_path) as archive:
        assert archive.testzip() is None
        assert len(archive.namelist()) == len(set(archive.namelist()))
        for entry in entries:
            assert sha(archive.read(entry['path'])) == entry['sha256']
        assert archive.read('candidates.json') == candidate_raw
    (args.output_directory / 'README.md').write_text(guide, encoding='utf-8')
    result = {'version': 'candidate-review-pack.1', 'archive': str(zip_path), 'archive_sha256': sha(zip_path.read_bytes()), 'candidate_sha256': sha(candidate_raw), 'questions': 20, 'source_documents': 4, 'verified_members': len(entries), 'human_review': 'pending', 'network_requests': 0, 'paid_model_calls': 0}
    (args.output_directory / 'package-verification.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(result))


if __name__ == '__main__':
    main()
