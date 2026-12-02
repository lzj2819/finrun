r"""Build the shared tri-language canonicalization vectors (附I #8).

The vectors pin CURRENT behavior (no JCS migration): Python
json.dumps(sort_keys, separators, ensure_ascii=False), Go agentJSON (integer
whitelist, literal UTF-8, \u00xx controls) and the browser readerCanonical
must all produce the identical bytes. Cases are constructed with chr() so the
source carries no literal control characters.

  python scripts/build_canonical_vectors.py   # writes contracts/fixtures/canonical-vectors.json
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'contracts/fixtures/canonical-vectors.json'


def canonical(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False)


def cases():
    yield 'integer', {'int': 1}
    yield 'negative', {'neg': -42}
    yield 'zero', {'zero': 0}
    yield 'non_ascii', {'zh': '说明'}
    yield 'control_char', {'ctrl': 'a' + chr(1) + 'b'}
    yield 'quote_backslash', {'esc': 'x"y\\z'}
    yield 'u2028', {'sep': 'x' + chr(0x2028) + 'y'}
    yield 'key_order_bmp', {'b': 2, 'a': 1, '十': 3, 'B': 4}
    yield 'nested', {'nested': {'z': [1, {'k': 'v'}]}}
    yield 'bool_null', {'bool': True, 'null': None}
    yield 'empty_string', {'empty': ''}
    yield 'empty_containers', {'list': [], 'object': {}}


def main() -> int:
    vectors = []
    for name, value in cases():
        vectors.append({'name': name, 'value': value,
                        'canonical_utf8_hex': canonical(value).encode('utf-8').hex()})
    out = {
        'schema_version': 'canonical-vectors.1',
        'note': 'Shared tri-language (Python/Go/JS) canonicalization vectors. The reading contract allows strings and integers only; floats are rejected before hashing anywhere. Keys are BMP-only: Go/Python sort by code point, JS by UTF-16 units — the two orders coincide on the BMP.',
        'cases': vectors,
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print('wrote', OUT, OUT.stat().st_size, 'bytes,', len(vectors), 'cases')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
