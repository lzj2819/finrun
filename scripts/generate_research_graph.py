"""Regenerate the 2.8 research graph diagram from the compiled graph.

The diagram is derived from build_graph's real compiled topology, so code and
picture cannot drift. Regenerate after touching workflow.py:

  python scripts/generate_research_graph.py
"""
from __future__ import annotations

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'python'))

OUT = ROOT / 'docs/design/research28-graph.mmd'
HEADER = """# 2.8 研究图（自动生成，勿手改）

来源：`python/finrun_agent/research_v28/workflow.py` 的 `build_graph`。
重新生成：`python scripts/generate_research_graph.py`。
节点语义见 `NODES` 与 `node_for`：每个业务节点先经 `gate` 落检查点并取得 Go 许可，
再由同名 effect 执行；`accept_*` 节点结算模型回复。

```mermaid
"""
FOOTER = "```\n"


def main() -> int:
    from finrun_agent.research_v28.workflow import build_graph
    diagram = build_graph(None).get_graph().draw_mermaid()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(HEADER + diagram + FOOTER, encoding='utf-8')
    print('wrote', OUT, OUT.stat().st_size, 'bytes')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
