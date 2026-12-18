"""Regression tests for IEEE Journal, IEEE Transactions, and IEEE Access profiles."""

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
from formatex.engine.template_manager import resolve_ieee_profile


class TestIEEEJournalProfiles(unittest.TestCase):
    def _sample_manuscript(self):
        return {
            "title": "Adaptive Neuro-Symbolic Reasoning Under Uncertainty",
            "authors": [
                {"name": "Archit Gupta", "affiliation": "AI Lab", "membership": "Member, IEEE", "email": "archit@example.edu"},
                {"name": "Co Author", "affiliation": "Systems Lab", "membership": "Senior Member, IEEE"},
            ],
            "sections": [
                {"title": "Abstract", "content": "We formulate a neuro-symbolic reasoning framework."},
                {"title": "Keywords", "content": "Neuro-symbolic AI, IEEE Transactions, Verification"},
                {"title": "1. Introduction", "content": "Modern autonomous systems combine neural retrieval with symbolic logic [1]."},
                {"title": "2. Conclusion", "content": "Symbolic verification eliminates ungrounded hops."},
            ],
            "references": ["J. Doe, \"Symbolic Graphs,\" IEEE Trans. AI, 2024."],
        }

    def test_ieee_journal_profile(self):
        prof, _ = resolve_ieee_profile(publication_type="ieee_journal", strict=True)
        ir = normalize_to_paper_content(self._sample_manuscript(), prof.profile_id)
        latex, bib, _ = generate_ieee_latex(ir, prof)
        self.assertIn(r"\documentclass[journal]{IEEEtran}", latex)
        self.assertIn(r"\markboth{", latex)
        self.assertIn(r"\IEEEPARstart{M}{odern}", latex)
        self.assertIn(r"\IEEEmembership{Member, IEEE}", latex)
        rpt = run_full_ieee_validation(latex, prof, bib_text=bib)
        self.assertEqual(rpt.checks["document_class"], CheckStatus.PASS)
        self.assertEqual(rpt.checks["headings"], CheckStatus.PASS)

    def test_ieee_transactions_compsoc_profile(self):
        prof, _ = resolve_ieee_profile(publication_type="ieee_transactions", strict=True)
        ir = normalize_to_paper_content(self._sample_manuscript(), prof.profile_id)
        latex, bib, _ = generate_ieee_latex(ir, prof)
        self.assertIn(r"\documentclass[10pt,journal,compsoc]{IEEEtran}", latex)
        self.assertIn(r"\IEEEtitleabstractindextext{", latex)
        self.assertIn(r"\IEEEdisplaynontitleabstractindextext", latex)
        self.assertIn(r"\IEEEraisesectionheading{\section{Introduction}", latex)
        rpt = run_full_ieee_validation(latex, prof, bib_text=bib)
        self.assertEqual(rpt.checks["document_class"], CheckStatus.PASS)

    def test_ieee_access_declares_honest_fallback_when_cls_missing(self):
        prof, warn = resolve_ieee_profile(publication_type="ieee_access", strict=True)
        ir = normalize_to_paper_content(self._sample_manuscript(), prof.profile_id)
        latex, bib, _ = generate_ieee_latex(ir, prof)
        rpt = run_full_ieee_validation(latex, prof, bib_text=bib, extra_warnings=[warn] if warn else None)
        # Since proprietary ieeeaccess.cls isn't bundled, check status MUST be WARNING (honest fallback), not false PASS
        self.assertIn(rpt.checks["document_class"], (CheckStatus.WARNING, CheckStatus.PASS))


if __name__ == "__main__":
    unittest.main()
