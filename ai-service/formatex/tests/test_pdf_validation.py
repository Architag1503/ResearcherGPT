"""End-to-end IEEE compilation, PyMuPDF/pdfplumber layout validation, and bounded auto-correction tests."""

import sys
import unittest
from pathlib import Path

import fitz

AI_SERVICE_DIR = Path(__file__).resolve().parents[2]
if str(AI_SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(AI_SERVICE_DIR))

from formatex.engine.auto_corrector import compile_and_validate_ieee
from formatex.engine.compilation_manager import locate_tex_compiler
from formatex.engine.schema import CheckStatus
from formatex.engine.template_manager import resolve_ieee_profile
from formatex.validators.margin_validator import validate_pdf_margins
from formatex.validators.overflow_validator import validate_pdf_overflow_and_blanks


def _make_rich_ieee_manuscript():
    return {
        "title": "Hybrid Knowledge-Graph Retrieval for Reliable Multi-Hop Scientific Synthesis",
        "authors": [
            {"name": "Archit Gupta", "department": "Dept. of AI & DS", "affiliation": "VIPS-TC", "email": "archit@vips.edu", "membership": "Member, IEEE"},
            {"name": "Priya Verma", "department": "Dept. of CSE", "affiliation": "IIT Delhi", "email": "priya@iitd.ac.in", "membership": "Senior Member, IEEE"},
        ],
        "sections": [
            {
                "title": "Abstract",
                "content": "Multi-hop academic synthesis requires grounding neural representations in structured citation graphs. We evaluate a hybrid scoring architecture across heterogeneous scientific corpora.",
            },
            {
                "title": "Keywords",
                "content": "GraphRAG, Multi-Hop Question Answering, Academic Retrieval, IEEEtran",
            },
            {
                "title": "1. Introduction",
                "content": (
                    "Scientific literature expands exponentially, overwhelming single-step dense retrieval pipelines [1]. "
                    "While graph-augmented models improve entity connectivity [2], uncalibrated scoring across modalities remains a persistent bottleneck in high-precision synthesis workflows.\n\n"
                    "Conventional vector-only retrieval treats each document passage in isolation and misses relational bridge entities required for multi-hop reasoning. "
                    "Conversely, purely symbolic graph traversal struggles when noisy entity linking fragments recall across heterogeneous scholarly domains.\n\n"
                    "To overcome both limitations, we formulate a principled probabilistic fusion model verified across standard multi-hop academic benchmarks, establishing strict template fidelity."
                ),
            },
            {
                "title": "2. Related Work",
                "content": (
                    "Dense passage retrieval encodes queries and chunks into shared metric spaces, offering low-latency approximate nearest-neighbor recall [1]. "
                    "Structured knowledge graph frameworks augment retrieval with explicit multi-hop neighborhood aggregation and community summaries [2].\n\n"
                    "Recent hybrid frameworks demonstrate strong accuracy gains when fusing semantic vectors with graph walks, yet frequently exhibit runtime inconsistency and uncalibrated citation attribution."
                ),
            },
            {
                "title": "3. Methodology & Complex Equations",
                "content": (
                    "Let $G = (V, E)$ denote the citation graph connecting candidate passages and scholarly entities. The multi-hop relevance score is governed by:\n\n"
                    "$$S(q, v) = \\lambda_1 \\cos(\\mathbf{e}_q, \\mathbf{e}_v) + \\lambda_2 \\sum_{u \\in \\mathcal{N}(v)} \\gamma^{d(u,v)} \\cos(\\mathbf{e}_q, \\mathbf{e}_u) + \\lambda_3 \\text{PR}(v)$$\n\n"
                    "where $\\lambda_1 + \\lambda_2 + \\lambda_3 = 1$ balances semantic alignment, decayed multi-hop neighborhood support, and topological PageRank centrality across retrieved subgraphs."
                ),
            },
            {
                "title": "4. Experimental Evaluation & Wide Tables",
                "content": (
                    "We evaluate zero-shot and fine-tuned multi-hop accuracy on three established reasoning suites under fixed token budgets. Results are summarized in Table I below.\n\n"
                    "Table I: Master Quantitative Comparison Across Multi-Hop Benchmarks\n"
                    "| Framework | HotpotQA EM | MuSiQue F1 | 2WikiMQA F1 | Mean Latency (ms) | Citation Grounding (%) |\n"
                    "| :--- | :---: | :---: | :---: | :---: | :---: |\n"
                    "| BM25 Lexical | 41.2 | 35.8 | 44.1 | 38 | 72.5 |\n"
                    "| Dense DPR | 58.6 | 49.3 | 61.0 | 115 | 81.2 |\n"
                    "| Proposed Hybrid | 74.9 | 68.1 | 79.3 | 142 | 96.4 |\n\n"
                    "Across every evaluation suite, hybrid graph-vector fusion achieves consistent exact-match improvements without violating per-query latency constraints."
                ),
            },
            {
                "title": "5. Conclusion",
                "content": "Bounded fusion consistently improves multi-hop factual grounding while adhering strictly to IEEE layout constraints.",
            },
        ],
        "references": [
            'J. Han et al., "RAG Meets Temporal Graphs," Proc. Conf. Empirical Methods, pp. 101-112, 2021.',
            'T. Ni et al., "StepChain GraphRAG for Multi-Hop QA," IEEE Trans. Knowl. Data Eng., vol. 37, no. 2, pp. 400-415, 2025.',
        ],
    }


