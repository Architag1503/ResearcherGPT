"""Regression tests for IEEE booktabs + tabularx tables, top captions, and wide table* promotion."""

import sys
import unittest
from pathlib import Path

AI_SERVICE_DIR = Path(__file__).resolve().parents[2]
if str(AI_SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(AI_SERVICE_DIR))

from formatex.engine.schema import CheckStatus
from formatex.engine.table_manager import parse_markdown_table, render_table_latex
from formatex.validators.table_validator import validate_tables


class TestTables(unittest.TestCase):
    def test_wide_six_column_table_promotes_to_table_star_with_top_caption(self):
        md = """
| Method | Dataset A | Dataset B | Latency (ms) | Memory (GB) | F1 Score |
| :--- | :---: | :---: | :---: | :---: | :---: |
| Baseline Sparse | 61.2 | 58.4 | 120 | 4.2 | 0.61 |
| GraphFusion-RAG (Ours) | 89.4 | 86.7 | 140 | 5.1 | 0.89 |
"""
        asset = parse_markdown_table(md, "tbl_1", "Master Ablation Benchmark")
        self.assertIsNotNone(asset)
        self.assertTrue(asset.span_two_columns)
        tex = render_table_latex(asset, lambda x: x)
        self.assertIn(r"\begin{table*}[!t]", tex)
        self.assertIn(r"\begin{tabularx}{\textwidth}", tex)
        self.assertNotIn(r"\resizebox", tex)  # never shrink table text illegally
        self.assertLess(tex.find(r"\caption{"), tex.find(r"\begin{tabularx}"))

        items = validate_tables(tex)
        self.assertEqual(items[0].status, CheckStatus.PASS)

    def test_table_validator_rejects_bottom_caption(self):
        bad_tex = r"""
\begin{table}[!t]
\begin{tabular}{lc}
\toprule A & B \\ \bottomrule
\end{tabular}
\caption{Invalid Bottom Caption}
\end{table}
"""
        items = validate_tables(bad_tex)
        self.assertEqual(items[0].status, CheckStatus.FAIL)


if __name__ == "__main__":
    unittest.main()
