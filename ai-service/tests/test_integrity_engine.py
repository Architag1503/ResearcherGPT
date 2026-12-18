"""
Unit & Integration Regression Tests for ResearcherGPT Engine A (AI Content Detection)
and Engine B (Academic Plagiarism & Source Attribution).
"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

AI_SERVICE_DIR = Path(__file__).resolve().parents[1]
if str(AI_SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(AI_SERVICE_DIR))

from fastapi.testclient import TestClient

from detection.ai_detector import AIContentDetector, _logit, _sigmoid
from detection.plagiarism_detector import PlagiarismDetector, _contiguous_and_lcs_span, _merge_intervals
from detection.preprocessing import preprocess_academic_document
from detection.stylometry import compute_mtld, extract_stylometric_features


class TestAcademicPreprocessing(unittest.TestCase):
    def test_html_bib_math_and_abbreviation_handling(self):
        raw = (
            "<p>Graph retrieval reduces hallucination (e.g., Smith et al., 2020) by 14.5% as shown in Fig. 1. "
            "Furthermore, \"$x = y + 1$\" is preserved cleanly [1].</p>\n\n"
            "<p>As noted by Brown (2021), \"exact verbatim quotations must not inflate unattributed plagiarism metrics\" [2].</p>\n\n"
            "References\n[1] Smith et al., Graph RAG, 2020.\n[2] Brown, Attribution, 2021."
        )
        doc = preprocess_academic_document(title="<b>Study</b>", full_text=raw)
        self.assertEqual(doc.title, "Study")
        self.assertNotIn("<p>", doc.clean_prose_text)
        self.assertNotIn("Smith et al., Graph RAG", doc.clean_prose_text)
        self.assertGreaterEqual(len(doc.extracted_references), 2)
        # "et al." and "Fig. 1." and "14.5%" must NOT split into extra bogus short fragments
        self.assertEqual(len(doc.sentences), 3)
        self.assertTrue(doc.sentences[0].has_inline_citation)
        self.assertTrue(doc.sentences[2].is_quoted)
        self.assertTrue(doc.is_english_likely)

    def test_non_english_script_detection(self):
        hindi_text = "यह एक अकादमिक शोध पत्र है जो मशीन लर्निंग और प्राकृतिक भाषा प्रसंस्करण का विश्लेषण करता है। " * 10
        doc = preprocess_academic_document(title="Test", full_text=hindi_text)
        self.assertFalse(doc.is_english_likely)


class TestStylometry(unittest.TestCase):
    def test_mtld_length_invariance(self):
        # 140-word natural academic prose (crosses factor threshold 0.72 cleanly) repeated 4x (560 words)
        base = (
            "In modern machine learning research, machine learning systems evaluate large datasets across many benchmarks. "
            "In machine learning systems, representations of data shape how well the systems generalize to unseen data. "
            "Whereas classical methods rely only on surface features, neural methods learn deep features across layers of data. "
            "Empirical studies show that calibrated ensembles of neural and statistical models reduce errors across benchmarks "
            "when evaluating writing from diverse domains in machine learning and natural language processing research. "
            "Therefore, models calibrated on diverse academic datasets yield reliable signals for researchers across domains."
        )
        short_toks = [w.lower().strip(".,") for w in base.split()]
        long_toks = short_toks * 4
        mtld_short = compute_mtld(short_toks)
        mtld_long = compute_mtld(long_toks)
        self.assertGreater(mtld_short, 20.0)
        # Raw TTR collapses ~4x (from ~0.62 to ~0.16); MTLD stays bounded near the underlying lexical rate
        self.assertAlmostEqual(mtld_short, mtld_long, delta=mtld_short * 0.4)

    def test_stylometric_feature_keys(self):
        feats = extract_stylometric_features(
            "Moreover, extensive experiments validate the proposed method across benchmarks. Results vary substantially.",
            ["Moreover, extensive experiments validate the proposed method across benchmarks.", "Results vary substantially."],
        )
        for key in ("mtld", "yules_k", "sent_len_cv", "burstiness_index", "discourse_marker_rate"):
            self.assertIn(key, feats)


class TestEngineAAbstentionAndMath(unittest.TestCase):
    def test_short_text_abstention(self):
        detector = AIContentDetector()
        res = detector.analyze(
            title="Short Abstract",
            full_text="This short sentence has fewer than twenty words total.",
        )
        self.assertTrue(res["abstained"])
        self.assertEqual(res["confidence"], "Insufficient Evidence")
        self.assertEqual(res["ai_text_coverage_pct"], 0.0)

    def test_non_english_abstention(self):
        detector = AIContentDetector()
        text = "这是一个关于机器学习和自然语言处理的学术研究论文摘要，旨在评估多语言模型的检测性能与公平性边界。" * 12
        res = detector.analyze(title="Non-English", full_text=text)
        self.assertTrue(res["abstained"])
        self.assertIn("non-English", res["abstention_reason"])

    def test_logit_sigmoid_roundtrip(self):
        for p in (0.05, 0.25, 0.5, 0.85, 0.99):
            self.assertAlmostEqual(_sigmoid(_logit(p)), p, places=5)


class TestEngineBIntervalMergingAndQuotes(unittest.TestCase):
    def test_merge_intervals(self):
        merged = _merge_intervals([(0, 5), (3, 10), (12, 15), (15, 18)])
        self.assertEqual(merged, [(0, 10), (12, 18)])

    def test_contiguous_and_lcs(self):
        q = "the proposed neural architecture significantly improves graph retrieval accuracy".split()
        s = "our proposed neural architecture significantly improves graph retrieval performance".split()
        contig, lcs, st, en = _contiguous_and_lcs_span(q, s)
        self.assertGreaterEqual(contig, 6)
        self.assertGreaterEqual(lcs, 7)

    def test_zero_double_counting_across_duplicate_sources(self):
        copied = (
            "Hierarchical attention networks aggregate token embeddings across syntactic constituents "
            "to capture long-range discourse coherence in empirical biomedical abstracts."
        )
        # Duplicate identical source twice — union coverage must NEVER exceed 100%
        sources = [
            {"source_id": "src_a", "title": "Source A", "text": copied},
            {"source_id": "src_b", "title": "Source B", "text": copied},
        ]
        detector = PlagiarismDetector()
        res = detector.analyze(
            title="Duplicate Check",
            full_text=copied,
            local_sources=sources,
            enable_external_lookup=False,
        )
        self.assertLessEqual(res["unattributed_plagiarism_pct"], 100.0)
        self.assertGreaterEqual(res["unattributed_plagiarism_pct"], 70.0)
        self.assertEqual(res["paraphrase_match_pct"], 0.0)

    def test_properly_quoted_material_is_excluded(self):
        source_sent = (
            "Empirical generalization under distribution shift remains highly sensitive to regularization schedules."
        )
        query = (
            'According to Miller (2019), "Empirical generalization under distribution shift remains highly sensitive to regularization schedules." [1] '
            "Our follow-up evaluation replicates the baseline training hyper-parameters without external synthetic tuning."
        )
        detector = PlagiarismDetector()
        res = detector.analyze(
            title="Quote Exclusion Check",
            full_text=query,
            references=['[1] Miller, Shift Study, 2019.'],
            local_sources=[{"source_id": "src_q", "title": "Shift Study", "text": source_sent}],
            enable_external_lookup=False,
        )
        self.assertEqual(res["unattributed_plagiarism_pct"], 0.0)
        self.assertGreater(res["properly_quoted_pct"], 30.0)


class TestIntegrityEndpointValidation(unittest.TestCase):
    def test_rejects_empty_body_with_400(self):
        from main import app

        client = TestClient(app)
        res = client.post("/api/integrity/analyze", json={"title": "Empty", "sections": []})
        self.assertEqual(res.status_code, 400)


if __name__ == "__main__":
    unittest.main()