class TestPDFValidation(unittest.TestCase):
    def test_synthetic_clipped_pdf_fails_margin_validator(self):
        doc = fitz.open()
        page = doc.new_page(width=612, height=792)  # US Letter
        # Deliberately overflow text past right margin at x=595pt
        page.insert_text((585, 100), "OVERFLOWING TEXT PAST RIGHT MARGIN", fontsize=11)
        prof, _ = resolve_ieee_profile(publication_type="ieee_conference")
        items = validate_pdf_margins(doc, prof)
        doc.close()
        self.assertTrue(any(it.name == "pdf_margin_bounds" and it.status == CheckStatus.FAIL for it in items))

    def test_synthetic_blank_page_fails_overflow_validator(self):
        doc = fitz.open()
        doc.new_page(width=612, height=792)  # completely empty page
        prof, _ = resolve_ieee_profile(publication_type="ieee_conference")
        items = validate_pdf_overflow_and_blanks(doc, prof)
        doc.close()
        self.assertEqual(items[0].status, CheckStatus.FAIL)

    def test_synthetic_overlapping_prose_fails_overflow_validator(self):
        doc = fitz.open()
        page = doc.new_page(width=612, height=792)
        page.insert_text((60, 120), "First prose paragraph overlapping vertically.", fontsize=10)
        page.insert_text((65, 122), "Colliding second line drawn directly over it.", fontsize=10)
        prof, _ = resolve_ieee_profile(publication_type="ieee_conference")
        items = validate_pdf_overflow_and_blanks(doc, prof)
        doc.close()
        self.assertEqual(items[0].status, CheckStatus.FAIL)
        self.assertIn("Overlapping", items[0].message)

    def test_full_end_to_end_compilation_conference_and_transactions(self):
        eng, _ = locate_tex_compiler()
        if not eng:
            self.skipTest("No local LaTeX compiler available.")

        manuscript = _make_rich_ieee_manuscript()
        for pid in ("ieee_conference", "ieee_transactions"):
            with self.subTest(profile=pid):
                prof, _ = resolve_ieee_profile(publication_type=pid, strict=True)
                out = compile_and_validate_ieee(manuscript, prof, max_retries=3)
                if not out.pdf_bytes and any("dns error" in e.lower() for e in out.validation_report.errors):
                    self.skipTest("Tectonic bundle cache inaccessible inside network-isolated sandbox.")
                self.assertIsNotNone(out.pdf_bytes)
                self.assertGreater(len(out.pdf_bytes), 10000)
                rpt = out.validation_report
                self.assertEqual(rpt.compilation_status, CheckStatus.PASS)
                self.assertEqual(rpt.pdf_validation_status, CheckStatus.PASS)
                self.assertEqual(rpt.overall_status, CheckStatus.PASS, f"Unexpected errors/warnings: {rpt.errors} {rpt.unresolved_warnings}")


if __name__ == "__main__":
    unittest.main()
