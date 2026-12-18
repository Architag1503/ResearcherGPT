"""
Unified Academic Integrity Analysis Service Orchestrator.

Runs Engine A (Calibrated Hybrid AI-Content Detection) and Engine B (Academic Plagiarism
& Source Attribution) cleanly, preserving strict separation between AI-generated text
likelihood and source-matched plagiarism coverage while providing a unified Technical Summary.
"""
from __future__ import annotations

import logging
import time
from typing import Any, Dict, List, Optional

from .ai_detector import AIContentDetector
from .plagiarism_detector import PlagiarismDetector

logger = logging.getLogger(__name__)


class AcademicIntegrityService:
    """Singleton-friendly service holding lazy-loaded Engine A and Engine B pipelines."""

    def __init__(self) -> None:
        self.ai_detector = AIContentDetector()
        self.plagiarism_detector = PlagiarismDetector()

    def analyze_document(
        self,
        title: str = "",
        sections: Optional[List[dict]] = None,
        references: Optional[List[str]] = None,
        full_text: Optional[str] = None,
        local_sources: Optional[List[Dict[str, Any]]] = None,
        enable_external_lookup: bool = True,
    ) -> Dict[str, Any]:
        t0 = time.perf_counter()

        plag = self.plagiarism_detector.analyze(
            title=title,
            sections=sections,
            references=references,
            full_text=full_text,
            local_sources=local_sources,
            enable_external_lookup=enable_external_lookup,
        )

        ai = self.ai_detector.analyze(
            title=title,
            sections=sections,
            references=references,
            full_text=full_text,
        )

        total_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        raw_sev = str(plag["severity_level"]).lower()
        sev_map = {
            "low": "very_low" if plag["unattributed_plagiarism_pct"] < 5.0 else "acceptable",
            "moderate": "moderate",
            "high": "high",
            "critical": "severe",
        }
        mapped_severity = sev_map.get(raw_sev, "acceptable")

        # Build backward-compatible flattened legacy fields alongside rich structured sections
        legacy_compat = {
            "overallScore": plag["unattributed_plagiarism_pct"],
            "exactMatchScore": plag["exact_match_pct"],
            "semanticScore": plag["paraphrase_match_pct"],
            "citationScore": 0.0,  # Bibliography overlap excluded from plagiarism penalty
            "structureScore": 0.0,  # IMRaD headings excluded from plagiarism penalty
            "formulaScore": 0.0,
            "figureScore": 0.0,
            "codeScore": 0.0,
            "severityLevel": mapped_severity,
            "totalSentencesAnalyzed": plag["total_sentences_analyzed"],
            "totalSourcesSearched": plag["total_sources_searched"],
            "aiDetection": {
                "humanProbability": round(100.0 - ai["ai_text_coverage_pct"], 2) if not ai["abstained"] else 100.0,
                "aiProbability": ai["ai_text_coverage_pct"] if not ai["abstained"] else 0.0,
                "confidence": ai["confidence"],
                "perplexity": ai["linguistic_signals"]["perplexity"],
                "burstiness": ai["linguistic_signals"]["burstiness"],
                "vocabularyRichness": ai["linguistic_signals"]["mtld"],
            },
            "exactMatches": [
                {
                    "sentence": m["sentence"],
                    "source": m["matched_source_sentence"],
                    "sourceTitle": m["source_title"],
                    "similarity": m["similarity"],
                    "doi": m["doi"],
                    "url": m["url"],
                    "section": m["section"],
                }
                for m in plag["exact_matches"]
            ],
            "semanticMatches": [
                {
                    "sentence": m["sentence"],
                    "source": m["matched_source_sentence"],
                    "sourceTitle": m["source_title"],
                    "similarity": m["similarity"],
                    "doi": m["doi"],
                    "url": m["url"],
                    "section": m["section"],
                }
                for m in plag["paraphrase_matches"]
            ],
            "citationMatches": [
                {
                    "citation": m["sentence"],
                    "matchedCitation": m["matched_source_sentence"],
                    "sourceTitle": m["source_title"],
                    "similarity": m["similarity"],
                }
                for m in (plag["cited_matches"] + plag["quoted_matches"])
            ],
            "sectionScores": [
                {
                    "section": s["section"],
                    "exactScore": s["exact_score"],
                    "semanticScore": s["semantic_score"],
                    "overallScore": s["overall_score"],
                    "flaggedSentences": s["flagged_sentences"],
                    "totalSentences": s["total_sentences"],
                }
                for s in plag["section_scores"]
            ],
            "topSources": [
                {
                    "title": s["title"],
                    "authors": s["authors"],
                    "doi": s["doi"],
                    "url": s["url"],
                    "year": s["year"],
                    "similarity": s["similarity"],
                    "matchedSentences": s["matched_sentences"],
                    "openAlexId": s["source_id"],
                }
                for s in plag["top_sources"]
            ],
        }

        technical_summary = {
            "total_processing_time_ms": total_ms,
            "ai_processing_time_ms": ai["processing_time_ms"],
            "plagiarism_processing_time_ms": plag["processing_time_ms"],
            "body_word_count": ai["linguistic_signals"]["word_count"],
            "total_body_tokens": plag["total_body_tokens"],
            "sentences_analyzed": plag["total_sentences_analyzed"],
            "sources_searched": plag["total_sources_searched"],
            "external_lookup_enabled": enable_external_lookup,
            "model_versions": {
                **ai["model_versions"],
                **plag["model_versions"],
            },
            "limitations": list(dict.fromkeys(ai.get("limitations", []) + plag.get("limitations", []))),
        }

        summary_text = (
            f"Plagiarism Engine B measured {plag['unattributed_plagiarism_pct']}% unattributed text coverage "
            f"({plag['exact_match_pct']}% exact/patchwriting, {plag['paraphrase_match_pct']}% uncited paraphrase; "
            f"{plag['properly_quoted_pct']}% properly quoted and {plag['cited_overlap_pct']}% cited overlap excluded). "
            + (
                f"AI Engine A abstained: {ai['abstention_reason']}"
                if ai["abstained"]
                else f"AI Engine A estimated {ai['ai_text_coverage_pct']}% AI-like text coverage "
                f"(calibrated doc probability {ai['ai_likelihood_probability']}%, classification: {ai['classification']}, "
                f"uncertainty: {ai['uncertainty']})."
            )
        )

        return {
            **legacy_compat,
            "summary": summary_text,
            "aiAnalysis": ai,
            "plagiarismAnalysis": plag,
            "technicalSummary": technical_summary,
        }


_SHARED_SERVICE: Optional[AcademicIntegrityService] = None


def get_integrity_service() -> AcademicIntegrityService:
    global _SHARED_SERVICE
    if _SHARED_SERVICE is None:
        _SHARED_SERVICE = AcademicIntegrityService()
    return _SHARED_SERVICE
