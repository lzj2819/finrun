"""生成明确标注的合成冻结证据 canary 输入；不联网、不调用模型。"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'python'))
sys.path.insert(0, str(ROOT))

from tests.python.test_investigation_v1 import fixture
from finrun_agent.investigation_v1.effects import projection


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / 'contracts/fixtures/investigation_canary_input.json')
    args = parser.parse_args()
    output = args.output if args.output.is_absolute() else ROOT / args.output
    value = fixture()
    value['provenance']['source_mode'] = 'sample'
    value['provenance']['source_registry'] = [{'kind': 'synthetic_controlled_fixture', 'url': 'https://example.invalid/filing'}]
    for manifest in value['manifests']:
        manifest['source']['provenance'] = 'sample'
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')
    projection(value)
    # 本脚本只重建自己维护的确定性合成 fixture；真实输入适配器使用独占创建。
    with output.open('w', encoding='utf-8', newline='\n') as file:
        file.write(raw.decode('utf-8') + '\n')
    print(output.relative_to(ROOT))


if __name__ == '__main__':
    main()
