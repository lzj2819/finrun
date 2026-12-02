"""Source-first development references, independently of the lexical retriever.

These are agent-reviewed source snippets, pending human review. They are not
the 50-question gold set and cannot establish research quality by themselves.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from lxml import html

ROOT = Path(__file__).resolve().parents[1]
INPUT = ROOT / 'artifacts/validation/financial-evidence-development-20261028T073040Z'
OUTPUT = ROOT / 'docs/evaluation/financial-evidence-20261028/development-reference-snippets.json'
CASES = [
    ('AAPL', '0000320193-24-000123', 'Services net sales increased during 2024', 'services net sales advertising app store cloud', '2024财年，公司怎样解释服务净销售额变化？'),
    ('AAPL', '0000320193-25-000079', 'Services net sales increased during 2025', 'services net sales advertising app store cloud', '2025财年，公司怎样解释服务净销售额变化？'),
    ('AAPL', '0000320193-24-000123', 'effective tax rate for 2024 was higher compared', 'effective tax rate 2024 state aid decision', '2024财年，公司怎样解释有效税率较上年上升？'),
    ('AAPL', '0000320193-25-000079', 'effective tax rate for 2025 was lower compared', 'effective tax rate 2025 state aid decision', '2025财年，公司怎样解释有效税率较上年下降？'),
    ('MSFT', '0000950170-24-087843', 'Cash from operations increased $31.0 billion', 'cash operations customers financing investing fiscal 2024', '2024财年，公司怎样解释经营现金流增长，包含什么限定？'),
    ('MSFT', '0000950170-25-100235', 'Cash from operations increased $17.6 billion', 'cash operations customers suppliers employees income taxes fiscal 2025', '2025财年，公司怎样解释经营现金流增长，包含什么抵消因素？'),
    ('AAPL', '0000320193-25-000079', 'iPad net sales increased during 2025', 'ipad net sales air mini pro offset', '2025财年，iPad销售额增长有哪些抵消因素？'),
    ('AAPL', '0000320193-25-000079', 'Americas net sales increased during 2025', 'americas net sales currencies dollar unfavorable', '2025财年，美洲净销售额增长解释有什么外汇限定？'),
]


def main() -> None:
    records = []
    for ticker, accession, phrase, query, question in CASES:
        raw = (INPUT / ticker / (accession + '.html')).read_bytes()
        tree = html.fromstring(raw, parser=html.HTMLParser(encoding='utf-8'))
        candidates = []
        for element in tree.xpath('//p|//div[not(div) and not(table)]'):
            text = ' '.join(' '.join(element.itertext()).split())
            if phrase in text and len(text) < 3000:
                candidates.append((element, text))
        if len(candidates) != 1:
            raise ValueError(f'{accession}: expected one independent snippet, found {len(candidates)}')
        element, text = candidates[0]
        records.append({'id': f'dev-source-{len(records)+1:02d}', 'ticker': ticker, 'accession': accession, 'document_sha256': hashlib.sha256(raw).hexdigest(), 'question_zh': question, 'query': query, 'source_text': text, 'lxml_xpath': tree.getroottree().getpath(element), 'reviewer_kind': 'independent_parent_agent_source_read', 'human_review_status': 'pending', 'interpretation_boundary': '仅转述公司披露的解释，必须保留抵消因素及限定；不证明独立因果。'})
    result = {'version': 'development-source-reference.1', 'split': 'development', 'status': 'agent_source_checked_pending_human_review', 'use': 'local retrieval diagnostic only; not the 50-question research-quality denominator', 'items': records}
    with OUTPUT.open('x', encoding='utf-8') as file:
        json.dump(result, file, ensure_ascii=False, indent=2)
    print(json.dumps({'references': len(records), 'output': str(OUTPUT)}))


if __name__ == '__main__':
    main()
