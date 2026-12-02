"""The committed 2.8 graph diagram must match the compiled graph."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'python'))

ROOT = Path(__file__).resolve().parents[2]
DIAGRAM = ROOT / 'docs/design/research28-graph.mmd'
HEADER_END = '```mermaid\n'
FOOTER = '```'


class GraphDiagramTests(unittest.TestCase):
    def test_diagram_matches_compiled_graph(self):
        text = DIAGRAM.read_text(encoding='utf-8')
        start = text.index(HEADER_END) + len(HEADER_END)
        end = text.rindex(FOOTER)
        from finrun_agent.research_v28.workflow import NODES, build_graph
        diagram = build_graph(None).get_graph().draw_mermaid()
        self.assertEqual(text[start:end], diagram,
                         'docs/design/research28-graph.mmd diverges from build_graph; '
                         'regenerate with scripts/generate_research_graph.py')
        for node in NODES:
            self.assertIn(node, diagram)
        self.assertIn('gate', diagram)


if __name__ == '__main__':
    unittest.main()
