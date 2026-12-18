"""Regression tests for IEEE equations: AMS wrapping, wide splitting, brace/dollar validation."""

import sys
import unittest
from pathlib import Path

AI_SERVICE_DIR = Path(__file__).resolve().parents[2]
if str(AI_SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(AI_SERVICE_DIR))

from formatex.engine.equation_manager import build_equation_asset, render_equation_latex
from formatex.engine.schema import CheckStatus
from formatex.validators.equation_validator import validate_equations


class TestEquations(unittest.TestCase):
    def test_wide_equation_splits_cleanly_without_resizebox(self):
        raw = r"\mathcal{L}(\theta) = \alpha \sum_{i=1}^{N} \log P(y_i | x_i; \theta) + \beta \sum_{j=1}^{M} \|W_j\|_F^2 - \gamma \mathbb{E}_{z}[q(z)] \tag{1}"
        asset = build_equation_asset(raw, 1)
        self.assertTrue(asset.is_wide)
        tex = render_equation_latex(asset)
        self.assertIn(r"\begin{equation}", tex)
        self.assertIn(r"\begin{aligned}", tex)
        self.assertNotIn(r"\tag{", tex)
        self.assertNotIn(r"\resizebox", tex)

        items = validate_equations(r"\begin{document}" + tex + r"\end{document}")
        self.assertEqual(items[0].status, CheckStatus.PASS)

    def test_validator_rejects_raw_double_dollar_and_unbalanced_braces(self):
        bad = r"\begin{document} $$x = y + z$$ \begin{equation} a = \frac{1}{2 \end{equation} \end{document}"
        items = validate_equations(bad)
        self.assertEqual(items[0].status, CheckStatus.FAIL)

    def test_prewrapped_aligned_times_product_rewraps_for_single_column(self):
        raw = (
            r"\begin{aligned} "
            r"\text{System Architecture} &= \text{Meta-Programming Module} \times \text{Agent Workflow Optimization Module} \times \text{Web Search Agent Optimization Module} \\ "
            r"&= \left( \sum_{i=1}^{n} \text{Meta-Program}_{i} \right) \times \left( \sum_{j=1}^{m} \text{Meta-Tool}_{j} \right) \times \left( \sum_{k=1}^{p} \text{Web Search Agent}_{k} \right) "
            r"\end{aligned}"
        )
        asset = build_equation_asset(raw, 2)
        tex = render_equation_latex(asset)
        self.assertGreaterEqual(tex.count(r"\\"), 3)
        self.assertNotIn(r"\left(", tex)
        items = validate_equations(r"\begin{document}" + tex + r"\end{document}")
        self.assertEqual(items[0].status, CheckStatus.PASS)


if __name__ == "__main__":
    unittest.main()
