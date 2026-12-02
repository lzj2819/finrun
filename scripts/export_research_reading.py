"""Explicit local reading copy; never replaces or re-reviews a published report."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'python'))
from finrun_agent.research_v28.reading import build_reading
from finrun_agent.research_v28.markdown import bundle, reading_markdown


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('new_output_directory', type=Path)
    parser.add_argument("--reader-version", choices=("1.0", "2.0"), default="1.0")
    args = parser.parse_args()
    raw = args.source.read_bytes()
    if len(raw) > 4 << 20:
        raise SystemExit('Report exceeds the existing export bound')
    report = json.loads(raw)
    if report.get('schema_version') not in ('history-report.2.7', 'history-report.2.8'):
        raise SystemExit('Only a versioned structured report is supported')
    if args.reader_version == '2.0':
        from finrun_agent.research_v28.reader import build_reader
        report['reading'] = build_reader(report)
    elif 'reading' not in report:
        report['reading'] = build_reading(report)
    target = args.new_output_directory.resolve()
    target.mkdir(parents=True, exist_ok=False)
    label = '> 派生阅读副本：只重组原获准内容，未调用模型或重新审查，不能替代原发布记录。\n\n'
    (target/'report.md').write_text(label + reading_markdown(report, report['reading']), encoding='utf-8', newline='\n' if args.reader_version == '2.0' else None)
    (target/'source-report.json').write_bytes(raw)
    (target/'reading.json').write_text(json.dumps(report['reading'], ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    (target/'reading.zip').write_bytes(bundle(report, prefix=label))
    for chart in report['reading']['charts']:
        file = target/chart['asset_name']
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(chart['svg'], encoding='utf-8')
        if args.reader_version == '2.0':
            (target/chart['mobile_asset_name']).write_text(chart['mobile_svg'], encoding='utf-8')
    (target/'manifest.json').write_text(json.dumps({'derived_reading_only':True,
        'source_sha256':hashlib.sha256(raw).hexdigest(), 'source_path':str(args.source.resolve()),
        'live_model_calls':0,'new_source_requests':0},ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(str(target))


if __name__ == '__main__':
    main()
