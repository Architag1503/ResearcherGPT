"""Regression tests for IEEE figure conversion (Mermaid/ASCII -> TikZ), bottom captioning, and float validators."""

import sys
import unittest
from pathlib import Path

AI_SERVICE_DIR = Path(__file__).resolve().parents[2]
if str(AI_SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(AI_SERVICE_DIR))

from formatex.engine.figure_manager import ascii_diagram_to_tikz, mermaid_to_tikz
from formatex.engine.schema import CheckStatus
from formatex.validators.figure_validator import validate_figures


class TestFigures(unittest.TestCase):
    def test_hierarchical_ascii_avoids_spurious_sibling_edges(self):
        ascii_arch = """
   ┌────────────────────────────────────────────────────────┐
   │                  Next.js Client (UI)                   │
   └───────────────────────────┬────────────────────────────┘
                               │ HTTP / SSE
   ┌───────────────────────────▼────────────────────────────┐
   │             FastAPI Multi-Agent AI Service             │
   └───────┬───────────────────┬───────────────────┬────────┘
           │ Vector Search     │ Graph Queries     │ Cache
   ┌───────▼───────┐   ┌───────▼───────┐   ┌───────▼───────┐
   │    Qdrant     │   │  NetworkX/DB  │   │     Redis     │
   └───────────────┘   └───────────────┘   └───────────────┘
"""
        tikz, span_two = ascii_diagram_to_tikz(ascii_arch)
        self.assertTrue(span_two)
        self.assertIn("Qdrant", tikz)
        self.assertIn("NetworkX/DB", tikz)
        self.assertIn("Redis", tikz)
        # Sibling storage nodes must NOT have horizontal edges between each other
        self.assertNotIn(r"\draw [arrow] (n2) -- (n3);", tikz)
        self.assertNotIn(r"\draw [arrow] (n3) -- (n4);", tikz)
        self.assertIn(r"\draw [arrow] (n1) -- (n2);", tikz)
        self.assertIn(r"\draw [arrow] (n1) -- (n3);", tikz)
        self.assertIn(r"\draw [arrow] (n1) -- (n4);", tikz)

    def test_mermaid_flowchart_to_tikz(self):
        mmd = "graph LR\nA[Input Corpus] --> B[Chunk Encoder]\nB -->|Vectors| C[Qdrant Index]"
        tikz, _ = mermaid_to_tikz(mmd)
        self.assertIn(r"\begin{tikzpicture}", tikz)
        self.assertIn("Input Corpus", tikz)
        self.assertIn("Vectors", tikz)

    def test_figure_validator_catches_top_caption_or_overflow_width(self):
        bad_tex = r"""
\begin{figure}[!t]
\caption{Wrong caption above graphic.}
\includegraphics[width=1.25\columnwidth]{sample.png}
\end{figure}
"""
        items = validate_figures(bad_tex)
        self.assertEqual(items[0].status, CheckStatus.FAIL)
        self.assertIn("caption ABOVE graphic", items[0].message)


if __name__ == "__main__":
    unittest.main()
