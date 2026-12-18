"""Regression tests for IEEEtran BibTeX manager, citation linking, and validator checks."""

import sys
import unittest
from pathlib import Path

AI_SERVICE_DIR = Path(__file__).resolve().parents[2]
if str(AI_SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(AI_SERVICE_DIR))

from formatex.engine.bibliography_manager import (
    deduplicate_references,
    render_bibtex_file,
    rewrite_numeric_citations_to_bibtex,
)
from formatex.engine.schema import CheckStatus
from formatex.validators.reference_validator import validate_references


class TestBibliography(unittest.TestCase):
    def test_dedup_strip_internal_r2_and_no_fabricated_doi(self):
        refs = [
            "Jiale Han et al. (2021). RAG Meets Temporal Graphs. *Academic Proceedings*. https://10daf380.r2.cloudflarestorage.com/researcher-gpt/uploads/123.pdf",
            "[1] Jiale Han et al. (2021). RAG Meets Temporal Graphs. *Academic Proceedings*.",  # duplicate
            'T. Ni, "StepChain GraphRAG," IEEE Trans. Knowl. Data Eng., pp. 12-24, 2025. doi: 10.1109/TKDE.2025.12345',
        ]
        recs = deduplicate_references(refs)
        self.assertEqual(len(recs), 2)
        self.assertEqual(recs[0].url, "")
        self.assertEqual(recs[0].doi, "")  # must not fabricate DOIs
        self.assertEqual(recs[1].doi, "10.1109/TKDE.2025.12345")

        bib = render_bibtex_file(recs)
        self.assertIn("@inproceedings{ref_1,", bib)
        self.assertIn("year = {2021}", bib)
        self.assertIn("doi = {10.1109/TKDE.2025.12345}", bib)

    def test_numeric_citation_range_rewriting_and_validation(self):
        recs = deduplicate_references(["A. One (2020). Paper One.", "B. Two (2021). Paper Two."])
        rewritten, unres = rewrite_numeric_citations_to_bibtex("As seen in [1, 2] and [1]-[2], performance improves.", recs)
        self.assertEqual(unres, [])
        self.assertIn(r"\cite{ref_1,ref_2}", rewritten)

        tex = r"\bibliographystyle{IEEEtran}\bibliography{references} Test \cite{ref_99}."
        items = validate_references(tex, render_bibtex_file(recs))
        self.assertTrue(any(it.name == "citation_linkage" and it.status == CheckStatus.FAIL for it in items))

    def test_math_interval_zero_one_and_double_dash_ranges(self):
        recs = deduplicate_references(["A. One (2020). P1.", "B. Two (2021). P2.", "C. Three (2022). P3."])
        txt = r"Let $\rho(q) \in [0, 1]$ and $\mathbf{x} \in [1, 2]$. Studies [1]--[3] confirm this."
        rewritten, unres = rewrite_numeric_citations_to_bibtex(txt, recs)
        self.assertEqual(unres, [])
        self.assertIn(r"$\rho(q) \in [0, 1]$", rewritten)
        self.assertIn(r"$\mathbf{x} \in [1, 2]$", rewritten)
        self.assertIn(r"\cite{ref_1,ref_2,ref_3}", rewritten)


if __name__ == "__main__":
    unittest.main()
