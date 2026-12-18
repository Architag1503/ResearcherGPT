"""Regression tests for IEEE Conference profile, structure normalization, override blocking, and multi-author layout."""

import sys
import unittest
from pathlib import Path

AI_SERVICE_DIR = Path(__file__).resolve().parents[2]
if str(AI_SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(AI_SERVICE_DIR))

from formatex.engine.document_normalizer import normalize_to_paper_content
from formatex.engine.latex_generator import generate_ieee_latex
from formatex.engine.layout_validator import run_full_ieee_validation
from formatex.engine.schema import CheckStatus
from formatex.engine.template_manager import AmbiguousProfileError, resolve_ieee_profile


class TestIEEEConference(unittest.TestCase):
    def test_ambiguous_strict_requires_clarification(self):
        with self.assertRaises(AmbiguousProfileError):
            resolve_ieee_profile("IEEE", publication_type=None, strict=True)

        prof, warn = resolve_ieee_profile("IEEE", publication_type=None, strict=False)
        self.assertEqual(prof.profile_id, "ieee_conference")
        self.assertIsNotNone(warn)

    def test_short_conference_paper_structure_and_override_stripping(self):
        manuscript = {
            "title": "Short Conference Prototype\tStudy",
            "authors": [
                {"name": "Alice Smith", "department": "CSE", "affiliation": "MIT", "email": "alice@mit.edu"},
                {"name": "Bob Jones", "department": "ECE", "affiliation": "Stanford", "email": "bob@stanford.edu"},
            ],
            "sections": [
                {"title": "Abstract", "content": "A compact study on retrieval models.\n\\usepackage{geometry}\n\\geometry{margin=0.2in}"},
                {"title": "Keywords", "content": "RAG, IEEE, Knowledge Graphs"},
                {"title": "I. I. INTRODUCTION", "content": "Prior art [1] introduced dense retrieval. \\vspace{-20pt}"},
                {"title": "II. Conclusion", "content": "Results validate reliability."},
            ],
            "references": [
                "A. Vaswani et al., \"Attention Is All You Need,\" NeurIPS, 2017."
            ],
        }
        profile, _ = resolve_ieee_profile(publication_type="ieee_conference", strict=True)
        ir = normalize_to_paper_content(manuscript, publication_profile=profile.profile_id)
        self.assertIn("Removed unauthorized geometry package import", ir.stripped_layout_overrides)
        self.assertNotIn("\t", ir.metadata.title)
        self.assertEqual(ir.sections[0].title.lower(), "introduction")

        latex, bib, _ = generate_ieee_latex(ir, profile)
        self.assertIn(r"\documentclass[conference]{IEEEtran}", latex)
        self.assertNotIn(r"\usepackage{geometry}", latex)
        self.assertNotIn(r"\vspace{-20pt}", latex)
        self.assertIn(r"\IEEEauthorblockN{Alice Smith}", latex)
        self.assertIn(r"\cite{ref_1}", latex)
        self.assertIn(r"\bibliographystyle{IEEEtran}", latex)

        rpt = run_full_ieee_validation(latex, profile, bib_text=bib, compiler_engine="none")
        self.assertEqual(rpt.checks["document_class"], CheckStatus.PASS)
        self.assertEqual(rpt.checks["typography"], CheckStatus.PASS)
        self.assertEqual(rpt.checks["headings"], CheckStatus.PASS)
        # PDF was not compiled in unit test mode -> must NOT falsely claim PASS for page_geometry
        self.assertEqual(rpt.compilation_status, CheckStatus.NOT_APPLICABLE)
        self.assertEqual(rpt.checks["page_geometry"], CheckStatus.NOT_APPLICABLE)

    def test_five_authors_multiple_affiliations_uses_refmark(self):
        manuscript = {
            "title": "Distributed Consensus in Multi-Agent Graphs",
            "authors": [
                {"name": "Author One", "affiliation": "Inst A"},
                {"name": "Author Two", "affiliation": "Inst B"},
                {"name": "Author Three", "affiliation": "Inst C"},
                {"name": "Author Four", "affiliation": "Inst B"},
                {"name": "Author Five", "affiliation": "Inst D"},
            ],
            "sections": [
                {"title": "Abstract", "content": "Multi-author coordination analysis."},
                {"title": "Keywords", "content": "Consensus, Graphs"},
                {"title": "1. Introduction", "content": "Opening section with long descriptive heading test."},
                {"title": "2. Very Long Technical Section Heading Evaluating Multi-Hop State Propagation Overhead", "content": "Section body."},
                {"title": "3. Conclusion", "content": "Concluding summary."},
            ],
            "references": [],
        }
        profile, _ = resolve_ieee_profile(publication_type="ieee_conference", strict=True)
        ir = normalize_to_paper_content(manuscript, publication_profile=profile.profile_id)
        latex, _, _ = generate_ieee_latex(ir, profile)
        self.assertIn(r"\IEEEauthorrefmark{1}", latex)
        self.assertIn(r"\IEEEauthorrefmark{4}", latex)
        self.assertIn(r"\section{Very Long Technical Section Heading", latex)


if __name__ == "__main__":
    unittest.main()
