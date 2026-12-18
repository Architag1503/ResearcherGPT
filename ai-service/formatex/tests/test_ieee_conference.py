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
from agents.router import _enhance_sections_content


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

    def test_enhance_sections_cleans_tabs_ascii_r2_and_table_markdown(self):
        sections = [
            {
                "title": "Title",
                "heading": "## Title",
                "content": "Optimizing Research: \tGraphFusion-RAG Framework",
            },
            {
                "title": "5. Proposed Framework",
                "heading": "## 5. Proposed Framework",
                "content": (
                    "Conceptual Workflow Diagram:\n"
                    "┌──────────┐\n"
                    "│  Query   │ ──> Graph\n"
                    "└──────────┘"
                ),
            },
            {
                "title": "10. Results",
                "heading": "## 10. Results",
                "content": '<div class="ieee-table-container"><table><tbody><tr><td>**Proposed**</td><td>**94.2%**</td></tr></tbody></table></div>',
            },
            {
                "title": "References",
                "heading": "## References",
                "content": (
                    "[1] J. Han (2021). Temporal GraphRAG. Academic Publishing. "
                    "https://abc.r2.cloudflarestorage.com/private/doc.pdf "
                    "[2] D. Fan (2022). Hybrid RAG. IEEE Access."
                ),
            },
        ]
        enhanced = _enhance_sections_content(sections)
        self.assertEqual(enhanced[0]["content"], "GraphFusion-RAG Framework")
        self.assertIn('<pre class="ascii-diagram-box"', enhanced[1]["content"])
        self.assertIn("<strong>Proposed</strong>", enhanced[2]["content"])
        self.assertNotIn("r2.cloudflarestorage.com", enhanced[3]["content"])
        self.assertIn('"Temporal GraphRAG," 2021.', enhanced[3]["content"])
        self.assertIn('"Hybrid RAG," IEEE Access, 2022.', enhanced[3]["content"])

        profile, _ = resolve_ieee_profile(publication_type="ieee_conference", strict=True)
        ir = normalize_to_paper_content({"title": "GraphFusion-RAG Framework", "sections": enhanced}, publication_profile=profile.profile_id)
        figs = [b.figure for s in ir.sections for b in s.blocks if b.block_type == "figure" and b.figure]
        self.assertEqual(len(figs), 1)
        self.assertEqual(figs[0].kind, "ascii")
        self.assertEqual(len(ir.references), 2)

    def test_zero_refs_warning_and_single_column_compact_page_pass(self):
        import fitz
        from formatex.validators.column_validator import validate_pdf_columns
        from formatex.validators.reference_validator import validate_references

        prof, _ = resolve_ieee_profile(publication_type="ieee_conference", strict=True)
        ir = normalize_to_paper_content(
            {"title": "Compact Note", "sections": [{"title": "1. Introduction", "content": "Brief text."}]},
            publication_profile=prof.profile_id,
        )
        latex, bib, _ = generate_ieee_latex(ir, prof)
        ref_items = validate_references(latex, bib_text=bib)
        self.assertTrue(all(it.status != CheckStatus.FAIL for it in ref_items))

        doc = fitz.open()
        page = doc.new_page(width=612, height=792)
        page.insert_text((50, 120), "Left column abstract and intro paragraph fitting cleanly in col 1.", fontsize=9)
        col_items = validate_pdf_columns(doc, prof)
        doc.close()
        self.assertTrue(all(it.status == CheckStatus.PASS for it in col_items))

    def test_duplicate_fig_caption_full_title_kw_and_indented_ascii_box(self):
        manuscript = {
            "title": "GraphFusion-RAG: An Adaptive Hybrid Retrieval Framework Combining Knowledge Graphs and Dense Vector Search",
            "sections": [
                {
                    "title": "Abstract",
                    "content": "Evaluates hybrid retrieval across ' GraphFusion-RAG' architectures.",
                },
                {
                    "title": "Keywords",
                    "content": (
                        "GraphRAG, GraphFusion-RAG: An Adaptive Hybrid Retrieval Framework Combining Knowledge Graphs "
                        "and Dense Vector Search, Multi-Hop QA, Dense Retrieval"
                    ),
                },
                {
                    "title": "1. Introduction",
                    "content": "Building on [1] Jiale Han (2021) and [2] Dongzhe Fan (2018), we formulate a unified model.",
                },
                {
                    "title": "2. Architecture",
                    "content": (
                        "Architecture overview.\n\n"
                        '<figure class="diagram-container">'
                        '<pre class="ascii-diagram-box">\n'
                        "   ┌────────────────────────────────────┐\n"
                        "   │          Next.js Client            │\n"
                        "   └─────────────────┬──────────────────┘\n"
                        "                     │ HTTP\n"
                        "   ┌─────────────────▼──────────────────┐\n"
                        "   │         Express API Gateway        │\n"
                        "   └────────────────────────────────────┘\n"
                        "</pre>"
                        '<figcaption class="figure-caption"><strong>Fig. 1.</strong> System Architecture Diagram.</figcaption>'
                        "</figure>"
                    ),
                },
            ],
            "references": [
                'J. Han et al., "RAG Meets Temporal Graphs," 2021.',
                'D. Fan et al., "Do We Still Need GraphRAG?," 2018.',
            ],
        }
        prof, _ = resolve_ieee_profile(publication_type="ieee_conference", strict=True)
        ir = normalize_to_paper_content(manuscript, publication_profile=prof.profile_id)
        # Full title must be excluded from Index Terms
        self.assertTrue(all(len(kw) <= 48 for kw in ir.metadata.keywords))
        self.assertIn("GraphRAG", ir.metadata.keywords)
        # Abstract quote spacing cleaned
        self.assertIn("'GraphFusion-RAG'", ir.metadata.abstract)
        # APA bracket cleaned to IEEE prose citation
        intro_txt = ir.sections[0].blocks[0].text
        self.assertIn("Jiale Han [1]", intro_txt)
        # Figure caption must NOT double Fig. 1. and indented Box 0 must NOT swallow Box 1
        fig = [b.figure for b in ir.sections[1].blocks if b.block_type == "figure"][0]
        self.assertEqual(fig.caption, "System Architecture Diagram.")
        self.assertIn("{Next.js Client}", fig.tikz_code)
        self.assertIn("{Express API Gateway}", fig.tikz_code)
        self.assertNotIn("Next.js Client\\\\", fig.tikz_code)


if __name__ == "__main__":
    unittest.main()
