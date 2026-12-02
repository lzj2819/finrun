"""Prepare isolated offline browser input from a synthetic validated report."""
import argparse
import base64
from datetime import datetime, timezone
import gzip
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--fixture', required=True)
    args = parser.parse_args()
    fixture = (ROOT / args.fixture).resolve()
    assert fixture.is_relative_to(ROOT / 'artifacts/validation')
    original = (ROOT / 'artifacts/validation/agent-a25-browser-20261024T075238Z/browser-call.js').read_text('utf-8')
    prefix, rest = original.split(' const cfg=', 1)
    config_text, body = rest.split(';\n const ctx=', 1)
    config = json.loads(config_text)
    report = json.loads(fixture.read_text('utf-8'))['report']
    config['packed'] = base64.b64encode(gzip.compress(json.dumps(report, ensure_ascii=False).encode(), mtime=0)).decode()
    app = (ROOT / 'internal/runtimeapp/web/app.js').read_text('utf-8')
    terminal = 'Object.assign(errorNames, {RESEARCH_REVISION_UNCHANGED:' + app.split('Object.assign(errorNames, {RESEARCH_REVISION_UNCHANGED:', 1)[1].split('\n', 1)[0]
    context_line=next(line for line in app.splitlines() if line.startswith('Object.assign(errorNames, {RESEARCH_MODEL_CONTEXT_MISMATCH:'))
    config['script'] = 'const errorNames={};\n' + terminal + '\n' + context_line + '\n' + (ROOT / 'internal/runtimeapp/web/history-research.js').read_text('utf-8')
    config['css'] = (ROOT / 'internal/runtimeapp/web/style.css').read_text('utf-8')
    folder = ROOT / 'artifacts/validation' / ('agent-a27-browser-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
    folder.mkdir()
    config['folder'] = folder.as_posix()
    body = body.replace('2.5 结构化', '2.7 结构化')
    body = body.replace("return {result:'pass'", "const localized=await p.evaluate(()=>errorNames.RESEARCH_REVISION_UNCHANGED.includes('未改变')&&errorNames.RESEARCH_REVISION_UNRESOLVED.includes('未完成'));if(!localized)throw Error('missing localized stop reasons');\n return {localized_stop_reasons:localized,result:'pass'")
    body = body.replace("'legacy-2.2-compatible']", "'legacy-2.2-compatible','localized-stop-reasons']")
    script = prefix + ' const cfg=' + json.dumps(config, ensure_ascii=True) + ';\n const ctx=' + body
    (folder / 'browser-call.js').write_text(script, encoding='utf-8')
    (folder / 'input.json').write_text(json.dumps({'fixture': fixture.relative_to(ROOT).as_posix()}, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'browser_script': (folder / 'browser-call.js').as_posix(), 'folder': folder.relative_to(ROOT).as_posix()}))


if __name__ == '__main__':
    main()
